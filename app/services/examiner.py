"""Examiner orchestration service.

This is the core workflow:

    MEMORY -> ANALYSIS -> PERSONALIZED QUESTION -> ANSWER -> EVALUATION
           -> SAVE -> UPDATED MEMORY -> BETTER NEXT QUESTION

Routes stay thin; all product logic lives here.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (
    MAX_GENERATION_ATTEMPTS,
    MOCK_MODE,
    QUESTIONS_PER_EXAM,
    TOPICS,
    WEAK_AVG_SCORE,
)
from app.models import Answer, ExamSession, Question, User, UserProgress
from app.schemas import (
    ConceptStat as ConceptStatSchema,
    Evaluation,
    GeneratedQuestion,
    HistoryItem,
    QuestionOut,
    TopicScore,
)
from app.services.anti_repetition import AntiRepetitionEngine
from app.services.difficulty import decide_next_difficulty
from app.services.llm_service import LLMError, get_llm_service
from app.services.memory import (
    LearningContext,
    build_learning_context,
    get_concept_stats,
    get_recent_questions,
    get_recent_scores,
    get_user_history,
)

logger = logging.getLogger("examiner.core")


class NotFoundError(Exception):
    """Requested user/session/question does not exist."""


class ConflictError(Exception):
    """The request conflicts with current state (e.g. answering twice)."""


class ExamGenerationError(Exception):
    """The examiner could not produce a question (LLM unavailable)."""


# ---------------------------------------------------------------------------
# Start exam
# ---------------------------------------------------------------------------
def start_exam(db: Session, name: str, topic: str, difficulty: str) -> dict:
    """Find or create the user, open a session, generate the first question."""
    user = db.execute(select(User).where(User.name.ilike(name))).scalar_one_or_none()
    if user is None:
        user = User(name=name)
        db.add(user)
        db.flush()

    session = ExamSession(
        user_id=user.id,
        topic=topic,
        starting_difficulty=difficulty,
        current_difficulty=difficulty,
        total_questions=QUESTIONS_PER_EXAM,
        status="active",
    )
    db.add(session)
    db.flush()

    ctx = build_learning_context(db, user.id, topic, difficulty)
    session.difficulty_reason = (
        f"Starting at {difficulty} as you chose. "
        + (
            f"The examiner has {ctx.total_answers} previous answer(s) on file for you."
            if ctx.total_answers
            else "This is your first exam -- history will build from here."
        )
    )
    question = _generate_and_save_question(db, session, ctx, difficulty)
    db.commit()

    return {
        "user_id": user.id,
        "session_id": session.id,
        "name": user.name,
        "topic": topic,
        "difficulty": difficulty,
        "examiner_mode": "mock" if MOCK_MODE else "llm",
        "question": _question_out(question, session),
    }


# ---------------------------------------------------------------------------
# Next personalized question
# ---------------------------------------------------------------------------
def get_next_question(db: Session, user_id: int, session_id: int) -> dict:
    """Generate the next personalized question for an active session."""
    session = _get_session(db, session_id, user_id)

    if session.status == "completed" or session.questions_served >= session.total_questions:
        session.status = "completed"
        db.commit()
        return {
            "question": None,
            "next_difficulty": session.current_difficulty,
            "difficulty_reason": session.difficulty_reason or "Exam completed.",
            "examiner_mode": "mock" if MOCK_MODE else "llm",
            "exam_completed": True,
        }

    # If this session already has an unanswered question (created at start,
    # or created together with the last evaluation), serve THAT one instead
    # of generating a new one -- this makes page refreshes safe and avoids
    # silently skipping questions.
    pending = db.execute(
        select(Question)
        .outerjoin(Answer, Answer.question_id == Question.id)
        .where(Question.session_id == session.id, Answer.id.is_(None))
        .order_by(Question.created_at.desc(), Question.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if pending is not None:
        return {
            "question": _question_out(pending, session),
            "next_difficulty": session.current_difficulty,
            "difficulty_reason": session.difficulty_reason,
            "examiner_mode": "mock" if MOCK_MODE else "llm",
            "exam_completed": False,
        }

    ctx = build_learning_context(db, user_id, session.topic, session.current_difficulty)
    question = _generate_and_save_question(db, session, ctx, session.current_difficulty)
    db.commit()

    return {
        "question": _question_out(question, session),
        "next_difficulty": session.current_difficulty,
        "difficulty_reason": session.difficulty_reason,
        "examiner_mode": "mock" if MOCK_MODE else "llm",
        "exam_completed": False,
    }


def _generate_and_save_question(
    db: Session, session: ExamSession, ctx: LearningContext, difficulty: str
) -> Question:
    """Generate a question with anti-repetition retries, then persist it."""
    previous = get_recent_questions(db, session.user_id, session.topic, limit=40)
    mastered = [c for c in ctx.concepts if c.topic == session.topic and c.status == "mastered"]
    engine = AntiRepetitionEngine(previous_questions=previous, mastered_concepts=mastered)

    llm = get_llm_service()
    candidates: list[GeneratedQuestion] = []
    chosen: GeneratedQuestion | None = None
    fallback_notice = ""

    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        try:
            candidate = llm.generate_question(ctx, difficulty)
        except LLMError:
            # Let the route translate this into a clean 503 for the user.
            raise
        # The difficulty ENGINE decides the difficulty, not the LLM.
        candidate.difficulty = difficulty
        result = engine.validate(candidate)
        if result.accepted:
            chosen = candidate
            break
        logger.info(
            "Question rejected (attempt %d/%d): %s", attempt, MAX_GENERATION_ATTEMPTS, result.reason
        )
        candidates.append(candidate)

    if chosen is None:
        # Fallback strategy: serve the candidate LEAST similar to history so
        # the exam can continue -- but never an exact duplicate.
        chosen = engine.best_fallback(candidates)
        if chosen is not None:
            fallback_notice = "Question chosen via fallback (earlier repeats were rejected)."
        elif candidates:
            from app.services.anti_repetition import similarity as _sim

            chosen = min(
                candidates,
                key=lambda c: max((_sim(c.question, p) for p in previous), default=0.0),
            )
            fallback_notice = "Accepted after repeated attempts -- closest available question."
        else:
            raise ExamGenerationError("No usable question could be generated.")

    question = Question(
        user_id=session.user_id,
        session_id=session.id,
        topic=chosen.topic,
        question_text=chosen.question,
        difficulty=chosen.difficulty,
        concept=chosen.concept,
    )
    db.add(question)
    session.questions_served += 1
    session.current_difficulty = chosen.difficulty
    db.flush()
    return question


# ---------------------------------------------------------------------------
# Submit answer -> evaluate -> save -> update progress
# ---------------------------------------------------------------------------
def submit_answer(
    db: Session, user_id: int, session_id: int, question_id: int, answer_text: str
) -> dict:
    """Evaluate an answer, store everything, update progress and memory."""
    session = _get_session(db, session_id, user_id)
    question = db.get(Question, question_id)
    if question is None or question.user_id != user_id or question.session_id != session_id:
        raise NotFoundError("Question not found for this exam session.")
    if question.answer is not None:
        raise ConflictError("This question has already been answered.")

    llm = get_llm_service()
    try:
        evaluation: Evaluation = llm.evaluate_answer(
            question_text=question.question_text,
            topic=question.topic,
            difficulty=question.difficulty,
            concept=question.concept,
            answer_text=answer_text,
        )
    except LLMError:
        raise  # route returns a friendly 503; nothing is saved half-way

    answer = Answer(
        question_id=question.id,
        user_id=user_id,
        answer_text=answer_text,
        score=evaluation.score,
        feedback=evaluation.feedback,
        correct_points=evaluation.correct_points,
        missing_points=evaluation.missing_points,
        correctness=evaluation.correctness,
        completeness=evaluation.completeness,
        practical_application=evaluation.practical_application,
        explanation_quality=evaluation.explanation_quality,
        recommended_difficulty=evaluation.recommended_difficulty,
    )
    db.add(answer)
    # Flush now so the queries below (progress, recent scores) can see the
    # new answer -- the session is created with autoflush disabled.
    db.flush()

    _update_user_progress(db, user_id, question.topic)

    # Adaptive difficulty for the NEXT question, from recent performance.
    recent = get_recent_scores(db, user_id, topic=session.topic, limit=10)
    topic_answered = get_topic_answered(db, user_id, session.topic)
    decision = decide_next_difficulty(
        current_difficulty=session.current_difficulty,
        recent_scores=recent,
        topic_answer_count=len(topic_answered),
        starting_difficulty=session.starting_difficulty,
    )
    session.current_difficulty = decision.difficulty
    session.difficulty_reason = decision.reason

    exam_completed = session.questions_served >= session.total_questions
    if exam_completed:
        session.status = "completed"

    next_question_out = None
    if not exam_completed:
        ctx = build_learning_context(db, user_id, session.topic, decision.difficulty)
        next_question = _generate_and_save_question(db, session, ctx, decision.difficulty)
        next_question_out = _question_out(next_question, session)

    db.commit()

    return {
        "question_id": question.id,
        "score": evaluation.score,
        "correct_points": evaluation.correct_points,
        "missing_points": evaluation.missing_points,
        "feedback": evaluation.feedback,
        "next_difficulty": decision.difficulty,
        "difficulty_reason": decision.reason,
        "examiner_mode": "mock" if MOCK_MODE else "llm",
        "exam_completed": exam_completed,
        "next_question": next_question_out,
    }


def get_topic_answered(db: Session, user_id: int, topic: str):
    from app.services.memory import get_topic_history

    return [(q, a) for q, a in get_topic_history(db, user_id, topic) if a is not None]


def _update_user_progress(db: Session, user_id: int, topic: str) -> None:
    """Recompute the aggregated per-topic row used by the memory service."""
    answered = get_topic_answered(db, user_id, topic)
    scores = [float(a.score) for _, a in answered]
    average = sum(scores) / len(scores) if scores else 0.0

    concept_stats = [
        c for c in get_concept_stats(db, user_id, topic)
    ]
    mastered_labels = [c.concept for c in concept_stats if c.status == "mastered"]
    weak_labels = [c.concept for c in concept_stats if c.status == "weak"]

    progress = db.execute(
        select(UserProgress).where(
            UserProgress.user_id == user_id, UserProgress.topic == topic
        )
    ).scalar_one_or_none()
    if progress is None:
        progress = UserProgress(user_id=user_id, topic=topic)
        db.add(progress)

    progress.questions_attempted = len(answered)
    progress.average_score = round(average, 2)
    progress.strength = ", ".join(mastered_labels)
    progress.weakness = ", ".join(weak_labels)
    progress.current_difficulty = progress.current_difficulty or "easy"


# ---------------------------------------------------------------------------
# History, progress and analysis builders (used by progress routes)
# ---------------------------------------------------------------------------
def get_history(db: Session, user_id: int) -> dict:
    user = _get_user(db, user_id)
    rows = get_user_history(db, user_id)
    items = []
    for question, answer in reversed(rows):  # newest first
        items.append(
            HistoryItem(
                date=question.created_at,
                topic=question.topic,
                difficulty=question.difficulty,
                concept=question.concept,
                question_text=question.question_text,
                answer_text=answer.answer_text if answer else "(not answered)",
                score=float(answer.score) if answer else None,
                feedback=answer.feedback if answer else None,
            )
        )
    return {"user_id": user.id, "name": user.name, "total": len(items), "items": items}


def get_progress(db: Session, user_id: int) -> dict:
    user = _get_user(db, user_id)
    rows = get_user_history(db, user_id)
    answered = [(q, a) for q, a in rows if a is not None]
    all_scores = [float(a.score) for _, a in answered]

    # Per-topic aggregation.
    by_topic: dict[str, list[float]] = {}
    for q, a in answered:
        by_topic.setdefault(q.topic, []).append(float(a.score))

    topic_scores = []
    for topic, scores in by_topic.items():
        label = TOPICS.get(topic, {}).get("label", topic.title())
        topic_scores.append(
            TopicScore(
                topic=topic,
                label=label,
                questions_attempted=len(scores),
                average_score=round(sum(scores) / len(scores), 2),
                percentage=int(round(sum(scores) / len(scores) * 10)),
                current_difficulty=_topic_difficulty(db, user_id, topic),
            )
        )
    topic_scores.sort(key=lambda t: t.average_score, reverse=True)

    concepts = get_concept_stats(db, user_id)
    mastered = [
        ConceptStatSchema(
            concept=c.concept,
            topic=c.topic,
            attempts=c.attempts,
            average_score=round(c.average, 2),
            status=c.status,
            suggested_practice=c.suggested_practice,
        )
        for c in concepts
        if c.status in ("mastered", "strong")
    ]
    weak = [
        ConceptStatSchema(
            concept=c.concept,
            topic=c.topic,
            attempts=c.attempts,
            average_score=round(c.average, 2),
            status=c.status,
            suggested_practice=c.suggested_practice,
        )
        for c in concepts
        if c.status == "weak"
    ]

    strongest = topic_scores[0].label if topic_scores else None
    weakest = topic_scores[-1].label if topic_scores else None
    recent = [float(a.score) for _, a in answered[-10:]]

    return {
        "user_id": user.id,
        "name": user.name,
        "total_questions": len(answered),
        "overall_average": round(sum(all_scores) / len(all_scores), 2) if all_scores else 0.0,
        "current_difficulty": _latest_difficulty(db, user_id) or "easy",
        "strongest_topic": strongest,
        "weakest_topic": weakest,
        "topic_scores": topic_scores,
        "mastered_concepts": mastered,
        "weak_concepts": weak,
        "recent_scores": recent,
    }


def get_analysis(db: Session, user_id: int) -> dict:
    """Full 'What my examiner learned about me' analysis.

    The observation text comes from the LLM in real mode (derived from actual
    stored performance). If the LLM is unreachable, a data-derived summary is
    used so the page still works.
    """
    progress = get_progress(db, user_id)
    mode = "mock" if MOCK_MODE else "llm"

    strengths = [c.concept for c in progress["mastered_concepts"]]
    # Strict mastery: >= MASTERY_MIN_ATTEMPTS with average >= 8. "Strong"
    # concepts count as strengths but not as mastered.
    mastered_only = [
        c.concept for c in progress["mastered_concepts"] if c.status == "mastered"
    ]
    weaknesses = [c.concept for c in progress["weak_concepts"]]

    # Data-derived fallbacks.
    if not strengths and progress["topic_scores"]:
        strengths = [progress["topic_scores"][0].label + " (strongest topic so far)"]
    if not mastered_only and strengths:
        mastered_only = strengths[:2]
    if not weaknesses and progress["topic_scores"]:
        weakest = progress["topic_scores"][-1]
        if weakest.average_score <= WEAK_AVG_SCORE:
            weaknesses = [weakest.label]

    stats_text = _stats_text(progress)
    strategy = {"weak_areas": 50, "new_concepts": 30, "revision": 20}
    observation = ""
    recommended_focus = ""

    try:
        analysis = get_llm_service().analyze_progress(stats_text)
        observation = analysis.observation
        recommended_focus = analysis.recommended_focus
        strategy = {
            "weak_areas": analysis.strategy_weak_areas_pct,
            "new_concepts": analysis.strategy_new_concepts_pct,
            "revision": analysis.strategy_revision_pct,
        }
    except LLMError:
        logger.warning("LLM analysis unavailable -- using data-derived fallback.")
        mode = "mock" if MOCK_MODE else "llm_offline"
        weak_n = len(weaknesses)
        strategy = {
            "weak_areas": 60 if weak_n else 20,
            "new_concepts": 30 if weak_n else 50,
            "revision": 10 if weak_n else 30,
        }
        observation = (
            f"Across {progress['total_questions']} answered questions your overall "
            f"average is {progress['overall_average']:.1f}/10. "
            + (
                f"Your strongest area is {strengths[0] if strengths else 'not yet known'}, "
                f"while {', '.join(weaknesses)} needs more practice. "
                if weaknesses
                else "Keep answering questions so the examiner can learn more about you. "
            )
            + "Scores above 8 on repeated attempts move concepts into the mastered list."
        )
        recommended_focus = (
            f"Practise {weaknesses[0]} with real-world scenarios." if weaknesses
            else "Attempt more questions across new concepts."
        )

    recent_avg = (
        sum(progress["recent_scores"]) / len(progress["recent_scores"])
        if progress["recent_scores"]
        else 0.0
    )

    return {
        "user_id": user_id,
        "name": progress["name"],
        "examiner_mode": mode,
        "total_questions": progress["total_questions"],
        "overall_average": progress["overall_average"],
        "recent_average": round(recent_avg, 2),
        "recommended_difficulty": _latest_difficulty(db, user_id) or "easy",
        "strengths": strengths,
        "weaknesses": weaknesses,
        "mastered_concepts": mastered_only,
        "weak_concepts": [c.concept for c in progress["weak_concepts"]],
        "observation": observation,
        "recommended_focus": recommended_focus,
        "strategy": strategy,
        "learning_profile": _learning_profile(db, user_id, progress),
        "recent_scores": progress["recent_scores"],
    }


def _learning_profile(db: Session, user_id: int, progress: dict) -> dict:
    """Learning profile computed from real stored sub-scores (no random data).

    Each value is a 0-100 percentage derived from the average of the
    corresponding sub-score recorded with every answer.
    """
    from sqlalchemy import func

    totals = db.execute(
        select(
            func.count(Answer.id),
            func.avg(Answer.correctness),
            func.avg(Answer.score),
            func.avg(Answer.practical_application),
            func.avg(Answer.explanation_quality),
        ).where(Answer.user_id == user_id)
    ).one()

    count = totals[0] or 0
    if count == 0:
        return {
            "technical_knowledge": 0,
            "concept_retention": 0,
            "practical_application": 0,
            "explanation_quality": 0,
            "question_difficulty": "Not started",
        }

    to_pct = lambda v: int(round((v or 0) * 10))
    latest = _latest_difficulty(db, user_id) or "easy"
    return {
        "technical_knowledge": to_pct(totals[1]),
        "concept_retention": to_pct(totals[2]),
        "practical_application": to_pct(totals[3]),
        "explanation_quality": to_pct(totals[4]),
        "question_difficulty": latest.capitalize(),
    }


def _stats_text(progress: dict) -> str:
    """Compact performance summary fed to the LLM for analysis."""
    lines = [
        f"Candidate: {progress['name']}",
        f"Total answered questions: {progress['total_questions']}",
        f"Overall average: {progress['overall_average']:.1f}/10",
        f"Recent scores (oldest first): {progress['recent_scores']}",
        "Topic performance:",
    ]
    for t in progress["topic_scores"]:
        lines.append(
            f"- {t.label}: avg {t.average_score:.1f}/10 over {t.questions_attempted} questions"
        )
    if progress["mastered_concepts"]:
        lines.append("Mastered concepts:")
        lines += [f"- {c.concept} ({c.topic}, avg {c.average_score:.1f})" for c in progress["mastered_concepts"]]
    if progress["weak_concepts"]:
        lines.append("Weak concepts:")
        lines += [f"- {c.concept} ({c.topic}, avg {c.average_score:.1f})" for c in progress["weak_concepts"]]
    return "\n".join(lines)


def _latest_difficulty(db: Session, user_id: int) -> str | None:
    session = db.execute(
        select(ExamSession)
        .where(ExamSession.user_id == user_id)
        .order_by(ExamSession.created_at.desc(), ExamSession.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return session.current_difficulty if session else None


def _topic_difficulty(db: Session, user_id: int, topic: str) -> str:
    session = db.execute(
        select(ExamSession)
        .where(ExamSession.user_id == user_id, ExamSession.topic == topic)
        .order_by(ExamSession.created_at.desc(), ExamSession.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return session.current_difficulty if session else "-"


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError(f"User {user_id} not found.")
    return user


def _get_session(db: Session, session_id: int, user_id: int) -> ExamSession:
    session = db.get(ExamSession, session_id)
    if session is None or session.user_id != user_id:
        raise NotFoundError(f"Exam session {session_id} not found for user {user_id}.")
    return session


def _question_out(question: Question, session: ExamSession) -> QuestionOut:
    return QuestionOut(
        id=question.id,
        topic=question.topic,
        difficulty=question.difficulty,
        concept=question.concept,
        question_text=question.question_text,
        question_number=session.questions_served,
        total_questions=session.total_questions,
    )
