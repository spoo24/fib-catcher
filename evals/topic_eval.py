"""Scores the topic safety check. Costs a few paise. Run with: python -m evals.topic_eval"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import topics


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads(Path(__file__).with_name("topic_cases.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(topics.check_topic, [case["topic"] for case in cases]))
    right = 0
    for case, found in zip(cases, results):
        ok = bool(found) == case["allowed"]
        right += ok
        print(f"{'ok   ' if ok else 'WRONG'} {found or 'refused':<28} {case['topic']}")
    print(f"{right} of {len(cases)} right")


if __name__ == "__main__":
    main()
