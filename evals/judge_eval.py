"""Scores the judge on hand-labelled explanations and interruptions. Costs a few paise.

Run with: python -m evals.judge_eval
"""

import json
import sys
import time
from pathlib import Path

import judge
import rounds

STATEMENTS = {"seasons": "Seasons happen", "rag": "RAG works", "space": "Astronauts float"}


def find_lie(start):
    return next(s for r in rounds.ROUNDS for s in r["statements"]
                if s["is_lie"] and s["text"].startswith(start))


def explained(lie, said):
    return judge.judge_explanation(lie["text"], lie["truth"], said)


def interrupted(lie, said):
    return judge.interruption(lie["text"], said)


def score(title, file, decide):
    print(f"\n{title}")
    cases = json.loads(Path(__file__).with_name(file).read_text(encoding="utf-8"))
    right, times = 0, []
    for case in cases:
        lie = find_lie(STATEMENTS[case["round"]])
        start = time.perf_counter()
        verdict = decide(lie, case["said"])
        times.append(time.perf_counter() - start)
        # Explanations are marked right or not, interruptions by their kind.
        ok = case["expect"] in (verdict, verdict == "correct")
        right += ok
        print(f"{'ok   ' if ok else 'WRONG'} {verdict:<13} {case['said']}")
    print(f"{right} of {len(cases)} right. "
          f"Typical time {sorted(times)[len(times) // 2]:.2f}s, slowest {max(times):.2f}s")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    score("Explanations", "judge_cases.json", explained)
    score("Interruptions", "interrupt_cases.json", interrupted)


if __name__ == "__main__":
    main()
