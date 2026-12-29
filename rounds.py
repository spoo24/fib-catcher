"""Loads handwritten rounds, and saves AI rounds so they can be replayed for free."""

import json
import logging
import random
import threading
import uuid
from pathlib import Path

import config
from similar import is_repeat

log = logging.getLogger("fibcatcher")

ROUNDS = json.loads(Path(__file__).with_name("rounds.json").read_text(encoding="utf-8"))
AI_ROUNDS_FILE = Path(__file__).with_name("ai_rounds.jsonl")  # one round per line
CHECKS_FILE = Path(__file__).with_name("checks.jsonl")  # every checked question, good or bad
BANK_FILE = Path(__file__).with_name("question_bank.jsonl")  # questions that passed the checker
_lock = threading.Lock()


def _read(path):
    """Return the saved items, skipping damaged lines so they cannot stop a match."""
    if not path.exists():
        return []
    with _lock:
        lines = path.read_bytes().splitlines()
    items = []
    for number, line in enumerate(lines, 1):
        try:
            item = json.loads(line) if line.strip() else None
        except ValueError:
            log.warning("Skipped a damaged line: %s, line %d", path.name, number)
            continue
        if isinstance(item, dict):
            items.append(item)
    return items


def _append(path, item):
    line = json.dumps(item, ensure_ascii=False).encode() + b"\n"
    with _lock, path.open("a+b") as file:
        # If the last line was cut off, start a new one instead of adding to it.
        if file.seek(0, 2):
            file.seek(-1, 2)
            if file.read(1) != b"\n":
                line = b"\n" + line
        file.write(line)


def _on_topic(items, topic):
    return [item for item in items if item["topic"].casefold() == topic.casefold()]


def ai_rounds():
    return _read(AI_ROUNDS_FILE)


def save_ai_round(topic, difficulty, statements):
    """Save a round that passed the checker, and return its id."""
    new = {"id": f"ai-round-{uuid.uuid4().hex[:8]}", "topic": topic,
           "difficulty": difficulty, "truths_checked": True, "statements": statements}
    _append(AI_ROUNDS_FILE, new)
    return new["id"]


def log_check(topic, difficulty, subject, question, verdicts, problem=""):
    """Keep every verdict, so we can measure how often the writer goes wrong."""
    line = {"topic": topic, "difficulty": difficulty, "subject": subject, **question,
            "truth_verdict": verdicts[0], "myth_verdict": verdicts[1], "review": problem}
    _append(CHECKS_FILE, line)


def recent_facts(topic, limit=20):
    """Facts from the latest AI rounds, so new questions do not repeat them."""
    return [s["truth"] for r in _on_topic(ai_rounds(), topic) for s in r["statements"]][-limit:]


def recent_subjects(topic, limit=30):
    """Subjects from the latest AI rounds, so the next match covers other ones."""
    return [s["subject"] for r in _on_topic(ai_rounds(), topic)
            for s in r["statements"] if "subject" in s][-limit:]


def bank(topic):
    """Every saved question on a topic that has passed the checker."""
    return _on_topic(_read(BANK_FILE), topic)


def save_question(topic, question):
    """Add a checked question to the bank, unless it already has one much like it."""
    if is_repeat(question["truth"], [q["truth"] for q in bank(topic)]):
        return
    _append(BANK_FILE, {"topic": topic, **question})



def remove_question(myth):
    """Take a question out of the bank, such as one that players found unfair."""
    kept = [question for question in _read(BANK_FILE) if question["myth"] != myth]
    with _lock:
        BANK_FILE.write_bytes(b"".join(
            json.dumps(question, ensure_ascii=False).encode() + b"\n" for question in kept))


def topics():
    return sorted({r["topic"] for r in ROUNDS})


def pick_round(topic, difficulty, used_ids, seen=()):
    """Return an unused round closest to the difficulty, or None if none are left.

    Rounds that repeat facts already `seen` in this match are the last choice.
    """
    pool = ROUNDS if config.ROUND_SOURCE == "handwritten" else (
        # Older rounds may hide a wrong truth behind a lie, so they are not played again.
        ROUNDS + [r for r in ai_rounds() if r.get("truths_checked")])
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
