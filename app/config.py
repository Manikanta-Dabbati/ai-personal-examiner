"""Central configuration for the AI Personal Examiner.

Everything a developer might want to tune lives here: topics, thresholds,
exam length, and LLM settings (loaded from environment variables).
"""
import os

from dotenv import load_dotenv

# override=True: a stale OS/user environment variable (e.g. an old revoked
# Gemini key saved in Windows settings) must not silently beat the .env file.
load_dotenv(override=True)

# ---------------------------------------------------------------------------
# LLM configuration (never hardcode secrets -- they come from the environment)
# ---------------------------------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()
LLM_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.6-flash")
LLM_TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "60"))

# When no key is configured the app falls back to a clearly-labelled mock
# examiner so the full flow still works during development.
MOCK_MODE = not bool(LLM_API_KEY)

# ---------------------------------------------------------------------------
# Exam settings
# ---------------------------------------------------------------------------
# Change this single value to make an exam session longer or shorter.
QUESTIONS_PER_EXAM = int(os.getenv("QUESTIONS_PER_EXAM", "10"))

# ---------------------------------------------------------------------------
# Supported topics. Add a new entry here (id, label, guidance for the LLM)
# and it automatically appears in the UI and passes validation.
# ---------------------------------------------------------------------------
TOPICS = {
    "python": {
        "label": "Python",
        "description": "Core Python, data structures, OOP, decorators, generators",
        "guidance": "Python language features, idioms, standard library, OOP, decorators, generators, list/dict comprehension.",
    },
    "django": {
        "label": "Django",
        "description": "ORM, views, forms, middleware, signals, REST framework",
        "guidance": "Django ORM, views, templates, forms, middleware, signals, migrations, DRF.",
    },
    "fastapi": {
        "label": "FastAPI",
        "description": "Routers, dependency injection, Pydantic, async, security",
        "guidance": "FastAPI routing, dependency injection, Pydantic models, async endpoints, background tasks, security utilities.",
    },
    "sql": {
        "label": "SQL",
        "window_functions": True,  # marker that this topic supports advanced ideas
        "description": "Joins, aggregation, subqueries, indexes, window functions",
        "guidance": "SQL joins, aggregation, subqueries, indexes, transactions, window functions, query optimization.",
    },
    "dsa": {
        "label": "DSA",
        "description": "Arrays, linked lists, trees, graphs, complexity analysis",
        "discipline": "computer-science",
        "guidance": "Data structures (arrays, linked lists, stacks, queues, trees, graphs, heaps) and algorithms (sorting, searching, recursion, dynamic programming), time/space complexity.",
    },
    "javascript": {
        "label": "JavaScript",
        "description": "Closures, prototypes, async, ES6+, DOM, event loop",
        "guidance": "JavaScript language features: closures, prototypes, this-binding, promises, async/await, event loop, ES6+ syntax.",
    },
}

DEFAULT_TOPIC = "python"

# ---------------------------------------------------------------------------
# Difficulty ladder (ordered; the engine moves up/down one rung at a time)
# ---------------------------------------------------------------------------
DIFFICULTY_ORDER = ["easy", "medium", "hard"]

# ---------------------------------------------------------------------------
# Concept mastery thresholds (see services/memory.py)
# ---------------------------------------------------------------------------
MASTERY_MIN_ATTEMPTS = 2   # need at least this many attempts before mastery
MASTERY_AVG_SCORE = 8.0    # average score (0-10) required to be MASTERED
STRONG_AVG_SCORE = 7.0     # above this (but below mastery) = STRONG
WEAK_AVG_SCORE = 4.0       # at or below this = WEAK

# ---------------------------------------------------------------------------
# Adaptive difficulty thresholds (see services/difficulty.py)
# ---------------------------------------------------------------------------
RECENT_WINDOW = 3          # how many recent scores drive the difficulty change
MIN_ANSWERS_BEFORE_ADAPT = 3  # don't adapt until the user has this many answers
PROMOTE_AVG = 8.0          # recent average >= this -> step difficulty up
DEMOTE_AVG = 4.0           # recent average <= this -> step difficulty down

# ---------------------------------------------------------------------------
# Anti-repetition settings (see services/anti_repetition.py)
# ---------------------------------------------------------------------------
SIMILARITY_THRESHOLD = 0.82   # 0-1; above this a question counts as "too similar"
MAX_GENERATION_ATTEMPTS = 3   # regenerate at most this many times before fallback
