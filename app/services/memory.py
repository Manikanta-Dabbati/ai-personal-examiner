"""Memory service -- the "remembers what you know" part of the product.

Reads raw history from the database and turns it into a structured learning
context that the examiner (and the LLM) use before every question.
"""
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (
    MASTERY_AVG_SCORE,
    MASTERY_MIN_ATTEMPTS,
    RECENT_WINDOW,
    STRONG_AVG_SCORE,
    TOPICS,
    WEAK_AVG_SCORE,
)
from app.models import Answer, Question, UserProgress


@dataclass
class ConceptStat:
    """Performance for one concept, e.g. "OOP Inheritance"."""

    concept: str
    topic: str
    attempts: int
    scores: list[float]

    @property
    def average(self) -> float:
        return sum(self.scores) / len(self.scores) if self.scores else 0.0

    @property
    def status(self) -> str:
        """Classify the concept: mastered / strong / learning / weak."""
        if self.attempts == 0:
            return "not_tested"
        if self.attempts >= MASTERY_MIN_ATTEMPTS and self.average >= MASTERY_AVG_SCORE:
            return "mastered"
        if self.average >= STRONG_AVG_SCORE:
            return "strong"
        if self.average <= WEAK_AVG_SCORE:
            return "weak"
        return "learning"

    @property
    def suggested_practice(self) -> str:
        suggestions = {
            "mastered": "Already strong -- examiner will ask deeper, scenario-based questions.",
            "strong": "Going well -- try harder variations to reach mastery.",
            "learning": "Keep practising to build consistency.",
            "weak": "Needs focused practice with practical scenarios.",
            "not_tested": "",
        }
        return suggestions.get(self.status, "")


@dataclass
class LearningContext:
    """Everything the examiner knows about a learner, ready to use."""

    user_name: str
    topic: str
    current_difficulty: str
    total_answers: int = 0
    topic_answer_count: int = 0
    topic_average: float = 0.0
    recent_scores: list[float] = field(default_factory=list)
    recent_questions: list[str] = field(default_factory=list)
    concepts: list[ConceptStat] = field(default_factory=list)
    weak_topics: list[str] = field(default_factory=list)
    strong_topics: list[str] = field(default_factory=list)

    # -- derived views -----------------------------------------------------
    @property
    def mastered_concepts(self) -> list[ConceptStat]:
        return [c for c in self.concepts if c.status == "mastered"]

    @property
    def weak_concepts(self) -> list[ConceptStat]:
        return [c for c in self.concepts if c.status == "weak"]

    @property
    def strong_concepts(self) -> list[ConceptStat]:
        return [c for c in self.concepts if c.status == "strong"]

    @property
    def weak_labels(self) -> list[str]:
        return [f"{c.concept}" for c in self.weak_concepts]

    @property
    def mastered_labels(self) -> list[str]:
        return [f"{c.concept}" for c in self.mastered_concepts]

    @property
    def history_summary_text(self) -> str:
        """Compact per-concept summary like 'Lists -> 9.0/10 (2 attempts)'."""
        if not self.concepts:
            return "(no history yet -- this is the candidate's first question)"
        lines = [
            f"- {c.concept}: {c.average:.1f}/10 average over {c.attempts} "
            f"attempt(s) [{c.status}]"
            for c in self.concepts
            if c.topic == self.topic
        ]
        return "\n".join(lines) if lines else "(no history yet for this topic)"


# ---------------------------------------------------------------------------
# Database reads
# ---------------------------------------------------------------------------
def get_user_history(db: Session, user_id: int) -> list[tuple[Question, Answer | None]]:
    """Return every (question, answer) pair for the user, oldest first."""
    rows = (
        db.execute(
            select(Question, Answer)
            .outerjoin(Answer, Answer.question_id == Question.id)
            .where(Question.user_id == user_id)
            .order_by(Question.created_at, Question.id)
        )
        .unique()
        .all()
    )
    return rows


def get_topic_history(
    db: Session, user_id: int, topic: str
) -> list[tuple[Question, Answer | None]]:
    """Return (question, answer) pairs for one topic only."""
    return [
        (q, a)
        for (q, a) in get_user_history(db, user_id)
        if q.topic.lower() == topic.lower()
    ]


def _collect_concept_stats(
    rows: list[tuple[Question, Answer | None]],
) -> dict[str, ConceptStat]:
    """Group answered questions by concept and compute per-concept scores."""
    stats: dict[str, ConceptStat] = {}
    for question, answer in rows:
        if answer is None:
            continue
        concept = (question.concept or "General").strip() or "General"
        key = concept.lower()
        if key not in stats:
            stats[key] = ConceptStat(
                concept=concept, topic=question.topic, attempts=0, scores=[]
            )
        stats[key].attempts += 1
        stats[key].scores.append(float(answer.score))
    return stats


def get_concept_stats(db: Session, user_id: int, topic: str | None = None) -> list[ConceptStat]:
    """Per-concept performance, optionally restricted to one topic."""
    rows = get_topic_history(db, user_id, topic) if topic else get_user_history(db, user_id)
    stats = _collect_concept_stats(rows)
    # Most attempts first, then weakest -- useful ordering for the UI.
    return sorted(stats.values(), key=lambda s: (-s.attempts, s.average))


def get_weak_topics(db: Session, user_id: int) -> list[str]:
    """Topics (across all topics the user has tried) with low averages."""
    weak = []
    for progress in get_user_progress_rows(db, user_id):
        if progress.questions_attempted >= 2 and progress.average_score <= WEAK_AVG_SCORE:
            weak.append(progress.topic)
    return weak


def get_strong_topics(db: Session, user_id: int) -> list[str]:
    """Topics with high average scores (at least a couple of attempts)."""
    strong = []
    for progress in get_user_progress_rows(db, user_id):
        if progress.questions_attempted >= 2 and progress.average_score >= STRONG_AVG_SCORE:
            strong.append(progress.topic)
    return strong


def get_mastered_concepts(db: Session, user_id: int, topic: str | None = None) -> list[ConceptStat]:
    return [c for c in get_concept_stats(db, user_id, topic) if c.status == "mastered"]


def get_recent_questions(
    db: Session, user_id: int, topic: str | None = None, limit: int = 10
) -> list[str]:
    """The most recent question texts, newest first (for anti-repetition)."""
    stmt = select(Question.question_text).where(Question.user_id == user_id)
    if topic:
        stmt = stmt.where(Question.topic == topic)
    stmt = stmt.order_by(Question.created_at.desc(), Question.id.desc()).limit(limit)
    return list(db.execute(stmt).scalars())


def get_recent_scores(
    db: Session, user_id: int, topic: str | None = None, limit: int = RECENT_WINDOW
) -> list[float]:
    """The most recent scores in CHRONOLOGICAL order (oldest -> newest).

    The difficulty engine expects newest-last, so results are reversed here.
    """
    stmt = (
        select(Answer.score)
        .join(Question, Answer.question_id == Question.id)
        .where(Answer.user_id == user_id)
    )
    if topic:
        stmt = stmt.where(Question.topic == topic)
    stmt = stmt.order_by(Answer.created_at.desc(), Answer.id.desc()).limit(limit)
    scores = [float(s) for s in db.execute(stmt).scalars()]
    scores.reverse()
    return scores


def get_user_progress_rows(db: Session, user_id: int) -> list[UserProgress]:
    return list(
        db.execute(
            select(UserProgress).where(UserProgress.user_id == user_id)
        ).scalars()
    )


def build_learning_context(db: Session, user_id: int, topic: str, current_difficulty: str) -> LearningContext:
    """Build the full learning context used before generating a question."""
    user_name = _get_user_name(db, user_id)
    rows = get_user_history(db, user_id)
    topic_rows = [r for r in rows if r[0].topic == topic]

    answered = [(q, a) for q, a in rows if a is not None]
    topic_answered = [(q, a) for q, a in topic_rows if a is not None]

    topic_scores = [float(a.score) for _, a in topic_answered]

    progress_rows = get_user_progress_rows(db, user_id)
    weak_topics = [
        p.topic
        for p in progress_rows
        if p.questions_attempted >= 2 and p.average_score <= WEAK_AVG_SCORE
    ]
    strong_topics = [
        p.topic
        for p in progress_rows
        if p.questions_attempted >= 2 and p.average_score >= STRONG_AVG_SCORE
    ]

    return LearningContext(
        user_name=user_name,
        topic=topic,
        current_difficulty=current_difficulty,
        total_answers=len(answered),
        topic_answer_count=len(topic_answered),
        topic_average=(sum(topic_scores) / len(topic_scores)) if topic_scores else 0.0,
        recent_scores=topic_scores[-RECENT_WINDOW:],
        # Same window the anti-repetition engine validates against, so the
        # LLM (real or mock) sees everything the engine would reject.
        recent_questions=get_recent_questions(db, user_id, topic, limit=40),
        concepts=sorted(
            _collect_concept_stats(rows).values(), key=lambda s: (-s.attempts, s.average)
        ),
        weak_topics=weak_topics,
        strong_topics=strong_topics,
    )


def _get_user_name(db: Session, user_id: int) -> str:
    from app.models import User

    user = db.get(User, user_id)
    return user.name if user else "Learner"
