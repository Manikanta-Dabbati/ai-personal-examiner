"""LLM service layer.

A single interface (LLMService) with provider-specific adapters behind it.
Today: GeminiLLMService (Google Gemini REST API) and MockLLMService
(development mode). Swapping providers later means adding one class here.

The LLM is only ever called from this module -- never from routes or the
frontend -- and the API key never leaves the server.
"""
import json
import logging
import random
from abc import ABC, abstractmethod

import httpx

from app.config import (
    LLM_MODEL,
    LLM_PROVIDER,
    LLM_TIMEOUT_SECONDS,
    MOCK_MODE,
    TOPICS,
)
from app.prompts.examiner_prompt import (
    build_analysis_prompts,
    build_evaluation_prompts,
    build_question_prompts,
)
from app.schemas import Evaluation, GeneratedQuestion, ProgressAnalysis
from app.services.memory import LearningContext

logger = logging.getLogger("examiner.llm")


class LLMError(Exception):
    """Raised when the LLM cannot be reached or returns unusable output."""


class LLMService(ABC):
    """Interface every provider adapter must implement."""

    @abstractmethod
    def generate_question(self, ctx: LearningContext, difficulty: str) -> GeneratedQuestion:
        ...

    @abstractmethod
    def evaluate_answer(
        self, question_text: str, topic: str, difficulty: str, concept: str, answer_text: str
    ) -> Evaluation:
        ...

    @abstractmethod
    def analyze_progress(self, stats_text: str) -> ProgressAnalysis:
        ...


# ---------------------------------------------------------------------------
# Gemini adapter (real mode)
# ---------------------------------------------------------------------------
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


class GeminiLLMService(LLMService):
    """Google Gemini via the REST API, using JSON response mode."""

    def __init__(self, api_key: str, model: str = LLM_MODEL):
        self.api_key = api_key
        self.model = model

    def _generate_json(self, system_instruction: str, user_prompt: str) -> dict:
        url = GEMINI_URL.format(model=self.model)
        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
        }
        try:
            response = httpx.post(
                url,
                headers={"x-goog-api-key": self.api_key},
                json=payload,
                timeout=LLM_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.error("Gemini API error %s: %s", exc.response.status_code, exc.response.text[:500])
            raise LLMError("LLM provider returned an error.") from exc
        except httpx.HTTPError as exc:
            logger.error("Gemini request failed: %s", exc)
            raise LLMError("Could not reach the LLM provider.") from exc

        try:
            data = response.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, json.JSONDecodeError, ValueError) as exc:
            logger.error("Unexpected Gemini response shape: %s", str(data)[:500])
            raise LLMError("LLM returned an unexpected response.") from exc

    def generate_question(self, ctx: LearningContext, difficulty: str) -> GeneratedQuestion:
        system, user = build_question_prompts(ctx, difficulty)
        return GeneratedQuestion.model_validate(self._generate_json(system, user))

    def evaluate_answer(
        self, question_text: str, topic: str, difficulty: str, concept: str, answer_text: str
    ) -> Evaluation:
        system, user = build_evaluation_prompts(question_text, topic, difficulty, concept, answer_text)
        return Evaluation.model_validate(self._generate_json(system, user))

    def analyze_progress(self, stats_text: str) -> ProgressAnalysis:
        system, user = build_analysis_prompts(stats_text)
        return ProgressAnalysis.model_validate(self._generate_json(system, user))


# ---------------------------------------------------------------------------
# Mock adapter (development mode -- never pretends to be real AI)
# ---------------------------------------------------------------------------
class MockLLMService(LLMService):
    """Deterministic stand-in used only when no API key is configured.

    The mock serves questions from a small built-in bank and evaluates with
    simple keyword matching. It exists so the whole application flow can be
    developed and tested without an API key -- it is NOT real AI and every
    API response says so via examiner_mode="mock".
    """

    BANK: dict[str, dict[str, list[dict[str, str]]]] = {
        "python": {
            "easy": [
                {"concept": "Python Lists", "question": "What is a Python list and when would you use one instead of a tuple?"},
                {"concept": "Python Functions", "question": "What is the difference between a function argument and a parameter in Python?"},
                {"concept": "Python Dictionaries", "question": "What is a Python dictionary and how does it differ from a list?"},
                {"concept": "Python Strings", "question": "What are f-strings in Python and why are they useful?"},
                {"concept": "Python Loops", "question": "What is the difference between a for loop and a while loop in Python?"},
                {"concept": "Python OOP Basics", "question": "What is a class in Python and how does it differ from an object?"},
                {"concept": "Python Modules", "question": "What are Python modules and how does the import system work?"},
                {"concept": "Python Identity vs Equality", "question": "What is the difference between the == operator and the is keyword in Python?"},
                {"concept": "Python Comprehensions", "question": "What is a list comprehension and why is it often preferred over a for loop that appends?"},
            ],
            "medium": [
                {"concept": "Python Lists", "question": "How would you remove duplicate elements from a Python list without using set()? Explain your approach and its time complexity."},
                {"concept": "Python Decorators", "question": "Explain how a Python decorator works and write (in words) what happens when @my_decorator is applied to a function."},
                {"concept": "Python OOP Inheritance", "question": "Explain inheritance in Python with a practical example, including when you would choose composition instead."},
                {"concept": "Python Generators", "question": "What is a generator in Python and how does it differ from returning a list? Mention memory implications."},
                {"concept": "Python Mutability", "question": "Explain the difference between shallow copy and deep copy in Python with an example involving nested lists."},
                {"concept": "Python Exceptions", "question": "How do custom exceptions work in Python and when should you create one?"},
            ],
            "hard": [
                {"concept": "Python Lists", "question": "Given a list of a million integers, design an approach to find the top-k most frequent values in O(n log k) time. Explain your data structure choices."},
                {"concept": "Python Decorators", "question": "Write a decorator that retries a flaky network call three times with exponential backoff. How do you preserve the wrapped function's metadata?"},
                {"concept": "Python GIL", "question": "A CPU-bound Python program is slow. Explain how the GIL affects threading vs multiprocessing here, and what you would measure before choosing."},
                {"concept": "Python Descriptors", "question": "Explain the descriptor protocol in Python and how @property relates to it. Give a practical use case."},
                {"concept": "Python Metaclasses", "question": "What problem do metaclasses solve in Python? Describe a realistic scenario where you would use one instead of a decorator."},
            ],
        },
        "sql": {
            "easy": [
                {"concept": "SQL SELECT Basics", "question": "What is the difference between WHERE and HAVING in SQL?"},
                {"concept": "SQL Joins", "question": "Explain what an INNER JOIN returns compared to a LEFT JOIN."},
                {"concept": "SQL Keys", "question": "What is a primary key and how is it different from a foreign key?"},
                {"concept": "SQL NULLs", "question": "How does SQL treat NULL in comparisons, and how do you check for NULL correctly?"},
            ],
            "medium": [
                {"concept": "SQL Joins", "question": "You have customers and orders tables. Write a query that returns customers who have placed at least one order, and explain which join type you used."},
                {"concept": "SQL Aggregation", "question": "Write a query to find the second-highest salary in an employees table. Explain why your approach works."},
                {"concept": "SQL Indexes", "question": "A report query is slow. Explain how you would decide which columns to index and what trade-offs indexes introduce."},
                {"concept": "SQL GROUP BY", "question": "Write a query returning each department and its average salary, but only for departments with more than five employees."},
            ],
            "hard": [
                {"concept": "SQL Window Functions", "question": "Using window functions, write a query that ranks employees by salary within each department and also shows the department average next to each row."},
                {"concept": "SQL Query Tuning", "question": "A JOIN of two 10-million-row tables times out. Walk through your step-by-step diagnosis: what would you check first and why?"},
                {"concept": "SQL Transactions", "question": "Explain isolation levels in SQL and give a real scenario where READ COMMITTED vs SERIALIZABLE would change the outcome."},
            ],
        },
        "javascript": {
            "easy": [
                {"concept": "JS Var Let Const", "question": "What is the difference between var, let and const in JavaScript?"},
                {"concept": "JS Equality", "question": "Explain the difference between == and === in JavaScript with an example."},
                {"concept": "JS Functions", "question": "What is an arrow function and how does it differ from a regular function?"},
            ],
            "medium": [
                {"concept": "JS Closures", "question": "Explain closures in JavaScript with a practical example such as a counter function."},
                {"concept": "JS Event Loop", "question": "Explain how the JavaScript event loop handles a setTimeout with 0ms and a resolved promise. Which runs first and why?"},
                {"concept": "JS This", "question": "How does 'this' behave differently in arrow functions versus regular functions? Give a scenario where it matters."},
            ],
            "hard": [
                {"concept": "JS Async Patterns", "question": "You must run 1,000 API calls with at most 5 concurrent. Describe your implementation approach in JavaScript and how you handle failures."},
                {"concept": "JS Prototypes", "question": "Explain the prototype chain and how property lookup resolves. How does class syntax relate to prototypes?"},
            ],
        },
        "dsa": {
            "easy": [
                {"concept": "DSA Arrays", "question": "What is the time complexity of accessing an array element by index, and why?"},
                {"concept": "DSA Big-O", "question": "Explain the difference between O(n) and O(n^2) with a simple example."},
                {"concept": "DSA Stacks", "question": "What is a stack and give one real-world problem it solves."},
            ],
            "medium": [
                {"concept": "DSA HashMap", "question": "How would you find two numbers in an array that sum to a target in O(n)? Explain your approach."},
                {"concept": "DSA Trees", "question": "Explain BFS vs DFS for a binary tree and when you would prefer each."},
                {"concept": "DSA Sorting", "question": "Why is merge sort O(n log n)? Explain where the log n comes from."},
            ],
            "hard": [
                {"concept": "DSA Graphs", "question": "Design an algorithm to detect a cycle in a directed graph and explain its time and space complexity."},
                {"concept": "DSA DP", "question": "Explain how you would convert a recursive Fibonacci into an O(n) dynamic programming solution and what you memoize."},
            ],
        },
        "django": {
            "easy": [
                {"concept": "Django MVT", "question": "Explain Django's MVT pattern and how a request flows through it."},
                {"concept": "Django ORM Basics", "question": "What is a Django model and how does it map to a database table?"},
            ],
            "medium": [
                {"concept": "Django QuerySets", "question": "Explain the difference between select_related and prefetch_related with an example."},
                {"concept": "Django Middleware", "question": "How does Django middleware work and give a practical use case you have implemented or seen."},
            ],
            "hard": [
                {"concept": "Django Signals", "question": "A Django signal handler silently slows every request. How would you diagnose and fix it?"},
            ],
        },
        "fastapi": {
            "easy": [
                {"concept": "FastAPI Basics", "question": "What is a path operation decorator in FastAPI and what does it do?"},
                {"concept": "FastAPI Pydantic", "question": "What role do Pydantic models play in FastAPI request handling?"},
            ],
            "medium": [
                {"concept": "FastAPI Dependencies", "question": "Explain FastAPI dependency injection using Depends and a practical use case such as a database session."},
                {"concept": "FastAPI Async", "question": "When should a FastAPI endpoint be async vs sync, and what happens if you block inside an async route?"},
            ],
            "hard": [
                {"concept": "FastAPI BackgroundTasks", "question": "Design an upload endpoint that returns immediately while processing a file in the background. What are the failure modes?"},
            ],
        },
    }

    # Scenario-style templates used when a bank is exhausted, so the mock
    # produces a NEW question (different wording, deeper angle) instead of
    # repeating itself like a broken record.
    ANGLES = [
        "You are code-reviewing a teammate's work that heavily uses {c}. Which problems would you look for, and why?",
        "Walk through a practical project scenario where a wrong approach to {c} would change the outcome. What would you do instead?",
        "A junior developer asks you to explain {c} with a real example. Write your explanation.",
        "How would you debug unexpected behavior related to {c} in a production application? Describe your steps.",
    ]

    def generate_question(self, ctx: LearningContext, difficulty: str) -> GeneratedQuestion:
        from app.services.anti_repetition import normalize

        bank = self.BANK.get(ctx.topic, {}).get(difficulty, [])
        if not bank:
            bank = self.BANK["python"]["easy"]

        # Behave like a well-instructed real LLM: prefer bank entries that do
        # not match anything the learner has already been asked.
        asked = {normalize(text) for text in ctx.recent_questions}
        fresh = [e for e in bank if normalize(e["question"]) not in asked]

        # Mirror the real prompt instruction "prioritise weak areas":
        # prefer fresh questions on concepts the learner is weak in.
        weak_norms = {normalize(w) for w in ctx.weak_labels}
        weak_fresh = [
            e
            for e in fresh
            if any(
                normalize(e["concept"]) in w or w in normalize(e["concept"])
                for w in weak_norms
            )
        ]
        if weak_fresh and random.random() < 0.7:
            entry = dict(random.choice(weak_fresh))
            entry.update({"topic": ctx.topic, "difficulty": difficulty})
            return GeneratedQuestion.model_validate(entry)

        if fresh:
            entry = dict(random.choice(fresh))
            entry.update({"topic": ctx.topic, "difficulty": difficulty})
            return GeneratedQuestion.model_validate(entry)

        # Bank exhausted: build a scenario variant from an unused angle.
        concept = random.choice(bank)["concept"]
        for angle in random.sample(self.ANGLES, len(self.ANGLES)):
            text = angle.format(c=concept.lower())
            if normalize(text) not in asked:
                return GeneratedQuestion.model_validate({
                    "topic": ctx.topic,
                    "difficulty": difficulty,
                    "concept": concept,
                    "question": text,
                })
        # Every angle used too -- return the least-recently-seen entry and let
        # the application-level anti-repetition engine make the final call.
        entry = dict(random.choice(bank))
        entry.update({"topic": ctx.topic, "difficulty": difficulty})
        return GeneratedQuestion.model_validate(entry)

    def evaluate_answer(
        self, question_text: str, topic: str, difficulty: str, concept: str, answer_text: str
    ) -> Evaluation:
        # Simple keyword-overlap heuristic -- obviously not real AI.
        words = set(
            w for w in json.dumps(question_text + " " + concept).lower().replace('"', " ").split()
            if len(w) > 3 and w.isalpha()
        )
        answer_words = set(w.strip(".,!?;:") for w in answer_text.lower().split())
        overlap = words & answer_words
        ratio = len(overlap) / max(len(words), 1)

        if ratio >= 0.18:
            score, recommended = random.randint(8, 10), "hard" if difficulty != "hard" else "hard"
        elif ratio >= 0.08:
            score, recommended = random.randint(5, 7), difficulty
        else:
            score, recommended = random.randint(2, 4), "easy" if difficulty != "easy" else "easy"

        hits = sorted(overlap)[:4]
        misses = sorted(words - answer_words)[:3]
        return Evaluation(
            score=score,
            correctness=score,
            completeness=max(0, score - 1),
            practical_application=max(0, score - random.choice([0, 1, 2])),
            explanation_quality=max(0, score - random.choice([0, 1])),
            correct_points=[f"Covered the key idea: {w}" for w in hits] or ["Attempted the question."],
            missing_points=[f"Did not mention: {w}" for w in misses],
            feedback=(
                "Good coverage of the main idea." if score >= 8
                else "Partial understanding -- revisit the concept and add a concrete example."
                if score >= 5
                else "This needs more study. Review the concept from the basics and try again."
            ),
            recommended_difficulty=recommended,
        )

    def analyze_progress(self, stats_text: str) -> ProgressAnalysis:
        # Data-derived placeholder analysis; the real LLM writes a richer one.
        import re

        weak_lines = [l for l in stats_text.splitlines() if "weak" in l.lower()]
        mastered_lines = [l for l in stats_text.splitlines() if "mastered" in l.lower()]
        pct_weak = 60 if weak_lines else 20
        pct_revision = 20 if mastered_lines else 10
        pct_new = 100 - pct_weak - pct_revision
        return ProgressAnalysis(
            observation=(
                "Demo-mode analysis based on stored scores only: "
                + (f"{len(mastered_lines)} mastered concept(s) and " if mastered_lines else "")
                + (f"{len(weak_lines)} weak area(s) detected. " if weak_lines else "no weak areas flagged yet. ")
                + "Add an API key to get a full AI-written observation."
            ),
            recommended_focus=(
                f"Focus on your {len(weak_lines)} weak area(s) first, then deepen mastered topics."
                if weak_lines
                else "Keep exploring new concepts across the topic."
            ),
            strategy_weak_areas_pct=pct_weak,
            strategy_new_concepts_pct=pct_new,
            strategy_revision_pct=pct_revision,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
_SERVICE: LLMService | None = None


def get_llm_service() -> LLMService:
    """Return the configured LLM service (created once, reused)."""
    global _SERVICE
    if _SERVICE is None:
        if MOCK_MODE:
            logger.warning("No LLM API key configured -- using MockLLMService (demo mode).")
            _SERVICE = MockLLMService()
        elif LLM_PROVIDER == "gemini":
            from app.config import LLM_API_KEY

            _SERVICE = GeminiLLMService(api_key=LLM_API_KEY)
        else:
            raise LLMError(f"Unsupported LLM provider: {LLM_PROVIDER}")
    return _SERVICE


def reset_llm_service() -> None:
    """Mostly for tests -- forces the factory to rebuild on next use."""
    global _SERVICE
    _SERVICE = None
