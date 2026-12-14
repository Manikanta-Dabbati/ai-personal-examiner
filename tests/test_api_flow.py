"""API integration tests: run the real app in mock mode and drive the flow.

Requires the app importable from the project root (conftest.py handles env).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_start_exam_returns_question(client):
    response = client.post(
        "/exam/start",
        json={"name": "TestUserA", "topic": "python", "difficulty": "easy"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["user_id"] > 0
    assert data["session_id"] > 0
    assert data["examiner_mode"] == "mock"  # mock mode must be honest
    assert data["question"]["question_text"]
    assert data["question"]["question_number"] == 1
    assert data["question"]["total_questions"] == 10


def test_start_exam_reuses_existing_user(client):
    first = client.post("/exam/start", json={"name": "TestUserB", "topic": "sql", "difficulty": "easy"}).json()
    second = client.post("/exam/start", json={"name": "TestUserB", "topic": "sql", "difficulty": "easy"}).json()
    assert first["user_id"] == second["user_id"]
    assert first["session_id"] != second["session_id"]


def test_full_exam_flow_with_history(client):
    start = client.post(
        "/exam/start", json={"name": "FlowUser", "topic": "python", "difficulty": "easy"}
    ).json()
    user_id, session_id = start["user_id"], start["session_id"]
    question = start["question"]

    seen_texts = [question["question_text"]]
    for _ in range(12):
        result = client.post(
            "/exam/answer",
            json={
                "user_id": user_id,
                "session_id": session_id,
                "question_id": question["id"],
                "answer": "A detailed answer covering the core idea with an example.",
            },
        )
        assert result.status_code == 200, result.text
        data = result.json()
        assert 0 <= data["score"] <= 10
        assert data["feedback"]
        assert data["next_difficulty"] in ("easy", "medium", "hard")
        assert data["difficulty_reason"]
        if data["exam_completed"]:
            break
        question = data["next_question"] or client.post(
            "/exam/question", json={"user_id": user_id, "session_id": session_id}
        ).json()["question"]
        seen_texts.append(question["question_text"])

    # Anti-repetition across the whole session: no exact repeats.
    normalized = [t.lower().strip() for t in seen_texts]
    assert len(normalized) == len(set(normalized)), f"repeats found: {normalized}"

    # History and progress now populated.
    history = client.get(f"/exam/history/{user_id}").json()
    assert history["total"] >= 10
    progress = client.get(f"/exam/progress/{user_id}").json()
    assert progress["total_questions"] >= 10
    assert progress["topic_scores"]

    # Analysis endpoint returns all promised fields.
    analysis = client.get(f"/exam/analysis/{user_id}").json()
    for key in (
        "observation", "recommended_focus", "strategy", "learning_profile",
        "strengths", "weaknesses", "mastered_concepts", "weak_concepts",
        "recommended_difficulty", "recent_scores",
    ):
        assert key in analysis
    assert sum(analysis["strategy"].values()) == 100


def test_no_history_error_state(client):
    response = client.get("/exam/history/987654")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_invalid_topic_rejected(client):
    response = client.post(
        "/exam/start", json={"name": "X", "topic": "cobol", "difficulty": "easy"}
    )
    assert response.status_code == 422


def test_invalid_difficulty_rejected(client):
    response = client.post(
        "/exam/start", json={"name": "X", "topic": "python", "difficulty": "extreme"}
    )
    assert response.status_code == 422


def test_empty_answer_rejected(client):
    response = client.post(
        "/exam/answer",
        json={"user_id": 1, "session_id": 1, "question_id": 1, "answer": "   "},
    )
    assert response.status_code == 422


def test_topics_endpoint_drives_frontend(client):
    data = client.get("/exam/topics").json()
    ids = [t["id"] for t in data["topics"]]
    assert {"python", "django", "fastapi", "sql", "dsa", "javascript"} <= set(ids)


def test_health_reports_mock_honestly(client):
    data = client.get("/api/health").json()
    assert data["examiner_mode"] == "mock"
