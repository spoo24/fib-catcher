"""Web server. Start with: python server.py"""

import logging
import threading
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import game
import graph
import rounds

logging.basicConfig(level=logging.WARNING, format="%(message)s")
logging.getLogger("fibcatcher").setLevel(logging.INFO)

app = FastAPI(title="Fib Catcher")
lock = threading.Lock()  # one turn at a time, so a double click cannot score twice


class NewMatch(BaseModel):
    topic: str


class Turn(BaseModel):
    turn: int
    objected: bool
    explanation: str = Field(default="", max_length=1000)


def public_view(match_id, state):
    """What the browser may see. Never include which statement is a lie."""
    over = "result" in state
    view = {
        "match_id": match_id,
        "turn": state["turn"],
        "round": state["round_number"],
        "max_rounds": game.MAX_ROUNDS,
        "win_score": game.WIN_SCORE,
        "player_score": state["player_score"],
        "ai_score": state["ai_score"],
        "last": state["last"],
        "over": over,
    }
    if over:
        view["result"] = state["result"]
        view["lies"] = state["lies"]
    else:
        view["statement"] = state["statements"][state["index"]]["text"]
        view["statement_number"] = state["index"] + 1
        view["statement_count"] = len(state["statements"])
    return view


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/topics")
def list_topics():
    return rounds.topics()


@app.post("/api/matches")
def new_match(body: NewMatch):
    if body.topic not in rounds.topics():
        raise HTTPException(400, "Unknown topic")
    match_id = uuid.uuid4().hex
    return public_view(match_id, graph.start_match(match_id, body.topic))


@app.post("/api/matches/{match_id}/turns")
def play_turn(match_id: str, body: Turn):
    with lock:
        state = graph.get_state(match_id)
        if not state:
            raise HTTPException(404, "Match not found. Start a new one.")
        if "result" in state or body.turn != state["turn"]:
            raise HTTPException(409, "That turn has already been played.")
        state = graph.take_turn(match_id, body.objected, body.explanation)
    return public_view(match_id, state)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
