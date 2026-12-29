"""Go through the lies players called unfair: python -m evals.unfair

They come from LangSmith, most reported first. You decide who is right:
- Unfair: it becomes a test case for the reviewer, and leaves the question bank.
- Fair: it becomes a test case too, so the reviewer keeps allowing lies like it.
- Wrong facts: it only leaves the question bank, as the reviewer does not check facts.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import langsmith

import reviewer
import rounds
import tracing

CASES_FILE = Path(__file__).with_name("fairness_cases.json")
DONE_FILE = Path(__file__).with_name("unfair_done.json")  # myths you have already decided on
FACTS = "wrong facts"
MEANINGS = {
    reviewer.FAIR: "a good lie, the player was just fooled",
    "sensitive": "about religion, politics, crime or a tragedy",
    "silly": "nobody would believe it",
    "unrelated": "the lie and the truth could both be right",
    "arguable": "the lie is partly right",
    "detail": "only a name, date or number was changed",
    FACTS: "the lie is actually true, or the truth is wrong",
}


def flagged():
    """Return (question, what each player said was wrong), most reported first."""
    runs = langsmith.Client().list_runs(project_name="fib-catcher", filter='eq(name, "unfair")')
    found = [run.inputs for run in runs]
    said = defaultdict(list)
    for question in found:
        said[question["myth"]].append(question.get("note") or question.get("reason") or "no reason")
    questions = {question["myth"]: question for question in found}
    return sorted(((questions[myth], why) for myth, why in said.items()), key=lambda x: -len(x[1]))


def _load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def decide(question, answer):
    """Save one decision: "fair", FACTS, or one of the problems in reviewer.ADVICE."""
    if answer != FACTS:
        cases = [case for case in _load(CASES_FILE) if case["myth"] != question["myth"]]
        _save(CASES_FILE, [*cases, {**{key: question[key] for key in ("topic", "truth", "myth")},
                                    "expect": answer}])
    if answer != reviewer.FAIR:
        rounds.remove_question(question["myth"])
    _save(DONE_FILE, [*_load(DONE_FILE), question["myth"]])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not tracing.ON:
        sys.exit("Set LANGSMITH_TRACING and LANGSMITH_API_KEY in .env first.")
    done = set(_load(DONE_FILE))
    waiting = [(question, why) for question, why in flagged() if question["myth"] not in done]
    if not waiting:
        return print("Nothing new to go through.")
    answers = list(MEANINGS)
    for question, why in waiting:
        reasons = ", ".join(f"{reason} ({count})" for reason, count in Counter(why).most_common())
        print(f"\n{question['topic']}. Players said: {reasons}"
              f"\n  Lie:   {question['myth']}\n  Truth: {question['truth']}")
        for i, answer in enumerate(answers):
            print(f"    {i} {answer}: {MEANINGS[answer]}")
        choice = input("Number, or Enter to skip: ").strip()
        if choice.isdigit() and int(choice) < len(answers):
            decide(question, answers[int(choice)])
    print("\nDone. Run python check.py to test the reviewer on the new cases.")


if __name__ == "__main__":
    main()
