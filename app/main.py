"""Application entrypoint: FastAPI app setup and router registration."""
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import MOCK_MODE
from app.database import init_db
from app.routes import exam, progress

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("examiner.main")

app = FastAPI(
    title="AI Personal Examiner",
    description="An AI examiner that remembers what you know.",
    version="1.0.0",
)

# Create tables on startup (and warn if running in mock mode).
init_db()

# REST API routers.
app.include_router(exam.router)
app.include_router(progress.router)


@app.get("/api/health", tags=["system"])
def health():
    """Simple health check used by the frontend to detect the backend."""
    return {"status": "ok", "examiner_mode": "mock" if MOCK_MODE else "llm"}


# Serve the static frontend last so /api and /exam routes keep priority.
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
