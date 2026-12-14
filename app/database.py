"""Database setup: engine, sessions, and initialization."""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import MOCK_MODE

# Path is configurable so tests can use an isolated database file.
DB_PATH = os.getenv("EXAMINER_DB_PATH", "./examiner.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

# check_same_thread=False lets FastAPI's threadpool use the same SQLite file.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def get_db():
    """FastAPI dependency that yields a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables if they do not exist.

    Called once on application startup so the database is ready on first run.
    """
    from app import models  # noqa: F401  (ensure models are registered)

    Base.metadata.create_all(bind=engine)

    if MOCK_MODE:
        # A friendly startup hint for developers; real mode stays silent.
        print(
            "[examiner] No LLM API key found -- running in MOCK/DEMO mode. "
            "Set GEMINI_API_KEY in .env for the real AI examiner."
        )
