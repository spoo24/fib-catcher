"""The game flow as a LangGraph graph.

wait_for_round -> teacher -> liar -> play -> judge -> score -> play, adapt or finish

The teacher takes checked questions that questions.py writes in the background. Each one is a
truth and a matching myth. The liar picks which myths to tell.

The graph pauses at wait_for_round and at play until the browser responds.
If there are not enough good questions, saved_round supplies a saved round on the same topic.

Run `python graph.py` to print the diagram as Mermaid text.
"""

import logging
import random
import time
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import config
import game
import judge as prism
import questions
import reactions
import rounds
import usage

log = logging.getLogger("fibcatcher")

MAX_SECONDS = 12     # longest wait for questions before trying a saved round
LEAST_STATEMENTS = 2  # a short round on the right topic beats a full one on another

FORGET_AFTER = 60 * 60  # seconds without a move before a match is cleared from memory

_stocks = {}     # match id -> its questions. Like the matches, they are lost on a restart.
_last_move = {}  # match id -> when it was last played


class MatchState(TypedDict, total=False):
    match_id: str
    topic: str
    difficulty: int
    round_number: int
    used_ids: list
    seen: list          # facts already used in this match
    statements: list
    source: str         # "ai" or "saved"
    index: int          # position of the current statement in the round
    turn: int           # counts every statement, so repeated clicks can be rejected
    objected: bool
    agreed: bool        # the player said it is true, rather than staying silent
    explanation: str
    verdict: str        # what the judge said about the explanation, or ""
    player_score: int
    ai_score: int
    last: dict          # result of the previous statement
    lies: list          # every lie so far, for the final screen
    result: str         # "player", "ai" or "draw" once the match is over
    closing: str        # how the AI sums up the match


def wait_for_round(state):
    # Pausing here lets the player see the last verdict while a round is written.
    interrupt({"waiting_for": "round"})
    return {"statements": []}


def teacher(state):
    count = config.STATEMENTS_PER_ROUND
    taken = _stocks[state["match_id"]].take(
        count, min(count, LEAST_STATEMENTS), state["difficulty"], MAX_SECONDS)
    return {"statements": [{"text": q["truth"], "is_lie": False, **q} for q in taken]}


def liar(state):
    """Tell the myth instead of the truth for some statements. Code picks, so labels are right."""
    statements = state["statements"]
    lies = game.count_lies(len(statements))
    chosen = random.sample(range(len(statements)), lies)
    statements = [{**s, "text": s["myth"], "is_lie": True} if i in chosen else s
                  for i, s in enumerate(statements)]
    round_id = rounds.save_ai_round(state["topic"], state["difficulty"], statements)
    return {
        "statements": statements,
        "source": "ai",
        "index": 0,
        "round_number": state["round_number"] + 1,
        "used_ids": state["used_ids"] + [round_id],
        "seen": state["seen"] + [s["truth"] for s in statements],
    }


def saved_round(state):
    chosen = rounds.pick_round(state["topic"], state["difficulty"], state["used_ids"], state["seen"])
    if chosen is None:
        return {"statements": []}
    statements = rounds.shorten(chosen["statements"], config.STATEMENTS_PER_ROUND)
    return {
        "statements": statements,
        "source": "saved",
        "index": 0,
        "round_number": state["round_number"] + 1,
        "used_ids": state["used_ids"] + [chosen["id"]],
        "seen": state["seen"] + [s["truth"] for s in statements],
    }


def play(state):
    # The graph stops here until the player's answer arrives.
    answer = interrupt({"turn": state["turn"]})
    return {key: answer[key] for key in ("objected", "agreed", "explanation")}


def judge(state):
    statement = state["statements"][state["index"]]
    if not state["explanation"].strip():
        return {"verdict": "vague"}
    try:
        verdict = prism.judge_explanation(
            statement["text"], statement["truth"], state["explanation"])
    except Exception:
        # The player keeps the points for catching the lie.
        log.exception("Judge failed, no bonus given")
        verdict = "unavailable"
    return {"verdict": verdict}


def score(state):
    statement = state["statements"][state["index"]]
    outcome, player_points, ai_points = game.score_turn(
        statement["is_lie"], state["objected"], state["verdict"] == "correct", state["agreed"]
    )
    last = {"outcome": outcome, "player_points": player_points, "ai_points": ai_points,
            "verdict": state["verdict"],
            "speech": reactions.speech(outcome, state["verdict"], statement, state["agreed"])}
    if state["objected"]:
        last["statement"] = statement["text"]
        last["truth"] = statement["truth"]
        last["explanation"] = statement.get("explanation", "")

    lies = state["lies"]
    if statement["is_lie"]:
        lies = lies + [{
            "text": statement["text"],
            "truth": statement["truth"],
            "caught": outcome == "caught",
        }]
    player_score = state["player_score"] + player_points
    ai_score = state["ai_score"] + ai_points
    left = len(state["statements"]) - state["index"] - 1
    stock = _stocks.get(state["match_id"])
    if stock and left == 1 and state["round_number"] < config.MAX_ROUNDS:
        # Write the next round while the last statement plays, at the level it is likely to have.
        stock.start(questions.NEXT_BATCH,
                    game.next_difficulty(state["difficulty"], player_score, ai_score))
    return {
        "player_score": player_score,
        "ai_score": ai_score,
        "last": last,
        "lies": lies,
        "index": state["index"] + 1,
        "turn": state["turn"] + 1,
        "verdict": "",
    }


def adapt(state):
    return {"difficulty": game.next_difficulty(
        state["difficulty"], state["player_score"], state["ai_score"]
    )}


def finish(state):
    _stocks.pop(state["match_id"], None)
    result = game.winner(state["player_score"], state["ai_score"])
    return {"result": result, "closing": reactions.closing(result, state["lies"])}


def after_wait(state):
    return "teacher" if config.ROUND_SOURCE == "ai" else "saved_round"


def after_teacher(state):
    return "liar" if state["statements"] else "saved_round"


def after_saved_round(state):
    if state["statements"]:
        return "play"
    # With nothing to play yet, wait so the player can try again.
    return "finish" if state["round_number"] else "wait_for_round"


def after_play(state):
    # Only an objection to a real lie has an explanation worth judging.
    is_lie = state["statements"][state["index"]]["is_lie"]
    return "judge" if state["objected"] and is_lie else "score"


def after_score(state):
    if game.reached_win_score(state["player_score"], state["ai_score"]):
        return "finish"
    if state["index"] < len(state["statements"]):
        return "play"
    if state["round_number"] >= config.MAX_ROUNDS:
        return "finish"
    return "adapt"


def build_graph():
    g = StateGraph(MatchState)
    for node in (wait_for_round, teacher, liar, saved_round, play,
                 judge, score, adapt, finish):
        g.add_node(node.__name__, node)
    g.add_edge(START, "wait_for_round")
    g.add_conditional_edges("wait_for_round", after_wait, ["teacher", "saved_round"])
    g.add_conditional_edges("teacher", after_teacher, ["liar", "saved_round"])
    g.add_edge("liar", "play")
    g.add_conditional_edges("saved_round", after_saved_round,
                            ["play", "wait_for_round", "finish"])
    g.add_conditional_edges("play", after_play, ["judge", "score"])
    g.add_edge("judge", "score")
    g.add_conditional_edges("score", after_score, ["play", "adapt", "finish"])
    g.add_edge("adapt", "wait_for_round")
    g.add_edge("finish", END)
    # Matches are kept in memory, so restarting the server clears them.
    return g.compile(checkpointer=InMemorySaver())


GRAPH = build_graph()


def _run(match_id, graph_input):
    _last_move[match_id] = time.monotonic()
    config = {"configurable": {"thread_id": match_id}, "run_name": "match"}
    with usage.for_match(match_id):
        for update in GRAPH.stream(graph_input, config, stream_mode="updates"):
            for node in update:
                log.info("match %s: %s", match_id[:8],
                         "paused" if node == "__interrupt__" else node)
    return get_state(match_id)


def get_state(match_id):
    """Return the match state, or an empty dict if the match does not exist."""
    return GRAPH.get_state({"configurable": {"thread_id": match_id}}).values


def waiting_at(match_id):
    """Return the step the match is paused at: "wait_for_round", "play" or None."""
    following = GRAPH.get_state({"configurable": {"thread_id": match_id}}).next
    return following[0] if following else None


def forget_old_matches():
    """Clear matches nobody is playing, such as when the tab was closed. Return their ids."""
    oldest = time.monotonic() - FORGET_AFTER
    old = [match_id for match_id, moved in list(_last_move.items()) if moved < oldest]
    for match_id in old:
        _last_move.pop(match_id, None)
        _stocks.pop(match_id, None)
        GRAPH.checkpointer.delete_thread(match_id)
        usage.forget(match_id)
    return old


def start_match(match_id, topic, subjects=()):
    if config.ROUND_SOURCE == "ai":
        # Start writing at once, before the browser even asks for the round.
        _stocks[match_id] = questions.Stock(match_id, topic, list(subjects))
        _stocks[match_id].begin(config.STATEMENTS_PER_ROUND, 1)
    return _run(match_id, {
        "match_id": match_id, "topic": topic, "difficulty": 1, "round_number": 0, "used_ids": [],
        "seen": [], "turn": 0, "player_score": 0, "ai_score": 0, "last": {}, "lies": [],
        "verdict": "",
    })


def next_round(match_id):
    return _run(match_id, Command(resume=True))


def take_turn(match_id, objected, explanation="", agreed=False):
    return _run(match_id, Command(resume={
        "objected": objected, "agreed": agreed and not objected, "explanation": explanation}))


if __name__ == "__main__":
    print(GRAPH.get_graph().draw_mermaid())
