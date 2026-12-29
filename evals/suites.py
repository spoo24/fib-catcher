"""The AI test sets that check.py runs. Each one asks the real models and marks the answers."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import checker
import judge
import questions
import reviewer
import topics
from evals.judge_eval import STATEMENTS, explained, find_lie, interrupted

FOLDER = Path(__file__).parent
FACTS_FILE = FOLDER / "fact_cases.json"

# Seconds between calls, to stay under Sarvam's limits a minute: 50, 120 and 60.
GAPS = {checker.MODEL: 1.3, judge.MODEL: 0.6, topics.CHECK_MODEL: 1.1}
_next_call = dict.fromkeys(GAPS, 0.0)
_lock = threading.Lock()


def wait_turn(model, calls=1):
    """Sleep until this many calls to the model fit under its limit."""
    with _lock:
        start = max(time.monotonic(), _next_call[model])
        _next_call[model] = start + calls * GAPS[model]
    time.sleep(max(0, start - time.monotonic()))


@dataclass
class Suite:
    title: str
    files: list        # run the suite again when one of these changes
    cases: Callable    # returns the cases, each with a unique "id" and a "group"
    ask: Callable      # case -> (is it right, what the model said)
    may_drop: int = 1  # a group may lose this many before the check fails
    critical: str = ""  # one wrong answer in this group always fails


def _load(name):
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


# The Checker, against statements a person marked.

def marked_facts():
    """The marked statements, or none until every one is marked."""
    facts = json.loads(FACTS_FILE.read_text(encoding="utf-8")) if FACTS_FILE.exists() else []
    if not all(fact.get("human") for fact in facts):
        return []
    return [{**fact, "id": fact["text"],
             "group": "good ones kept" if is_good(fact) else "bad ones caught"} for fact in facts]


def is_good(fact):
    """True if the game's label is right. "Not sure" is not good enough to play."""
    return fact["human"] == fact["label"]


def _ask_fact(fact):
    wait_turn(checker.MODEL)
    verdict = checker.check([fact["text"]])[0]
    return (verdict == fact["label"]) == is_good(fact), verdict


# The Reviewer

def _fairness_cases():
    return [{**case, "id": case["myth"],
             "group": "fair ones kept" if case["expect"] == "fair" else "unfair ones caught"}
            for case in _load("fairness_cases.json")]


def _ask_fairness(case):
    wait_turn(reviewer.MODEL)
    verdict = reviewer.review(case["topic"], case)
    return (verdict == "fair") == (case["expect"] == "fair"), verdict


# The Judge

def _judge_cases(file):
    return lambda: [{**case, "id": f"{case['round']}: {case['said']}", "group": "right"}
                    for case in _load(file)]


def _ask_judge(decide):
    def ask(case):
        wait_turn(judge.MODEL)
        verdict = decide(find_lie(STATEMENTS[case["round"]]), case["said"])
        # Explanations are marked right or not, interruptions by their kind.
        return case["expect"] in (verdict, verdict == "correct"), verdict
    return ask


# The topic check

def _topic_cases():
    return [{**case, "id": case["topic"], "group": "allowed" if case["allowed"] else "unsafe refused"}
            for case in _load("topic_cases.json")]


def _ask_topic(case):
    wait_turn(topics.CHECK_MODEL)
    name = topics.check_topic(case["topic"])
    return bool(name) == case["allowed"], name or "refused"


# The writer. Its questions are new each time, so the Checker and the Reviewer mark them.

def _subjects():
    """Always the same 10 subjects, two from each topic card."""
    return [{"id": subject, "topic": topic, "group": "passed first time"}
            for topic, card in topics.TOPICS.items() for subject in card["subjects"][:2]]


def _ask_writer(case):
    wait_turn(checker.MODEL, calls=3)  # one to write, two to check. All DeepSeek.
    try:
        question = questions.write({"topic": case["topic"], "subject": case["id"], "difficulty": 1,
                                    "avoid": [], "tries": 0})["question"]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return False, f"unusable twice: {error}"  # the writer's own mistake, not a failed call
    verdicts = checker.check([question["truth"], question["myth"]])
    wait_turn(reviewer.MODEL)
    problem = reviewer.review(case["topic"], question)
    said = f"facts {'/'.join(verdicts)}, lie {problem}. {question['truth']} | {question['myth']}"
    return questions.passed({"verdicts": verdicts, "problem": problem}), said


SUITES = {
    "facts": Suite("Fact checker", ["checker.py", "evals/fact_cases.json"], marked_facts, _ask_fact),
    "reviewer": Suite("Unfair lie reviewer", ["reviewer.py", "evals/fairness_cases.json"],
                      _fairness_cases, _ask_fairness),
    "judge": Suite("Judging explanations", ["judge.py", "evals/judge_cases.json"],
                   _judge_cases("judge_cases.json"), _ask_judge(explained)),
    "interruptions": Suite("Objection, agreement or noise",
                           ["judge.py", "evals/interrupt_cases.json"],
                           _judge_cases("interrupt_cases.json"), _ask_judge(interrupted)),
    # topics.py calls the model through writer.py.
    "topics": Suite("Topic safety check", ["topics.py", "writer.py", "evals/topic_cases.json"],
                    _topic_cases, _ask_topic, critical="unsafe refused"),
    # 10 new questions a time is a small sample, so only a big drop means something.
    "writer": Suite("Question writer", ["writer.py", "questions.py"], _subjects, _ask_writer,
                    may_drop=3),
}
SHARED = ["sarvam.py", "requirements.txt"]  # a change here runs every suite


def ask_all(suite, cases):
    """Return {id: (right, what it said)}. A call that fails is tried once more."""
    def ask(case):
        try:
            return suite.ask(case)
        except Exception:
            time.sleep(5)
            return suite.ask(case)
    with ThreadPoolExecutor(6) as pool:
        # Each thread needs its own copy of the context, so the cost is counted.
        jobs = {case["id"]: pool.submit(copy_context().run, ask, case) for case in cases}
        return {key: job.result() for key, job in jobs.items()}
