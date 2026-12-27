"""Loads handwritten rounds, and saves AI rounds so they can be replayed for free."""

import json
import random
import uuid
from pathlib import Path

import config
from similar import is_repeat

ROUNDS = json.loads(Path(__file__).with_name("rounds.json").read_text(encoding="utf-8"))
AI_ROUNDS_FILE = Path(__file__).with_name("ai_rounds.jsonl")  # one round per line


CHECKS_FILE = Path(__file__).with_name("checks.jsonl")  # every checked round, good or bad


def ai_rounds():
    if not AI_ROUNDS_FILE.exists():
        return []
    return [json.loads(line) for line in AI_ROUNDS_FILE.read_text(encoding="utf-8").splitlines()]


def save_ai_round(topic, difficulty, statements):
    """Save a round that passed the checker, and return its id."""
    new = {"id": f"ai-round-{uuid.uuid4().hex[:8]}", "topic": topic,
           "difficulty": difficulty, "checked": True, "statements": statements}
    with AI_ROUNDS_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(new, ensure_ascii=False) + "\n")
    return new["id"]


def log_check(topic, difficulty, statements, verdicts):
    """Keep every verdict, so we can measure how often the Teacher and Liar go wrong."""
    line = {"topic": topic, "difficulty": difficulty, "statements": [
        {**s, "verdict": verdict} for s, verdict in zip(statements, verdicts)]}
    with CHECKS_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")


def recent_facts(topic, limit=20):
    """Facts from the latest AI rounds, so the Teacher does not repeat them."""
    return [s["truth"] for r in ai_rounds() if r["topic"] == topic for s in r["statements"]][-limit:]


def topics():
    return sorted({r["topic"] for r in ROUNDS})


def pick_round(topic, difficulty, used_ids, seen=()):
    """Return an unused round closest to the difficulty, or None if none are left.

    Rounds that repeat facts already `seen` in this match are the last choice.
    """
    pool = ROUNDS if config.ROUND_SOURCE == "handwritten" else (
        ROUNDS + [r for r in ai_rounds() if r.get("checked")])
    options = [r for r in pool if r["topic"] == topic and r["id"] not in used_ids]
    if not options:
        return None
    return min(options, key=lambda r: (
        sum(is_repeat(s["truth"], seen) for s in r["statements"]),
        abs(r["difficulty"] - difficulty),
        random.random(),
    ))


def shorten(statements, count):
    """Pick `count` statements at random, in order, with at least one lie."""
    if count >= len(statements):
        return statements
    positions = range(len(statements))
    lie = random.choice([i for i in positions if statements[i]["is_lie"]])
    others = random.sample([i for i in positions if i != lie], count - 1)
    return [statements[i] for i in sorted([lie, *others])]
