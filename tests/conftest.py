import pytest

import config
import rounds
import sarvam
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
