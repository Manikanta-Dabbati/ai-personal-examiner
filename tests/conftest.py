"""Pytest configuration: run all tests in mock mode with an isolated database.

Must set environment variables BEFORE any app module is imported.
"""
import os
import tempfile

import dotenv

# Tests must be hermetic: never read developer .env files (app.config uses
# load_dotenv(override=True), which would otherwise beat the empty key below).
dotenv.load_dotenv = lambda *a, **k: None

# Force mock mode and an isolated DB for the whole test run.
os.environ["GEMINI_API_KEY"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["EXAMINER_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="examiner-tests-"), "examiner_test.db")

# Remove any leftover test database so tests start clean.
if os.path.exists(os.environ["EXAMINER_DB_PATH"]):
    os.remove(os.environ["EXAMINER_DB_PATH"])
