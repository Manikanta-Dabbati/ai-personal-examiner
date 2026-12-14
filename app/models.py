"""SQLAlchemy models for the AI Personal Examiner.

Tables:
    User          -- the learner (found-or-created by name)
    ExamSession   -- one exam run (topic, difficulty, question count, status)
    Question      -- every question ever served to the user
    Answer        -- the user's answer + AI evaluation for a question
    UserProgress  -- aggregated per-topic performance used by the memory service
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sessions: Mapped[list["ExamSession"]] = relationship(back_populates="user")
    questions: Mapped[list["Question"]] = relationship(back_populates="user")
    answers: Mapped[list["Answer"]] = relationship(back_populates="user")
    progress: Mapped[list["UserProgress"]] = relationship(back_populates="user")


class ExamSession(Base):
    __tablename__ = "exam_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    topic: Mapped[str] = mapped_column(String(30))
    starting_difficulty: Mapped[str] = mapped_column(String(10))
    current_difficulty: Mapped[str] = mapped_column(String(10))
    total_questions: Mapped[int] = mapped_column(Integer, default=10)
    questions_served: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active|completed
    # Human-readable explanation of the latest difficulty decision.
    difficulty_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="sessions")
    questions: Mapped[list["Question"]] = relationship(back_populates="session")


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("exam_sessions.id"), index=True, nullable=True
    )
    topic: Mapped[str] = mapped_column(String(30), index=True)
    question_text: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(String(10))
    concept: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="questions")
    session: Mapped[ExamSession] = relationship(back_populates="questions")
    answer: Mapped["Answer | None"] = relationship(
        back_populates="question", uselist=False, cascade="all, delete-orphan"
    )


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    answer_text: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    feedback: Mapped[str] = mapped_column(Text, default="")
    # Lists of strings: what the user got right / missed, stored as JSON.
    correct_points: Mapped[list] = mapped_column(JSON, default=list)
    missing_points: Mapped[list] = mapped_column(JSON, default=list)
    # Sub-scores (0-10) used by the learning profile on the result page.
    correctness: Mapped[float] = mapped_column(Float, default=0)
    completeness: Mapped[float] = mapped_column(Float, default=0)
    practical_application: Mapped[float] = mapped_column(Float, default=0)
    explanation_quality: Mapped[float] = mapped_column(Float, default=0)
    recommended_difficulty: Mapped[str] = mapped_column(String(10), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    question: Mapped[Question] = relationship(back_populates="answer")
    user: Mapped[User] = relationship(back_populates="answers")


class UserProgress(Base):
    """Aggregated, per-topic performance that powers the memory service."""

    __tablename__ = "user_progress"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    topic: Mapped[str] = mapped_column(String(30), index=True)
    questions_attempted: Mapped[int] = mapped_column(Integer, default=0)
    average_score: Mapped[float] = mapped_column(Float, default=0.0)
    # Comma-separated concept names, e.g. "Python Lists, Tuples"
    strength: Mapped[str] = mapped_column(Text, default="")
    weakness: Mapped[str] = mapped_column(Text, default="")
    current_difficulty: Mapped[str] = mapped_column(String(10), default="easy")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="progress")
