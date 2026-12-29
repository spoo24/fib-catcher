import os

os.environ["LANGSMITH_TRACING"] = "false"  # before the game is imported, as it reads this once

import pytest

import config
import questions
import rounds
import sarvam
import server
import usage
import voice


@pytest.fixture(autouse=True)
def no_paid_calls(monkeypatch, tmp_path):
    """Tests must never spend credits or touch saved clips and rounds."""
    def blocked():
        raise AssertionError("A test tried to call Sarvam")
    monkeypatch.setattr(sarvam, "get_client", blocked)
    monkeypatch.setattr(sarvam, "get_live_client", blocked)
    monkeypatch.setattr(config, "ROUND_SOURCE", "saved")
    monkeypatch.setattr(rounds, "AI_ROUNDS_FILE", tmp_path / "ai_rounds.jsonl")
    monkeypatch.setattr(rounds, "CHECKS_FILE", tmp_path / "checks.jsonl")
    monkeypatch.setattr(usage, "USAGE_FILE", tmp_path / "usage.jsonl")
    monkeypatch.setattr(voice, "AUDIO_DIR", tmp_path)
    monkeypatch.setattr(voice, "LINES_DIR", tmp_path / "lines")
    monkeypatch.setattr(config, "ONLINE", False)
    monkeypatch.setattr(rounds, "BANK_FILE", tmp_path / "question_bank.jsonl")
    # No threads, so nothing is still running after a test, when real calls are possible again.
    monkeypatch.setattr(questions, "in_background", lambda function, *args: function(*args))
    monkeypatch.setattr(server, "prepare_clip", lambda match_id, text: None)
