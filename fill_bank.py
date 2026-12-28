"""Adds checked questions on the topic cards to the bank. Run with: python fill_bank.py

Give card names to fill only those: python fill_bank.py Sports History
It starts one question every few seconds, to stay under Sarvam's limit of 50 calls a minute.
"""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

import questions
import rounds
import topics

GAP = 4  # seconds between questions. Each one takes 3 calls.


def add(topic, subject, difficulty, avoid):
    try:
        question = questions.make_question(topic, subject, difficulty, avoid)
    except Exception as error:
        question = None
        print(f"failed: {topic}, {subject}: {error!r}"[:200], flush=True)
    if question:
        print(f"[{topic}] {question['truth']}\n    myth: {question['myth']}", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with ThreadPoolExecutor(8) as pool:
        for topic in sys.argv[1:] or topics.TOPICS:
            saved = rounds.bank(topic)
            for number, subject in enumerate(topics.TOPICS[topic]["subjects"]):
                # A subject that is in the bank already gets a question about something else.
                avoid = [q["truth"] for q in saved if q["subject"] == subject]
                pool.submit(add, topic, subject, 1 + number % 2, avoid)
                time.sleep(GAP)
    for topic in topics.TOPICS:
        print(f"{topic}: {len(rounds.bank(topic))} questions in the bank")


if __name__ == "__main__":
    main()
