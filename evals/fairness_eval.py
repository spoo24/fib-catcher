"""Scores the reviewer on questions a person labelled fair or unfair. Costs a few paise.

Run with: python -m evals.fairness_eval
Add --bank to list the questions in the bank it would reject.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import reviewer
import rounds

CASES = json.loads(Path(__file__).with_name("fairness_cases.json").read_text(encoding="utf-8"))


GAP = 0.6  # seconds between calls. Sarvam allows 120 a minute.


def review_all(questions):
    with ThreadPoolExecutor(4) as pool:
        jobs = []
        for question in questions:
            jobs.append(pool.submit(reviewer.review, question["topic"], question))
            time.sleep(GAP)
        return [job.result() for job in jobs]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if "--bank" in sys.argv:
        saved = rounds._read(rounds.BANK_FILE)
        bad = [(v, q) for v, q in zip(review_all(saved), saved) if v != reviewer.FAIR]
        for verdict, q in sorted(bad, key=lambda pair: pair[0]):
            print(f"{verdict} | {q['topic']}\n  true: {q['truth']}\n  myth: {q['myth']}")
        print(f"\n{len(bad)} of {len(saved)} rejected")
        return
    verdicts = review_all(CASES)
    for expect_fair, name in ((True, "fair kept"), (False, "unfair caught")):
        group = [(c, v) for c, v in zip(CASES, verdicts) if (c["expect"] == "fair") == expect_fair]
        wrong = [(c, v) for c, v in group if (v == "fair") != expect_fair]
        print(f"{name}: {len(group) - len(wrong)} of {len(group)}")
        for case, verdict in wrong:
            print(f"  expected {case['expect']}, got {verdict}: {case['myth']}")


if __name__ == "__main__":
    main()
