# AI Personal Examiner

> *"An AI examiner that remembers what you know."* — an adaptive technical interview & study examiner with persistent concept memory, anti-repetition filtering, sliding-window difficulty scaling, and honest mock-mode fallbacks.

[![Python](https://img.shields.io/badge/Python-3.13-3776AB.svg?logo=python&logoColor=white)](https://github.com/Manikanta-Dabbati/ai-personal-examiner/blob/main/requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg?logo=fastapi&logoColor=white)](https://github.com/Manikanta-Dabbati/ai-personal-examiner/blob/main/app/main.py)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0%20%2B%20SQLite-cc2927.svg)](https://github.com/Manikanta-Dabbati/ai-personal-examiner/blob/main/app/models.py)
[![Tests](https://img.shields.io/badge/Pytest-29%20Passed-success.svg)](https://github.com/Manikanta-Dabbati/ai-personal-examiner/blob/main/tests/)
[![Status](https://img.shields.io/badge/Core%20Idea-Ongoing%20MVP-amber.svg)](#feature-status)

---

## Feature Status

| Capability | Status | Notes |
|---|---|---|
| **6 Technical Topics** | Implemented | `Python`, `Django`, `FastAPI`, `SQL`, `DSA`, `JavaScript` (configurable in `app/config.py`) |
| **Normalized Concept Memory** | Implemented | Tracks `mastered` (`>= 2` attempts, avg `>= 8.0`), `strong`, `learning`, `weak`, and `not_tested` (`app/services/memory.py`) |
| **Anti-Repetition Engine** | Implemented | Exact normalized match, `SequenceMatcher >= 0.82` similarity filter, mastered-concept basic-question suppression (`app/services/anti_repetition.py`) |
| **Adaptive Difficulty Engine** | Implemented | Sliding window (`RECENT_WINDOW=3`, `MIN_ANSWERS_BEFORE_ADAPT=3`) with sharp-drop step-down & reason explanations (`app/services/difficulty.py`) |
| **Gemini REST + Honest Mock Mode** | Implemented | Pydantic v2 validation via `x-goog-api-key` header (no query-string key logging); automatic `MockLLMService` fallback labelled `examiner_mode: "mock"` |
| **4-Page Responsive Web UI** | Implemented | `index.html`, `exam.html`, `dashboard.html`, `result.html` with light/dark theme & XSS-escaped DOM helpers |
| **Automated Tests** | Implemented | **29 passed** across `tests/test_engines.py` & `tests/test_api_flow.py` + `scripts/e2e_check.py` |
| **Live Gemini Key Verification** | Ongoing | Needs a valid active `GEMINI_API_KEY` end-to-end run |
| **User Authentication & CI/Docker** | Planned | Currently identifies users by name (no login/passwords); no Dockerfile or CI workflow yet |

---

## Architecture

```mermaid
flowchart LR
    U["Browser (Desktop / LAN)"] --> UI["Vanilla JS / CSS UI\n(index, exam, dashboard, result)"]
    UI --> API["FastAPI REST API\n(/api/health, /exam/*)"]
    API --> EX["Examiner Orchestrator\n(app/services/examiner.py)"]
    EX --> MEM["Memory Service\n(Mastery & Weak Areas)"]
    EX --> AR["Anti-Repetition Engine\n(Similarity >= 0.82)"]
    EX --> DIF["Difficulty Engine\n(Sliding Window)"]
    EX --> LLM["LLMService Adapter\nGemini REST / MockLLMService"]
    EX --> DB[("SQLite\nSQLAlchemy 2.0")]
```

---

## Quick Start (Desktop & Local Network)

### 1. Install Dependencies
```bash
python -m venv venv
# Windows (PowerShell):
venv\Scripts\Activate.ps1
# Linux / macOS:
# source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment
```bash
cp .env.example .env
```
- **Mock / Demo mode:** Leave `GEMINI_API_KEY=` blank — the entire exam loop, memory, anti-repetition, and difficulty engines work deterministically out of the box.
- **Live Gemini mode:** Set `GEMINI_API_KEY=<your-key>` (the key is passed via the `x-goog-api-key` HTTP header, and `httpx`/`httpcore` INFO logs are muted so keys never leak into log files).

### 3. Run the Server
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- **Desktop:** `http://localhost:8000/`
- **Phone / Tablet (same Wi-Fi/Hotspot):** `http://<your-PC-LAN-IP>:8000/`
- **Health Check:** `http://localhost:8000/api/health`

### 4. Run Tests
```bash
pytest -v
```
All **29** unit & API integration tests pass against an isolated temporary database.

---

## Project Structure

```text
ai-personal-examiner/
├── app/
│   ├── main.py              # FastAPI app, log hygiene & static frontend mount
│   ├── config.py            # Topics, thresholds, exam length & LLM settings
│   ├── database.py          # SQLAlchemy session & table init
│   ├── models.py            # User, ExamSession, Question, Answer, UserProgress
│   ├── schemas.py           # Strict Pydantic v2 contracts
│   ├── prompts/             # Question, evaluation & progress prompt builders
│   ├── routes/              # exam.py & progress.py REST routers
│   └── services/            # examiner, memory, anti_repetition, difficulty, llm_service
├── frontend/                # Responsive 4-page HTML/CSS/JS client
├── scripts/e2e_check.py     # End-to-end smoke script
├── tests/                   # 29 pytest unit & API tests
├── .env.example             # Environment template
└── requirements.txt
```

---

## API Overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status & active mode (`mock` or `llm`) |
| `GET` | `/exam/topics` | Supported topics metadata |
| `POST` | `/exam/start` | Start a new `ExamSession` for a user & topic |
| `POST` | `/exam/question` | Generate next non-repeating adaptive question |
| `POST` | `/exam/answer` | Evaluate answer across 4 sub-scores & update mastery/difficulty |
| `GET` | `/exam/history/{user_id}` | Retrieve past exam sessions & answers |
| `GET` | `/exam/progress/{user_id}` | Per-concept mastery breakdown |
| `GET` | `/exam/analysis/{user_id}` | Learning profile & recommended study focus |
