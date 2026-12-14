![AI Personal Examiner · Practice that adapts to recent answers](docs/portfolio/banner.png)

# AI Personal Examiner

Adaptive technical practice with concept memory, repetition filtering and explicit mock mode.

[View demonstration](https://manikanta-dabbati.github.io/mr-j3-portfolio/#ai-personal-examiner) · [Engineering notes](docs/portfolio/CASE-STUDY.md) · [Implementation](app/services/difficulty.py)

![AI Personal Examiner application screen](docs/portfolio/result.png)

*Local session using the built-in mock examiner.*

## Engineering decision

Adapt using recent answers. The difficulty engine considers a recent scoring window. Concept memory supports repetition checks. A deterministic mock service supports development. Mock scores demonstrate mechanics without validating interview ability.

## Run and verify

Create a Python virtual environment, install requirements.txt and run python -m pytest -q. Run python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 to view the app. Leave provider settings blank for a labeled mock demo.

## Current limits

Live provider behavior and assessment quality are not validated.

## Further reading

[Detailed setup and original documentation](docs/REFERENCE.md) · [Change history](https://github.com/Manikanta-Dabbati/ai-personal-examiner/commits/main)

Paths in the original documentation are relative to the repository root.
