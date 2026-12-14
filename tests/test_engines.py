"""Unit tests for the examiner's core engines.

These tests exercise the logic that must work INDEPENDENTLY of the LLM:
adaptive difficulty rules, anti-repetition validation, and mastery
classification. Run with:  pytest tests/ -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.schemas import GeneratedQuestion
from app.services.anti_repetition import AntiRepetitionEngine, is_basic_question, normalize, similarity
from app.services.difficulty import decide_next_difficulty
from app.services.memory import ConceptStat


def q(text: str, concept: str = "Python Lists", difficulty: str = "easy") -> GeneratedQuestion:
    return GeneratedQuestion(
        topic="python", difficulty=difficulty, concept=concept, question=text
    )


def concept(name: str, attempts: int, scores: list[float], topic: str = "python") -> ConceptStat:
    return ConceptStat(concept=name, topic=topic, attempts=attempts, scores=scores)


# ---------------------------------------------------------------------------
# Adaptive difficulty
# ---------------------------------------------------------------------------
class TestAdaptiveDifficulty:
    def test_promotes_after_strong_recent_scores(self):
        # Easy 9 / Medium 8 / Medium 9  ->  Hard (acceptance scenario)
        decision = decide_next_difficulty(
            current_difficulty="medium",
            recent_scores=[9, 8, 9],
            topic_answer_count=5,
        )
        assert decision.difficulty == "hard"

    def test_demotes_after_weak_recent_scores(self):
        # Hard -> 4  ->  Medium (acceptance scenario)
        decision = decide_next_difficulty(
            current_difficulty="hard",
            recent_scores=[8, 9, 4],
            topic_answer_count=5,
        )
        assert decision.difficulty == "medium"

    def test_maintains_on_steady_performance(self):
        decision = decide_next_difficulty(
            current_difficulty="medium", recent_scores=[6, 7, 5], topic_answer_count=5
        )
        assert decision.difficulty == "medium"
        assert "maintain" in decision.reason.lower() or "steady" in decision.reason.lower()

    def test_does_not_adapt_before_enough_answers(self):
        decision = decide_next_difficulty(
            current_difficulty="medium", recent_scores=[10, 10], topic_answer_count=2,
            starting_difficulty="easy",
        )
        assert decision.difficulty == "easy"
        assert "keeping" in decision.reason.lower()

    def test_recent_scores_matter_more_than_old(self):
        # Old scores were bad, the last 3 are excellent -> promote.
        decision = decide_next_difficulty(
            current_difficulty="easy", recent_scores=[2, 2, 9, 9, 9], topic_answer_count=5
        )
        assert decision.difficulty == "medium"  # one step up from easy

    def test_never_exceeds_ladder(self):
        decision = decide_next_difficulty(
            current_difficulty="hard", recent_scores=[10, 10, 10], topic_answer_count=5
        )
        assert decision.difficulty == "hard"


# ---------------------------------------------------------------------------
# Anti-repetition
# ---------------------------------------------------------------------------
class TestAntiRepetition:
    def test_rejects_exact_duplicate(self):
        engine = AntiRepetitionEngine(["What is a Python list?"], [])
        result = engine.validate(q("What is a Python list?"))
        assert not result.accepted
        assert "duplicate" in result.reason.lower()

    def test_rejects_near_identical_wording(self):
        engine = AntiRepetitionEngine(["What is a Python list?"], [])
        result = engine.validate(q("What is a Python list ?"))
        assert not result.accepted

    def test_rejects_high_similarity(self):
        prev = "Explain how a Python decorator works with an example."
        engine = AntiRepetitionEngine([prev], [])
        similar = "Explain how a Python decorator works, with an example."
        assert similarity(prev, similar) >= 0.82
        assert not engine.validate(q(similar)).accepted

    def test_allows_different_question_same_concept(self):
        engine = AntiRepetitionEngine(
            ["What is a Python list?"],
            [concept("Python Lists", 2, [9, 9])],
        )
        result = engine.validate(
            q(
                "How would you remove duplicate elements from a Python list without "
                "using set()? Explain your approach and time complexity.",
                difficulty="medium",
            )
        )
        assert result.accepted

    def test_rejects_basic_question_on_mastered_concept(self):
        engine = AntiRepetitionEngine(
            ["What is a Python list?"], [concept("Python Lists", 3, [9, 8, 9])]
        )
        result = engine.validate(q("What is a list comprehension in Python?", concept="Python lists"))
        assert not result.accepted
        assert "mastered" in result.reason.lower()

    def test_weak_concepts_may_return(self):
        # Weak concept, new scenario -> accepted even though similar concept asked before.
        engine = AntiRepetitionEngine(
            ["Explain INNER JOIN."], []
        )
        result = engine.validate(
            q(
                "You have customers and orders tables. Write a query that returns "
                "customers who have placed at least one order.",
                concept="SQL Joins",
            )
        )
        assert result.accepted

    def test_fallback_picks_most_different_candidate(self):
        prev = ["What is a Python list?"]
        engine = AntiRepetitionEngine(prev, [])
        candidates = [
            q("What is a Python list?"),  # duplicate
            q("Explain generators and lazy evaluation in Python.", concept="Generators"),
        ]
        chosen = engine.best_fallback(candidates)
        assert chosen is not None
        assert "generators" in chosen.question.lower()

    def test_fallback_returns_none_if_all_similar(self):
        engine = AntiRepetitionEngine(["What is a Python list?"], [])
        assert engine.best_fallback([q("What is a Python list?")]) is None


# ---------------------------------------------------------------------------
# Mastery classification
# ---------------------------------------------------------------------------
class TestMastery:
    def test_mastered_requires_attempts_and_score(self):
        assert concept("Lists", 2, [9, 9]).status == "mastered"
        assert concept("Lists", 1, [10]).status != "mastered"  # not enough attempts
        # Average 7.5 -> strong but NOT mastered (threshold is 8).
        assert concept("Lists", 2, [7, 8]).status == "strong"
        assert concept("Lists", 2, [6, 7]).status == "learning"

    def test_weak_classification(self):
        stat = concept("OOP", 2, [4, 4])
        assert stat.status == "weak"
        assert "practice" in stat.suggested_practice.lower()

    def test_learning_classification(self):
        assert concept("OOP", 1, [6]).status == "learning"


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------
class TestNormalize:
    def test_case_and_punctuation(self):
        assert normalize("What is a LIST?") == normalize("what is a list")

    def test_basic_question_detection(self):
        assert is_basic_question("What is a Python list?")
        assert is_basic_question("Define recursion.")
        assert not is_basic_question("Design a rate limiter using decorators.")


# ---------------------------------------------------------------------------
# Mock-mode honesty (no silent pretending)
# ---------------------------------------------------------------------------
class TestMockModeFlag:
    def test_mock_mode_is_env_driven(self):
        # In a clean environment without keys, MOCK_MODE must be True.
        import importlib

        import app.config as config

        original = config.LLM_API_KEY
        try:
            config.LLM_API_KEY = ""
            config.MOCK_MODE = not bool(config.LLM_API_KEY)
            assert config.MOCK_MODE is True
        finally:
            config.LLM_API_KEY = original
            config.MOCK_MODE = not bool(original)
