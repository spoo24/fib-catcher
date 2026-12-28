"""Shows questions for a topic, so a person can judge them. Costs a few paise.

Run with: python -m evals.question_eval Karnataka
"""

import sys
import tempfile
import time
from pathlib import Path

import graph
import rounds
import server


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    server.config.ROUND_SOURCE = "ai"
    # Keep these out of the saved rounds.
    folder = Path(tempfile.mkdtemp())
    rounds.AI_ROUNDS_FILE, rounds.CHECKS_FILE = folder / "rounds", folder / "checks"
    rounds.BANK_FILE = folder / "bank"
    for number, topic in enumerate(sys.argv[1:] or ["Discover India"]):
        start, match = time.time(), f"eval-{number}"
        name, subjects = server.choose_topic(match, topic)
        graph.start_match(match, name, subjects)
        state = graph.next_round(match)
        print(f"\n## {name}: first round after {time.time() - start:.1f}s")
        # The first 3 make up the round. The rest are what was written alongside them.
        stock = graph._stocks[match]
        spare = stock.take(8, 0, 1, 15)
        for question in state["statements"] + spare:
            print(f"  true: {question['truth']}\n  myth: {question['myth']}\n")


if __name__ == "__main__":
    main()
