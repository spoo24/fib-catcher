"""Records the tokens, time and cost of every Sarvam call."""

import json
import logging
import math
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config
import tracing

log = logging.getLogger("fibcatcher")

# Pay-as-you-go prices in rupees without GST, from Sarvam's pricing page on
# 25 December 2026. The sarvam-105b price is introductory until the end of 2026.
LLM_PRICES = {  # per 1 million tokens
    "sarvam-105b": {"input": 10, "cached": 0.25, "output": 25},
    "deepseekv4.1-flash-1214": {"input": 14, "cached": 0.25, "output": 55},
    "sarvam-prism": {"input": 4},  # output is free
}
SPEAK_PRICE = 2.00 / 1000  # per character
LISTEN_PRICE = 0.49 / 60   # per second

USAGE_FILE = Path(__file__).with_name("usage.jsonl")  # one call per line

_match = ContextVar("match", default=None)
_calls = defaultdict(list)  # match id -> its calls, kept until the server restarts
_lock = threading.Lock()

INDIA = timezone(timedelta(hours=5, minutes=30))  # the host's clock is not on Indian time
_spent = {"day": None, "rupees": 0.0}


class BudgetSpent(Exception):
    """Today's hard stop was reached, so no more paid calls are made."""


def today():
    return datetime.now(INDIA).date()


def spent_today():
    """Rupees spent since midnight in India, or since the server started if that is later."""
    return _spent["rupees"] if _spent["day"] == today() else 0.0


@contextmanager
def for_match(match_id):
    """Count every call made inside this block towards one match."""
    token = _match.set(match_id)
    try:
        with tracing.thread(match_id):
            yield
    finally:
        _match.reset(token)


@contextmanager
def measure(step, model, sent=None):
    """Time one call. The caller adds tokens and cost to the yielded dict.

    `sent` and call["reply"] are only for LangSmith. They are not kept in the log file.
    """
    if config.ONLINE and spent_today() >= config.HARD_STOP:
        raise BudgetSpent(f"Rs {config.HARD_STOP} spent today")
    call = {"step": step, "model": model, "cost": 0.0}
    with tracing.model_call(step, model, sent) as finish:
        start = time.perf_counter()
        try:
            yield call
        except Exception:
            call["failed"] = True  # whether it was billed is unknown
            raise
        finally:
            call["seconds"] = round(time.perf_counter() - start, 2)
            reply = call.pop("reply", None)
            _save(call)
            finish(call, reply)


def _save(call):
    match_id = _match.get()
    line = {"time": datetime.now(INDIA).replace(tzinfo=None).isoformat(timespec="seconds"), "match": match_id, **call}
    with _lock:
        _spent.update(day=today(), rupees=spent_today() + call["cost"])
        if match_id:
            _calls[match_id].append(call)
        with USAGE_FILE.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
    details = ", ".join(f"{key} {value}" for key, value in call.items()
                        if key not in ("step", "model", "cost", "seconds"))
    log.info("  %s: %.2fs, Rs %.4f (%s)", call["step"], call["seconds"], call["cost"], details)


def llm(model, reported):
    """Tokens and cost of a chat reply, from the usage the API reports."""
    prices = LLM_PRICES[model]
    cached = getattr(reported.prompt_tokens_details, "cached_tokens", None) or 0
    cost = ((reported.prompt_tokens - cached) * prices["input"]
            + cached * prices["cached"]
            + reported.completion_tokens * prices["output"]) / 1_000_000
    return {"input_tokens": reported.prompt_tokens, "cached_tokens": cached,
            "output_tokens": reported.completion_tokens, "cost": cost}


def decision(model, reported):
    """Tokens and cost of a Prism decision. Only input tokens are billed."""
    tokens = reported.input_tokens
    return {"input_tokens": tokens, "cost": tokens * LLM_PRICES[model]["input"] / 1_000_000}


def speech(text):
    return {"characters": len(text), "cost": len(text) * SPEAK_PRICE}


def listening(audio_seconds):
    billed = math.ceil(audio_seconds)
    return {"audio_seconds": billed, "cost": billed * LISTEN_PRICE}


def forget(match_id):
    """Free the memory. The calls stay in the log file."""
    with _lock:
        _calls.pop(match_id, None)


def summary(match_id):
    """Totals for one match, and for each step in it."""
    with _lock:
        calls = list(_calls.get(match_id, []))
    steps = {}
    for call in calls:
        step = steps.setdefault(call["step"], {
            "step": call["step"], "calls": 0, "tokens": 0, "seconds": 0.0, "cost": 0.0})
        step["calls"] += 1
        step["tokens"] += call.get("input_tokens", 0) + call.get("output_tokens", 0)
        step["seconds"] += call["seconds"]
        step["cost"] += call["cost"]
    return {
        "steps": list(steps.values()),
        "calls": len(calls),
        "tokens": sum(step["tokens"] for step in steps.values()),
        "seconds": sum(step["seconds"] for step in steps.values()),
        "cost": sum(step["cost"] for step in steps.values()),
    }
