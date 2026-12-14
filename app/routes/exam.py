"""HTTP routes for running an exam."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import MOCK_MODE, TOPICS
from app.database import get_db
from app.schemas import (
    AnswerEvaluationResponse,
    ErrorResponse,
    NextQuestionRequest,
    NextQuestionResponse,
    StartExamRequest,
    StartExamResponse,
    SubmitAnswerRequest,
)
from app.services import examiner
from app.services.examiner import ConflictError, ExamGenerationError, NotFoundError
from app.services.llm_service import LLMError

logger = logging.getLogger("examiner.routes")

router = APIRouter(prefix="/exam", tags=["exam"])


@router.post(
    "/start",
    response_model=StartExamResponse,
    status_code=status.HTTP_201_CREATED,
    responses={503: {"model": ErrorResponse}},
)
def start_exam(payload: StartExamRequest, db: Session = Depends(get_db)):
    """Start a new exam session and receive the first personalized question."""
    try:
        result = examiner.start_exam(db, payload.name, payload.topic, payload.difficulty)
    except LLMError:
        db.rollback()
        raise _llm_unavailable()
    except Exception:
        db.rollback()
        logger.exception("Unexpected error starting exam")
        raise HTTPException(status_code=500, detail="Something went wrong starting the exam.")
    return result


@router.post(
    "/question",
    response_model=NextQuestionResponse,
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def next_question(payload: NextQuestionRequest, db: Session = Depends(get_db)):
    """Generate the next personalized question for an active session."""
    try:
        result = examiner.get_next_question(db, payload.user_id, payload.session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except LLMError:
        db.rollback()
        raise _llm_unavailable()
    except Exception:
        db.rollback()
        logger.exception("Unexpected error generating question")
        raise HTTPException(status_code=500, detail="Something went wrong generating the question.")
    return result


@router.post(
    "/answer",
    response_model=AnswerEvaluationResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def submit_answer(payload: SubmitAnswerRequest, db: Session = Depends(get_db)):
    """Submit an answer; returns the AI evaluation and the next question."""
    try:
        result = examiner.submit_answer(
            db, payload.user_id, payload.session_id, payload.question_id, payload.answer
        )
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc))
    except ConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    except LLMError:
        db.rollback()
        raise _llm_unavailable()
    except Exception:
        db.rollback()
        logger.exception("Unexpected error evaluating answer")
        raise HTTPException(status_code=500, detail="Something went wrong evaluating your answer.")
    return result


def _llm_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Unable to reach the AI examiner right now. Please try again.",
    )
