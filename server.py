"""Web server. Start with: python server.py"""

import logging
import threading
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import (
    FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import config
import graph
import judge
import rounds
import sarvam
import usage
import voice

logging.basicConfig(level=logging.WARNING, format="%(message)s")
log = logging.getLogger("fibcatcher")
log.setLevel(logging.INFO)

MAX_RECORDING_BYTES = 2_000_000
MAX_LIVE_BYTES = 25 * voice.LIVE_BYTES_PER_SECOND

app = FastAPI(title="Fib Catcher")
# One request at a time per match, so a double click cannot score twice.
locks = defaultdict(threading.Lock)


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
        "max_rounds": config.MAX_ROUNDS,
        "win_score": config.WIN_SCORE,
        "player_score": state["player_score"],
        "ai_score": state["ai_score"],
        "last": state["last"],
        "over": over,
    }
    if over:
        view["result"] = state["result"]
        view["lies"] = state["lies"]
        if config.SHOW_USAGE:
            view["usage"] = usage.summary(match_id)
    elif graph.waiting_at(match_id) == "wait_for_round":
        view["needs_round"] = True
    else:
        view["source"] = state["source"]
        view["statement"] = state["statements"][state["index"]]["text"]
        view["statement_number"] = state["index"] + 1
        view["statement_count"] = len(state["statements"])
    return view


def current_state(match_id, turn):
    """Return the match state, or an error if this turn is not the current one."""
    state = graph.get_state(match_id)
    if not state:
        raise HTTPException(404, "Match not found. Start a new one.")
    if graph.waiting_at(match_id) != "play" or turn != state["turn"]:
        raise HTTPException(409, "That turn has already been played.")
    return state


def call_voice(match_id, function, *args):
    try:
        with usage.for_match(match_id):
            return function(*args)
    except sarvam.KeyMissing as error:
        raise HTTPException(503, "Voice is not set up on the server.") from error
    except Exception as error:
        log.exception("Sarvam voice call failed")
        raise HTTPException(502, "The voice service did not respond.") from error


@app.get("/")
def home():
    # no-cache makes the browser check for a newer page every time.
    return FileResponse(Path(__file__).parent / "static" / "index.html",
                        headers={"Cache-Control": "no-cache"})


@app.get("/{name}.js")
def script(name: Literal["mic", "live"]):
    return FileResponse(Path(__file__).parent / "static" / f"{name}.js",
                        media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/setup")
def setup():
    return {
        "topics": rounds.topics(),
        "max_rounds": config.MAX_ROUNDS,
        "win_score": config.WIN_SCORE,
        "voice_interrupt": config.VOICE_INTERRUPT,
    }


@app.post("/api/matches")
def new_match(body: NewMatch):
    if body.topic not in rounds.topics():
        raise HTTPException(400, "Unknown topic")
    match_id = uuid.uuid4().hex
    return public_view(match_id, graph.start_match(match_id, body.topic))


@app.post("/api/matches/{match_id}/rounds")
def next_round(match_id: str):
    """Write the next round. This can take several seconds."""
    if not graph.get_state(match_id):
        raise HTTPException(404, "Match not found. Start a new one.")
    with locks[match_id]:
        if graph.waiting_at(match_id) != "wait_for_round":
            raise HTTPException(409, "This round has already started.")
        return public_view(match_id, graph.next_round(match_id))


@app.post("/api/matches/{match_id}/turns")
def play_turn(match_id: str, body: Turn):
    current_state(match_id, body.turn)
    with locks[match_id]:
        current_state(match_id, body.turn)
        state = graph.take_turn(match_id, body.objected, body.explanation)
    return public_view(match_id, state)


@app.get("/api/matches/{match_id}")
def get_match(match_id: str):
    """The page asks for this at the end, once every reaction has been counted."""
    state = graph.get_state(match_id)
    if not state:
        raise HTTPException(404, "Match not found. Start a new one.")
    view = public_view(match_id, state)
    if view["over"]:
        total = usage.summary(match_id)
        log.info("match %s total: %d calls, %d tokens, Rs %.2f without GST",
                 match_id[:8], total["calls"], total["tokens"], total["cost"])
    return view


@app.get("/api/matches/{match_id}/reaction")
def reaction_audio(match_id: str, turn: int, part: int = Query(ge=0)):
    """One line of what the AI says about the previous turn."""
    state = graph.get_state(match_id)
    if not state:
        raise HTTPException(404, "Match not found. Start a new one.")
    lines = state["last"].get("speech", [])
    if turn != state["turn"] or part >= len(lines):
        raise HTTPException(409, "There is nothing to say for that turn.")
    path = call_voice(match_id, voice.speak, lines[part])
    return FileResponse(path, media_type="audio/mpeg")


@app.get("/api/matches/{match_id}/audio")
def statement_audio(match_id: str, turn: int):
    state = current_state(match_id, turn)
    path = call_voice(match_id, voice.speak, state["statements"][state["index"]]["text"])
    return FileResponse(path, media_type="audio/mpeg")


@app.post("/api/matches/{match_id}/transcript")
async def objection_transcript(match_id: str, turn: int, request: Request,
                               seconds: float = Query(default=0, ge=0, le=60),
                               interrupted: bool = False):
    """Turn a recording into text, and say whether it is an objection.

    Pressing the button always means an objection. Talking over the AI has to be checked.
    """
    state = current_state(match_id, turn)
    audio = await request.body()
    if not audio:
        raise HTTPException(400, "The recording is empty.")
    if len(audio) > MAX_RECORDING_BYTES:
        raise HTTPException(413, "The recording is too long.")
    content_type = request.headers.get("content-type", "audio/webm")
    text = await run_in_threadpool(
        call_voice, match_id, voice.transcribe, audio, content_type, seconds)
    return await understood(match_id, state, text, interrupted)


@app.websocket("/api/matches/{match_id}/listen")
async def listen_live(socket: WebSocket, match_id: str, turn: int, interrupted: bool = False):
    """The same as the transcript, but it sends the words back while the player talks.

    The page sends raw audio, then "end". If this fails, it closes without an answer, and the
    page sends the whole recording to the transcript instead.
    """
    await socket.accept()
    try:
        state = current_state(match_id, turn)
    except HTTPException:
        await socket.close(1008)
        return

    async def chunks():
        size = 0
        while size < MAX_LIVE_BYTES:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect
            if message.get("text") == "end":
                return
            if message.get("bytes"):
                size += len(message["bytes"])
                yield message["bytes"]

    async def on_partial(text):
        await socket.send_json({"partial": text})

    try:
        with usage.for_match(match_id):
            text = await voice.transcribe_live(chunks(), on_partial)
        await socket.send_json(await understood(match_id, state, text, interrupted))
        await socket.close()
    except WebSocketDisconnect:
        pass  # the player cancelled
    except Exception:
        log.exception("Live speech to text failed")
        try:
            await socket.close(1011)
        except RuntimeError:
            pass  # already closed


async def understood(match_id, state, text, interrupted):
    objection = bool(text)
    if text and interrupted:
        statement = state["statements"][state["index"]]["text"]
        objection = await run_in_threadpool(is_objection, match_id, statement, text)
    return {"text": text, "objection": objection}


def is_objection(match_id, statement, text):
    try:
        with usage.for_match(match_id):
            return judge.is_objection(statement, text)
    except Exception:
        # Carry on with the lesson. The player can still use the button.
        log.exception("Could not check the interruption")
        return False


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
