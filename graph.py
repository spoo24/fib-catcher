"""The game flow as a LangGraph graph.

get_round -> play (waits for the player) -> judge -> score -> play, adapt or finish

Run `python graph.py` to print the diagram as Mermaid text.
"""

import logging
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import game
import rounds

log = logging.getLogger("fibcatcher")


class MatchState(TypedDict, total=False):
    topic: str
    difficulty: int
    round_number: int
    used_ids: list
    statements: list
    index: int          # position of the current statement in the round
    turn: int           # counts every statement, so repeated clicks can be rejected
    objected: bool
    explanation: str
    explained: bool
    player_score: int
    ai_score: int
    last: dict          # result of the previous statement
    lies: list          # every lie so far, for the final screen
    result: str         # "player", "ai" or "draw" once the match is over


def get_round(state):
    if state["round_number"] >= game.MAX_ROUNDS:
        return {"statements": []}
    chosen = rounds.pick_round(state["topic"], state["difficulty"], state["used_ids"])
    if chosen is None:
        return {"statements": []}
    return {
        "statements": chosen["statements"],
        "index": 0,
        "round_number": state["round_number"] + 1,
        "used_ids": state["used_ids"] + [chosen["id"]],
    }


def play(state):
    # The graph stops here until the player's answer arrives.
    answer = interrupt({"turn": state["turn"]})
    return {"objected": answer["objected"], "explanation": answer["explanation"]}


def judge(state):
    # Placeholder: Sarvam Prism will score the explanation here.
    return {"explained": False}


def score(state):
    statement = state["statements"][state["index"]]
    outcome, player_points, ai_points = game.score_turn(
        statement["is_lie"], state["objected"], state.get("explained", False)
    )
    last = {"outcome": outcome, "player_points": player_points, "ai_points": ai_points}
    if state["objected"]:
        last["statement"] = statement["text"]
        last["truth"] = statement["truth"]

    lies = state["lies"]
    if statement["is_lie"]:
        lies = lies + [{
            "text": statement["text"],
            "truth": statement["truth"],
            "caught": outcome == "caught",
        }]
    return {
        "player_score": state["player_score"] + player_points,
        "ai_score": state["ai_score"] + ai_points,
        "last": last,
        "lies": lies,
        "index": state["index"] + 1,
        "turn": state["turn"] + 1,
        "explained": False,
    }


def adapt(state):
    return {"difficulty": game.next_difficulty(
        state["difficulty"], state["player_score"], state["ai_score"]
    )}


def finish(state):
    return {"result": game.winner(state["player_score"], state["ai_score"])}


def after_get_round(state):
    return "play" if state["statements"] else "finish"


def after_play(state):
    # Only an objection to a real lie has an explanation worth judging.
    is_lie = state["statements"][state["index"]]["is_lie"]
    return "judge" if state["objected"] and is_lie else "score"


def after_score(state):
    if game.reached_win_score(state["player_score"], state["ai_score"]):
        return "finish"
    if state["index"] < len(state["statements"]):
        return "play"
    return "adapt"


def build_graph():
    g = StateGraph(MatchState)
    for node in (get_round, play, judge, score, adapt, finish):
        g.add_node(node.__name__, node)
    g.add_edge(START, "get_round")
    g.add_conditional_edges("get_round", after_get_round, ["play", "finish"])
    g.add_conditional_edges("play", after_play, ["judge", "score"])
    g.add_edge("judge", "score")
    g.add_conditional_edges("score", after_score, ["play", "adapt", "finish"])
    g.add_edge("adapt", "get_round")
    g.add_edge("finish", END)
    # Matches are kept in memory, so restarting the server clears them.
    return g.compile(checkpointer=InMemorySaver())


GRAPH = build_graph()


def _run(match_id, graph_input):
    config = {"configurable": {"thread_id": match_id}}
    for update in GRAPH.stream(graph_input, config, stream_mode="updates"):
        for node in update:
            log.info("match %s: %s", match_id[:8],
                     "waiting for player" if node == "__interrupt__" else node)
    return get_state(match_id)


def get_state(match_id):
    """Return the match state, or an empty dict if the match does not exist."""
    return GRAPH.get_state({"configurable": {"thread_id": match_id}}).values


def start_match(match_id, topic):
    return _run(match_id, {
        "topic": topic, "difficulty": 1, "round_number": 0, "used_ids": [],
        "turn": 0, "player_score": 0, "ai_score": 0, "last": {}, "lies": [],
    })


def take_turn(match_id, objected, explanation=""):
    return _run(match_id, Command(resume={"objected": objected, "explanation": explanation}))


if __name__ == "__main__":
    print(GRAPH.get_graph().draw_mermaid())
