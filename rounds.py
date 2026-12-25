"""Loads handwritten rounds. AI-generated rounds will be added here later."""

import json
from pathlib import Path

ROUNDS = json.loads(Path(__file__).with_name("rounds.json").read_text(encoding="utf-8"))


def topics():
    return sorted({r["topic"] for r in ROUNDS})


def pick_round(topic, difficulty, used_ids):
    """Return the unused round closest to the difficulty, or None if none are left."""
    options = [r for r in ROUNDS if r["topic"] == topic and r["id"] not in used_ids]
    if not options:
        return None
    return min(options, key=lambda r: abs(r["difficulty"] - difficulty))
