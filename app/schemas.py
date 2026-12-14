"""Pydantic schemas: request validation and structured response contracts.

Every payload that crosses the API boundary is validated here -- including
the JSON returned by the LLM, so raw model output is never trusted.
"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.config import DIFFICULTY_ORDER, TOPICS

Difficulty = Literal["easy", "medium", "hard"]


def _validate_topic(value: str) -> str:
    value = value.strip().lower()
    if value not in TOPICS:
        allowed = ", ".join(sorted(TOPICS))
        raise ValueError(f"Unknown topic '{value}'. Supported topics: {allowed}")
    return value


def _validate_difficulty(value: str) -> str:
    value = value.strip().lower()
    if value not in DIFFICULTY_ORDER:
        raise ValueError(f"Difficulty must be one of: {', '.join(DIFFICULTY_ORDER)}")
    return value


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class StartExamRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    topic: str
    difficulty: Difficulty = "easy"

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        return v

    _check_topic = field_validator("topic")(_validate_topic)
    _check_difficulty = field_validator("difficulty")(_validate_difficulty)


class NextQuestionRequest(BaseModel):
    user_id: int = Field(gt=0)
    session_id: int = Field(gt=0)


class SubmitAnswerRequest(BaseModel):
    user_id: int = Field(gt=0)
    session_id: int = Field(gt=0)
    question_id: int = Field(gt=0)
    answer: str = Field(min_length=1, max_length=5000)

    @field_validator("answer")
    @classmethod
    def clean_answer(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Answer cannot be empty")
        return v


# ---------------------------------------------------------------------------
# LLM output contracts (validated -- never trust raw model JSON)
# ---------------------------------------------------------------------------
class GeneratedQuestion(BaseModel):
    """The exact structure the LLM must return when generating a question."""

    topic: str
    difficulty: Difficulty
    concept: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=10)

    _check_topic = field_validator("topic")(_validate_topic)
    _check_difficulty = field_validator("difficulty")(_validate_difficulty)


class Evaluation(BaseModel):
    """The exact structure the LLM must return when evaluating an answer."""

    score: float = Field(ge=0, le=10)
    correctness: float = Field(ge=0, le=10, default=0)
    completeness: float = Field(ge=0, le=10, default=0)
    practical_application: float = Field(ge=0, le=10, default=0)
    explanation_quality: float = Field(ge=0, le=10, default=0)
    correct_points: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    feedback: str = ""
    recommended_difficulty: Difficulty


class ProgressAnalysis(BaseModel):
    """LLM-generated analysis for the 'What my examiner learned about me' page."""

    observation: str = Field(min_length=10)
    recommended_focus: str = Field(min_length=5)
    strategy_weak_areas_pct: int = Field(ge=0, le=100)
    strategy_new_concepts_pct: int = Field(ge=0, le=100)
    strategy_revision_pct: int = Field(ge=0, le=100)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------
class QuestionOut(BaseModel):
    id: int
    topic: str
    difficulty: str
    concept: str
    question_text: str
    question_number: int
    total_questions: int


class StartExamResponse(BaseModel):
    user_id: int
    session_id: int
    name: str
    topic: str
    difficulty: str
    examiner_mode: str  # "gemini" (real) or "mock" (demo)
    question: QuestionOut


class AnswerEvaluationResponse(BaseModel):
    question_id: int
    score: float
    correct_points: list[str]
    missing_points: list[str]
    feedback: str
    next_difficulty: str
    difficulty_reason: str
    examiner_mode: str
    exam_completed: bool
    next_question: QuestionOut | None = None


class NextQuestionResponse(BaseModel):
    question: QuestionOut | None
    next_difficulty: str
    difficulty_reason: str
    examiner_mode: str
    exam_completed: bool


class HistoryItem(BaseModel):
    date: datetime
    topic: str
    difficulty: str
    concept: str
    question_text: str
    answer_text: str
    score: float | None
    feedback: str | None


class HistoryResponse(BaseModel):
    user_id: int
    name: str
    total: int
    items: list[HistoryItem]


class TopicScore(BaseModel):
    topic: str
    label: str
    questions_attempted: int
    average_score: float
    percentage: int
    current_difficulty: str


class ConceptStat(BaseModel):
    concept: str
    topic: str
    attempts: int
    average_score: float
    status: str  # mastered | strong | learning | weak
    suggested_practice: str = ""


class ProgressResponse(BaseModel):
    user_id: int
    name: str
    total_questions: int
    overall_average: float
    current_difficulty: str
    strongest_topic: str | None
    weakest_topic: str | None
    topic_scores: list[TopicScore]
    mastered_concepts: list[ConceptStat]
    weak_concepts: list[ConceptStat]
    recent_scores: list[float]


class AnalysisResponse(BaseModel):
    user_id: int
    name: str
    examiner_mode: str
    total_questions: int
    overall_average: float
    recent_average: float
    recommended_difficulty: str
    strengths: list[str]
    weaknesses: list[str]
    mastered_concepts: list[str]
    weak_concepts: list[str]
    observation: str
    recommended_focus: str
    strategy: dict[str, int]
    learning_profile: dict[str, Any]
    recent_scores: list[float]


class TopicsResponse(BaseModel):
    topics: list[dict[str, str]]


class ErrorResponse(BaseModel):
    detail: str
