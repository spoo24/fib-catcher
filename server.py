"""Web server. Start with: python server.py"""

import logging
import os
import random
import threading
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import copy_context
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
import game
import graph
import judge
import limits
import questions
import reactions
import rounds
import sarvam
import topics
import tracing
import usage
import voice
import writer

logging.basicConfig(level=logging.WARNING, format="%(message)s")
log = logging.getLogger("fibcatcher")
log.setLevel(logging.INFO)

MAX_RECORDING_BYTES = 2_000_000
MAX_LIVE_BYTES = 25 * voice.LIVE_BYTES_PER_SECOND



def warm_up():
    """Load what the first player would otherwise wait for, and voice the fixed lines."""
    try:
        client = sarvam.get_client()
        client.chat, client.decisions, client.speech_to_text  # the library loads these on first use
        sarvam.get_live_client().speech_to_text_realtime_streaming
    except Exception as error:
        log.info("Not warmed up: %r", error)
    for line in [*reactions.INTROS, *sum(reactions.CATCHPHRASES.values(), [])]:
        prepare_clip(None, line)


@asynccontextmanager
async def lifespan(app):
    questions.in_background(warm_up)
    yield


app = FastAPI(title="Fib Catcher", lifespan=lifespan)
# One request at a time per match, so a double click cannot score twice.
locks = defaultdict(threading.Lock)
listens = Counter()  # match id -> recordings sent, each of which costs money
flagged = defaultdict(set)  # match id -> the lies its player called unfair


class NewMatch(BaseModel):
    topic: str


class Turn(BaseModel):
    turn: int
    objected: bool
    agreed: bool = False  # the player said it is true. False if they said nothing.
    explanation: str = Field(default="", max_length=1000)


class Unfair(BaseModel):
    lie: int = Field(ge=0)  # its place in the list on the final screen
    reason: Literal["facts", "arguable", "detail", "silly", "sensitive", "other"]
    note: str = Field(default="", max_length=200)  # the player's own words


def public_view(match_id, state):
    """What the browser may see. Never include which statement is a lie."""
    over = "result" in state
    view = {
        "match_id": match_id,
        "turn": state["turn"],
        "round": state["round_number"],
        "max_rounds": config.MAX_ROUNDS,
        "win_score": game.win_score(),
        "player_score": state["player_score"],
        "ai_score": state["ai_score"],
        "last": state["last"],
        "over": over,
        "topic": state["topic"],
    }
    if over:
        view["result"] = state["result"]
        view["lies"] = state["lies"]
        view["closing"] = state["closing"]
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
    except usage.BudgetSpent as error:
        raise HTTPException(503, "Professor Fib has lost his voice for today.") from error
    except Exception as error:
        log.exception("Sarvam voice call failed")
        raise HTTPException(502, "The voice service did not respond.") from error


@app.get("/")
def home():
    # no-cache makes the browser check for a newer page every time.
    return FileResponse(Path(__file__).parent / "static" / "index.html",
                        headers={"Cache-Control": "no-cache"})


@app.get("/style.css")
def style():
    return FileResponse(Path(__file__).parent / "static" / "style.css",
                        media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/share.png")
def share_picture():
    """The picture shown under the link when someone shares the game."""
    return FileResponse(Path(__file__).parent / "static" / "share.png", media_type="image/png")


@app.get("/{name}.js")
def script(name: Literal["mic", "live", "samples", "share"]):
    return FileResponse(Path(__file__).parent / "static" / f"{name}.js",
                        media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/setup")
def setup():
    return {
        "topics": [
            {"name": name, **{key: topic[key] for key in ("icon", "colour", "teaser")}}
            for name, topic in topics.TOPICS.items() if name in playable_topics()
        ],
        "own_topic": config.ROUND_SOURCE == "ai",
        "max_rounds": config.MAX_ROUNDS,
        "statements": config.STATEMENTS_PER_ROUND,
        "win_score": game.win_score(),
        "points": {"catch": game.CATCH_POINTS, "explain": game.EXPLAIN_POINTS,
                   "agree": game.AGREE_POINTS,
                   "missed": game.MISSED_LIE_POINTS, "wrong": game.WRONG_OBJECTION_POINTS},
        "voice_interrupt": config.VOICE_INTERRUPT,
        "recorded": tracing.ON,  # the page tells players that a record is kept
    }


@app.post("/api/matches")
def new_match(body: NewMatch, request: Request):
    refused = limits.refusal(request)
    if refused:
        raise HTTPException(429, refused)
    for old in graph.forget_old_matches():
        locks.pop(old, None)
        flagged.pop(old, None)
        listens.pop(old, None)
    match_id = uuid.uuid4().hex
    name, subjects = choose_topic(match_id, " ".join(body.topic.split()))
    return public_view(match_id, graph.start_match(match_id, name, subjects))


def playable_topics():
    """Without the AI, only topics with handwritten rounds can be played."""
    return list(topics.TOPICS) if config.ROUND_SOURCE == "ai" else rounds.topics()


def choose_topic(match_id, typed):
    """Return the name and subjects of a card, or of a typed topic that passes the check."""
    card = topics.find_card(typed)
    if card in playable_topics():
        return card, topics.TOPICS[card]["subjects"]
    if config.ROUND_SOURCE != "ai":
        raise HTTPException(400, "Unknown topic")
    if not 2 <= len(typed) <= topics.MAX_LENGTH:
        raise HTTPException(400, f"Type a topic of 2 to {topics.MAX_LENGTH} letters.")
    try:
        # Look for subjects while the topic is checked. They are thrown away if it is refused.
        with usage.for_match(match_id), ThreadPoolExecutor(2) as pool:
            checking = pool.submit(copy_context().run, topics.check_topic, typed)
            naming = pool.submit(copy_context().run, writer.name_subjects, typed,
                                 rounds.recent_subjects(typed))
        name = checking.result()
        subjects = naming.result() if name else []
    except Exception as error:
        log.exception("Topic check failed")
        raise HTTPException(503, "I could not check that topic. Try again, or pick a card.") from error
    if name is None:
        raise HTTPException(400, "I can't teach that one. Try something else, or pick a card.")
    return name, subjects


@app.post("/api/matches/{match_id}/rounds")
def next_round(match_id: str):
    """Start the next round. It is usually ready, or nearly ready, by now."""
    if not graph.get_state(match_id):
        raise HTTPException(404, "Match not found. Start a new one.")
    with locks[match_id]:
        if graph.waiting_at(match_id) != "wait_for_round":
            raise HTTPException(409, "This round has already started.")
        state = graph.next_round(match_id)
    if "result" not in state and not state["statements"]:
        raise HTTPException(503, "I could not find enough good facts for that. Try again.")
    statements = state["statements"]
    # What the AI may say next: the statements first, then what it says after each one.
    replies = [s["truth"] if s["is_lie"] else s.get("explanation", "") for s in statements]
    for text in filter(None, [s["text"] for s in statements] + replies):
        questions.in_background(prepare_clip, match_id, text)
    return public_view(match_id, state)


def prepare_clip(match_id, text):
    """Voice a statement before it is needed, so there is no gap between statements."""
    try:
        with usage.for_match(match_id):
            voice.speak(text)
    except Exception as error:
        log.info("  clip not prepared: %r", error)  # it is tried again when it is needed


@app.get("/api/intro")
def intro_audio():
    """An opening line to play while the first questions are being written."""
    path = call_voice(None, voice.speak, random.choice(reactions.INTROS))
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/matches/{match_id}/turns")
def play_turn(match_id: str, body: Turn):
    current_state(match_id, body.turn)
    with locks[match_id]:
        current_state(match_id, body.turn)
        state = graph.take_turn(match_id, body.objected, body.explanation, body.agreed)
    if "closing" in state:  # voice it while the last reaction plays
        questions.in_background(prepare_clip, match_id, state["closing"])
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


@app.post("/api/matches/{match_id}/unfair")
def flag_unfair(match_id: str, body: Unfair):
    """A player says a lie was unfair. Each lie counts once per match."""
    state = graph.get_state(match_id)
    if "result" not in state or body.lie >= len(state["lies"]):
        raise HTTPException(404, "That lie was not found.")
    with locks[match_id]:
        if body.lie not in flagged[match_id]:
            flagged[match_id].add(body.lie)
            tracing.unfair(match_id, state["topic"], state["lies"][body.lie], body.reason, body.note)
    return {"ok": True}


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


@app.get("/api/matches/{match_id}/closing")
def closing_audio(match_id: str):
    """How the AI sums up a finished match."""
    state = graph.get_state(match_id)
    if "closing" not in state:
        raise HTTPException(404, "That match is not over.")
    return FileResponse(call_voice(match_id, voice.speak, state["closing"]), media_type="audio/mpeg")


@app.get("/api/matches/{match_id}/audio")
def statement_audio(match_id: str, turn: int):
    state = current_state(match_id, turn)
    path = call_voice(match_id, voice.speak, state["statements"][state["index"]]["text"])
    return FileResponse(path, media_type="audio/mpeg")


def count_listen(match_id):
    """Refuse a match that sends far more recordings than anyone playing would."""
    if listens[match_id] >= config.LISTENS_PER_MATCH:
        raise HTTPException(429, "That is a lot of talking! Please use the buttons.")
    listens[match_id] += 1


@app.post("/api/matches/{match_id}/transcript")
async def objection_transcript(match_id: str, turn: int, request: Request,
                               interrupted: bool = False):
    """Turn a recording into text, and say whether it is an objection or agreement.

    Pressing the button always means an objection. Talking over the AI has to be checked.
    """
    state = current_state(match_id, turn)
    audio = await request.body()
    if not audio:
        raise HTTPException(400, "The recording is empty.")
    if len(audio) > MAX_RECORDING_BYTES:
        raise HTTPException(413, "The recording is too long.")
    count_listen(match_id)
    content_type = request.headers.get("content-type", "audio/webm")
    text = await run_in_threadpool(
        call_voice, match_id, voice.transcribe, audio, content_type)
    return await understood(match_id, state, text, interrupted)


@app.websocket("/api/matches/{match_id}/listen")
async def listen_live(socket: WebSocket, match_id: str, turn: int, interrupted: bool = False):
    """The same as the transcript, but it sends the words back while the player talks.

    The page sends raw audio, "pause" at each short silence, then "end". A pause after a clear
    "yes, that's true" is answered at once, as waiting for more feels slow. If this fails, it
    closes without an answer, and the page sends the whole recording to the transcript instead.
    """
    await socket.accept()
    try:
        state = current_state(match_id, turn)
        count_listen(match_id)
    except HTTPException:
        await socket.close(1008)
        return

    heard, asked, answered = "", "", False

    async def chunks():
        nonlocal asked, answered
        size = 0
        while size < MAX_LIVE_BYTES:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect
            if message.get("text") == "end":
                return
            if message.get("text") == "pause" and interrupted and heard:
                # After a bare "yes", wait one more pause in case it is "yes, but...".
                first, asked = heard != asked, heard
                if first and judge.is_plain_yes(heard):
                    continue
                answer = await understood(match_id, state, heard, interrupted)
                if answer["agreed"]:
                    answered = True
                    await socket.send_json(answer)
                    return
            if message.get("bytes"):
                size += len(message["bytes"])
                yield message["bytes"]

    async def on_partial(text):
        nonlocal heard
        heard = text
        if not answered:
            await socket.send_json({"partial": text})

    try:
        with usage.for_match(match_id):
            text = await voice.transcribe_live(chunks(), on_partial)
        if not answered:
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
    kind = "objection" if text else "echo"
    if text and interrupted:
        statement = state["statements"][state["index"]]["text"]
        kind = await run_in_threadpool(kind_of_interruption, match_id, statement, text)
    return {"text": text, "objection": kind == "objection", "agreed": kind == "agreement",
            # Not meant for the AI, so the page listens less eagerly from now on.
            "noise": kind in ("echo", "chatter")}


def kind_of_interruption(match_id, statement, text):
    try:
        with usage.for_match(match_id):
            return judge.interruption(statement, text)
    except Exception:
        # Carry on with the lesson. The player can still use the buttons.
        log.exception("Could not check the interruption")
        return "reaction"


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0" if config.ONLINE else "127.0.0.1",
                port=int(os.environ.get("PORT", 8000)))
