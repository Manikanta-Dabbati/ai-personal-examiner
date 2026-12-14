"""Anti-repetition engine.

Application-level protection against repeated questions. This works
independently of the LLM: every generated question is normalised and compared
against the learner's history before it is shown.

Checks, in order:
    1. Structure          -- is it a valid GeneratedQuestion?
    2. Exact duplicate    -- same normalised text as a previous question?
    3. High similarity    -- wording too close to a previous question?
    4. Mastered + basic   -- re-testing a mastered concept at a basic level?
"""
import re
from dataclasses import dataclass, field

from difflib import SequenceMatcher

from app.config import SIMILARITY_THRESHOLD
from app.schemas import GeneratedQuestion
from app.services.memory import ConceptStat

# Words that make a question "basic" (definition-style) rather than applied.
BASIC_MARKERS = [
    "what is",
    "what are",
    "define",
    "definition of",
    "list the",
    "name the",
    "who created",
    "full form",
    "expand",
]


def normalize(text: str) -> str:
    """Lowercase, strip punctuation and collapse whitespace for comparison."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def similarity(a: str, b: str) -> float:
    """0-1 similarity between two question texts."""
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def is_basic_question(text: str) -> bool:
    """True for simple definition-style questions like 'What is a list?'."""
    normalized = normalize(text)
    return any(normalized.startswith(marker) or f" {marker} " in f" {normalized} "
               for marker in BASIC_MARKERS)


def _concept_matches(candidate_concept: str, mastered: list[ConceptStat]) -> ConceptStat | None:
    """Fuzzy-match a candidate concept against mastered concepts."""
    cand = normalize(candidate_concept)
    for stat in mastered:
        known = normalize(stat.concept)
        if not known or not cand:
            continue
        # Exact match, or one contains the other (e.g. "oop inheritance"
        # vs "inheritance in python oop").
        if cand == known or cand in known or known in cand:
            return stat
    return None


@dataclass
class ValidationResult:
    accepted: bool
    reason: str = ""
    checks: list[str] = field(default_factory=list)


class AntiRepetitionEngine:
    """Validates a generated question against the learner's history."""

    def __init__(
        self,
        previous_questions: list[str],
        mastered_concepts: list[ConceptStat],
        similarity_threshold: float = SIMILARITY_THRESHOLD,
    ):
        self.previous_questions = previous_questions
        self.mastered_concepts = mastered_concepts
        self.similarity_threshold = similarity_threshold

    def validate(self, question: GeneratedQuestion) -> ValidationResult:
        checks: list[str] = []

        # 1. Exact duplicate (normalised).
        candidate = normalize(question.question)
        for prev in self.previous_questions:
            if candidate == normalize(prev):
                return ValidationResult(
                    False,
                    f"Exact duplicate of an earlier question.",
                    checks + ["duplicate_check"],
                )
        checks.append("duplicate_check:ok")

        # 2. High similarity to any previous question.
        for prev in self.previous_questions:
            score = similarity(question.question, prev)
            if score >= self.similarity_threshold:
                return ValidationResult(
                    False,
                    f"Too similar ({score:.0%}) to an earlier question.",
                    checks + ["similarity_check"],
                )
        checks.append("similarity_check:ok")

        # 3. Basic question on a mastered concept.
        match = _concept_matches(question.concept, self.mastered_concepts)
        if match is not None and is_basic_question(question.question):
            return ValidationResult(
                False,
                f"'{question.concept}' is already mastered -- avoid basic "
                f"definition-style questions on it.",
                checks + ["mastered_basic_check"],
            )
        checks.append("mastered_basic_check:ok")

        return ValidationResult(True, "All anti-repetition checks passed.", checks)

    def best_fallback(self, candidates: list[GeneratedQuestion]) -> GeneratedQuestion | None:
        """Pick the candidate most different from history (used when all
        retries failed, so the user still gets a question)."""
        best, best_worst_similarity = None, None
        for candidate in candidates:
            # "worst" = similarity to the closest previous question.
            worst = max(
                (similarity(candidate.question, prev) for prev in self.previous_questions),
                default=0.0,
            )
            # Lower worst-similarity = more different from everything asked.
            if best_worst_similarity is None or worst < best_worst_similarity:
                best, best_worst_similarity = candidate, worst
        if best is None or best_worst_similarity >= self.similarity_threshold:
            return None
        return best
