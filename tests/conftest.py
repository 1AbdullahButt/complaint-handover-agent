"""
Shared test setup. pytest runs this automatically.

The `temp_folders` fixture points the agent's data and log folders at a fresh
temporary folder, so tests never touch your real data/ or logs/ folders.
"""

import pytest

from agent import settings


@pytest.fixture(autouse=True)
def temp_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "CASES_DIR", tmp_path / "cases")
    monkeypatch.setattr(settings, "INBOX_FILE", tmp_path / "human_inbox.json")
    monkeypatch.setattr(settings, "DECISIONS_FILE", tmp_path / "decisions.json")
    monkeypatch.setattr(settings, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(settings, "STEP_LOG_FILE", tmp_path / "logs" / "agent.log")
    monkeypatch.setattr(settings, "AUDIT_LOG_FILE", tmp_path / "logs" / "audit_log.jsonl")
    return tmp_path


@pytest.fixture(autouse=True)
def always_offline(monkeypatch):
    """Tests never call the real Claude API, even if .env has a key. Tests of live mode
    switch this off themselves and use a fake client."""
    monkeypatch.setattr(settings, "OFFLINE_MODE", True)


@pytest.fixture(autouse=True)
def ignore_local_env(monkeypatch):
    """Tests behave the same whatever your own .env says: no web login, normal timers.
    Tests of the login or fast timers switch these on themselves."""
    monkeypatch.setattr(settings, "DEMO_PASSWORD", "")
    monkeypatch.setattr(settings, "FAST_TIMERS", False)
