"""Scores the judge on hand-labelled explanations. Costs a few paise.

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


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(Path(__file__).with_name("judge_cases.json").read_text(encoding="utf-8"))
    right, times = 0, []
    for case in cases:
        lie = find_lie(STATEMENTS[case["round"]])
        start = time.perf_counter()
        verdict = judge.judge_explanation(lie["text"], lie["truth"], case["said"])
        times.append(time.perf_counter() - start)
        ok = (verdict == "correct") == case["expect"]
        right += ok
        print(f"{'ok   ' if ok else 'WRONG'} {verdict:<13} {case['said']}")
    print(f"\n{right} of {len(cases)} right. "
          f"Typical time {sorted(times)[len(times) // 2]:.2f}s, slowest {max(times):.2f}s")


if __name__ == "__main__":
    main()
