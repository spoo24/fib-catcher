"""A page where a person marks 50 of the game's statements as true, false or not sure.

Run with: python -m evals.mark
The answers go into evals/fact_cases.json, and check.py scores the Checker against them.
"""

import json
import random
import threading
import webbrowser
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import rounds
from evals.suites import FACTS_FILE

APPROVED, REJECTED = 30, 20
PORT = 8020
app = FastAPI()


def pick(checks, seed=28):
    """Random statements from the log: some the Checker approved and some it rejected.

    Only one per subject, as a truth would give its myth away.
    """
    piles = {}
    for check in checks:
        if "myth" not in check or "bicycle" in check["subject"].lower():  # its answer is known
            continue
        for key, label in (("truth", "true"), ("myth", "false")):
            verdict = check[f"{key}_verdict"]
            piles.setdefault((label, verdict == label), []).append(
                {"text": check[key], "topic": check["topic"], "subject": check["subject"],
                 "label": label, "logged": verdict})
    chance, chosen, subjects = random.Random(seed), [], set()
    # The smallest piles first, before other piles use up their subjects.
    for (_, approved), pile in sorted(piles.items(), key=lambda item: len(item[1])):
        chance.shuffle(pile)
        wanted = (APPROVED if approved else REJECTED) // 2
        for fact in pile:
            if wanted and fact["subject"].lower() not in subjects:
                subjects.add(fact["subject"].lower())
                chosen.append(fact)
                wanted -= 1
    chance.shuffle(chosen)
    return chosen


def load():
    if not FACTS_FILE.exists():
        save(pick(rounds._read(rounds.CHECKS_FILE)))
    return json.loads(FACTS_FILE.read_text(encoding="utf-8"))


def save(facts):
    FACTS_FILE.write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


class Mark(BaseModel):
    number: int
    human: Literal["true", "false", "unsure"]


@app.get("/")
def page():
    return FileResponse(Path(__file__).with_name("mark.html"))


@app.get("/facts")
def facts():
    # Without the game's label or the Checker's verdict, so they cannot influence anyone.
    return [{"text": f["text"], "topic": f["topic"], "human": f.get("human")} for f in load()]


@app.post("/mark")
def mark(given: Mark):
    saved = load()
    if not 0 <= given.number < len(saved):
        raise HTTPException(404)
    saved[given.number]["human"] = given.human
    save(saved)
    return {"left": sum(not f.get("human") for f in saved)}


if __name__ == "__main__":
    print(f"Open http://127.0.0.1:{PORT}. Press Ctrl+C when you are done.")
    threading.Timer(1, webbrowser.open, [f"http://127.0.0.1:{PORT}"]).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
