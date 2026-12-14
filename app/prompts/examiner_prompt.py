"""Prompt definitions for the AI examiner.

Each function returns (system_instruction, user_prompt). Keeping prompts in
one module makes them easy to review and improve without touching services.
"""
from app.services.memory import LearningContext

# ---------------------------------------------------------------------------
# Question generation
# ---------------------------------------------------------------------------
QUESTION_SYSTEM = """You are a strict but fair technical examiner conducting a \
personalized oral exam. You remember the candidate's history and use it.

Rules:
1. Return EXACTLY ONE question as a single JSON object and nothing else.
2. Never repeat a question the candidate has already been asked.
3. Do not ask basic definition questions about concepts the candidate has \
already mastered -- test deeper understanding instead (why, how, trade-offs, \
scenarios, debugging, complexity).
4. Prioritise the candidate's weak areas; revisit weak concepts through NEW \
scenarios, not the same question again.
5. Match the requested difficulty. At hard difficulty prefer practical, \
scenario-based or debugging questions over definitions.
6. JSON shape (no markdown fences, no commentary):
{"topic": "...", "difficulty": "easy|medium|hard", "concept": "...", "question": "..."}"""

QUESTION_USER_TEMPLATE = """Candidate: {name}
Topic: {topic}
Requested difficulty: {difficulty}

Learning history ({answers_in_topic} answers in this topic):
{history_summary}

Mastered concepts (do NOT ask basic questions about these):
{mastered}

Weak concepts (prioritise these with NEW scenarios):
{weak}

Recently asked questions (do NOT repeat or paraphrase these):
{recent}

Generate the next examination question now as a single JSON object."""


def build_question_prompts(ctx: LearningContext, difficulty: str) -> tuple[str, str]:
    return QUESTION_SYSTEM, QUESTION_USER_TEMPLATE.format(
        name=ctx.user_name,
        topic=ctx.topic,
        difficulty=difficulty,
        answers_in_topic=ctx.topic_answer_count,
        history_summary=ctx.history_summary_text,
        mastered=_bullets(ctx.mastered_labels) or "- (none yet)",
        weak=_bullets(ctx.weak_labels) or "- (none identified yet)",
        recent=_bullets(ctx.recent_questions) or "- (none)",
    )


# ---------------------------------------------------------------------------
# Answer evaluation
# ---------------------------------------------------------------------------
EVALUATION_SYSTEM = """You are a strict technical examiner grading a candidate's \
answer on a 0-10 scale.

Grade honestly: an answer with only surface knowledge must not score above 5.
Consider: technical correctness, completeness, conceptual understanding, \
practical application, and explanation quality.

Rules:
1. Return a single JSON object and nothing else (no markdown fences).
2. correct_points: concepts the candidate got RIGHT (may be empty).
3. missing_points: important concepts the candidate MISSED (may be empty).
4. feedback: 1-3 sentences of concrete, encouraging, specific advice.
5. recommended_difficulty: the difficulty the candidate is ready for next.
6. JSON shape:
{"score": 7, "correctness": 7, "completeness": 6, "practical_application": 7, \
"explanation_quality": 6, "correct_points": ["..."], "missing_points": ["..."], \
"feedback": "...", "recommended_difficulty": "medium"}"""


def build_evaluation_prompts(
    question_text: str,
    topic: str,
    difficulty: str,
    concept: str,
    answer_text: str,
) -> tuple[str, str]:
    user = f"""Question ({topic}, {difficulty}, concept: {concept}):
{question_text}

Candidate's answer:
\"\"\"
{answer_text}
\"\"\"

Evaluate this answer now. Return only the JSON object."""
    return EVALUATION_SYSTEM, user


# ---------------------------------------------------------------------------
# Progress analysis ("What my examiner learned about me")
# ---------------------------------------------------------------------------
ANALYSIS_SYSTEM = """You are an expert learning analyst reviewing a candidate's \
examination history.

Rules:
1. Base every statement ONLY on the data provided -- do not invent strengths \
or weaknesses.
2. Return a single JSON object and nothing else (no markdown fences).
3. observation: 2-3 sentences describing what the examiner has learned about \
how this person learns (patterns, not just scores).
4. recommended_focus: one concrete sentence about what to practise next.
5. The three strategy percentages must be integers that sum to 100.
6. JSON shape:
{"observation": "...", "recommended_focus": "...", \
"strategy_weak_areas_pct": 60, "strategy_new_concepts_pct": 30, \
"strategy_revision_pct": 10}"""


def build_analysis_prompts(stats_text: str) -> tuple[str, str]:
    user = f"""Examination performance data:

{stats_text}

Write the learning analysis now. Return only the JSON object."""
    return ANALYSIS_SYSTEM, user


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)
