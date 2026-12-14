"""HTTP routes for learner history, progress and analysis."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import MOCK_MODE, TOPICS
from app.database import get_db
from app.schemas import (
    AnalysisResponse,
    ErrorResponse,
    HistoryResponse,
    ProgressResponse,
    TopicsResponse,
)
from app.services import examiner
from app.services.examiner import NotFoundError

logger = logging.getLogger("examiner.routes")

router = APIRouter(prefix="/exam", tags=["progress"])


@router.get("/history/{user_id}", response_model=HistoryResponse)
def get_history(user_id: int, db: Session = Depends(get_db)):
    try:
        return examiner.get_history(db, user_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception:
        logger.exception("Unexpected error fetching history")
        raise HTTPException(status_code=500, detail="Could not load exam history.")


@router.get("/progress/{user_id}", response_model=ProgressResponse)
def get_progress(user_id: int, db: Session = Depends(get_db)):
    try:
        return examiner.get_progress(db, user_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception:
        logger.exception("Unexpected error fetching progress")
        raise HTTPException(status_code=500, detail="Could not load progress data.")


@router.get("/analysis/{user_id}", response_model=AnalysisResponse)
def get_analysis(user_id: int, db: Session = Depends(get_db)):
    try:
        return examiner.get_analysis(db, user_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception:
        logger.exception("Unexpected error building analysis")
        raise HTTPException(status_code=500, detail="Could not build your learning analysis.")


@router.get("/topics", response_model=TopicsResponse)
def list_topics():
    """Supported topics -- the frontend form is driven by this registry."""
    topics = [
        {"id": topic_id, "label": meta["label"], "description": meta.get("description", "")}
        for topic_id, meta in TOPICS.items()
    ]
    return {"topics": topics}
