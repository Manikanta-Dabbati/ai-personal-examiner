# AI Personal Examiner engineering notes

## The problem

Adaptive technical practice with concept memory, repetition filtering and explicit mock mode.

## Adapt using recent answers

The difficulty engine considers a recent scoring window. Concept memory supports repetition checks. A deterministic mock service supports development. Mock scores demonstrate mechanics without validating interview ability.

## Implementation

[app/services/difficulty.py](../../app/services/difficulty.py)

```mermaid
flowchart LR
  Answer --> RecentScores --> Difficulty --> Question
  Memory --> RepetitionCheck --> Question
```

## Verification

Create a Python virtual environment, install requirements.txt and run python -m pytest -q. Run python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 to view the app. Leave provider settings blank for a labeled mock demo.

## Limits

Live provider behavior and assessment quality are not validated.

## Attribution and scope

The repository records the implementation and history. These notes explain the code. Individual feature ownership and independent interview performance have not been assessed. Frameworks, models and datasets retain their own terms. See existing notices. Documentation and configuration improvements were prepared with OpenAI Codex.
