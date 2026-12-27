"""The game flow as a LangGraph graph.

wait_for_round -> teacher -> liar -> checker -> play -> judge -> score -> play, adapt or finish

The checker sends a wrong fact back to the teacher, and a bad lie back to the liar.

The graph pauses at wait_for_round and at play until the browser responds.
If a step fails, or two versions are rejected, saved_round supplies a saved round instead.

Run `python graph.py` to print the diagram as Mermaid text.
"""

import logging
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import config
import checker as fact_checker
import game
import judge as prism
import reactions
import rounds
import usage
import writer

log = logging.getLogger("fibcatcher")

MAX_CHECKS = 2  # versions of a round to try before using a saved one


class MatchState(TypedDict, total=False):
    topic: str
    difficulty: int
    round_number: int
    used_ids: list
    seen: list          # facts already used in this match
    statements: list
    checks: int         # versions of this round the checker has seen
    source: str         # who wrote the round: "ai" or "saved"
    index: int          # position of the current statement in the round
    turn: int           # counts every statement, so repeated clicks can be rejected
    objected: bool
    explanation: str
    verdict: str        # what the judge said about the explanation, or ""
    player_score: int
    ai_score: int
    last: dict          # result of the previous statement
    lies: list          # every lie so far, for the final screen
    result: str         # "player", "ai" or "draw" once the match is over


def wait_for_round(state):
    # Pausing here lets the player see the last verdict while a round is written.
    interrupt({"waiting_for": "round"})
    return {"statements": [], "checks": 0}


def teacher(state):
    try:
        facts = writer.write_facts(
            state["topic"], state["difficulty"], config.STATEMENTS_PER_ROUND,
            state["seen"], rounds.recent_facts(state["topic"]),
        )
    except Exception:
        log.exception("Teacher failed, using a saved round")
        return {"statements": []}
    return {"statements": facts}


def liar(state):
    try:
        statements = writer.add_lies(state["topic"], state["difficulty"], state["statements"])
    except Exception:
        log.exception("Liar failed, using a saved round")
        return {"statements": []}
    return {"statements": statements}


def checker(state):
    statements = state["statements"]
    try:
        verdicts = fact_checker.check([s["text"] for s in statements])
    except Exception:
        log.exception("Checker failed, using a saved round")
        return {"statements": [], "checks": MAX_CHECKS}
    rounds.log_check(state["topic"], state["difficulty"], statements, verdicts)
    rejected = [s for s, verdict in zip(statements, verdicts)
                if verdict != ("false" if s["is_lie"] else "true")]
    if rejected:
        log.info("  checker rejected: %s", " | ".join(s["text"] for s in rejected))
        if any(not s["is_lie"] for s in rejected):
            return {"statements": [], "checks": state["checks"] + 1}  # a wrong fact
        # Only the lies are bad, so give the liar the original facts again.
        facts = [{**s, "text": s["truth"], "is_lie": False} for s in statements]
        return {"statements": facts, "checks": state["checks"] + 1}

    round_id = rounds.save_ai_round(state["topic"], state["difficulty"], statements)
    return {
        "checks": 0,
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
    return {"objected": answer["objected"], "explanation": answer["explanation"]}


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
        statement["is_lie"], state["objected"], state["verdict"] == "correct"
    )
    last = {"outcome": outcome, "player_points": player_points, "ai_points": ai_points,
            "verdict": state["verdict"],
            "speech": reactions.speech(outcome, state["verdict"], statement)}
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
    return {
        "player_score": state["player_score"] + player_points,
        "ai_score": state["ai_score"] + ai_points,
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
    return {"result": game.winner(state["player_score"], state["ai_score"])}


def after_wait(state):
    return "teacher" if config.ROUND_SOURCE == "ai" else "saved_round"


def after_teacher(state):
    return "liar" if state["statements"] else "saved_round"


def after_liar(state):
    return "checker" if state["statements"] else "saved_round"


def after_checker(state):
    if state["checks"] == 0:
        return "play"
    if state["checks"] >= MAX_CHECKS:
        return "saved_round"
    return "liar" if state["statements"] else "teacher"


def after_saved_round(state):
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
    if state["round_number"] >= config.MAX_ROUNDS:
        return "finish"
    return "adapt"


def build_graph():
    g = StateGraph(MatchState)
    for node in (wait_for_round, teacher, liar, checker, saved_round, play, judge, score, adapt, finish):
        g.add_node(node.__name__, node)
    g.add_edge(START, "wait_for_round")
    g.add_conditional_edges("wait_for_round", after_wait, ["teacher", "saved_round"])
    g.add_conditional_edges("teacher", after_teacher, ["liar", "saved_round"])
    g.add_conditional_edges("liar", after_liar, ["checker", "saved_round"])
    g.add_conditional_edges("checker", after_checker,
                            ["play", "teacher", "liar", "saved_round"])
    g.add_conditional_edges("saved_round", after_saved_round, ["play", "finish"])
    g.add_conditional_edges("play", after_play, ["judge", "score"])
    g.add_edge("judge", "score")
    g.add_conditional_edges("score", after_score, ["play", "adapt", "finish"])
    g.add_edge("adapt", "wait_for_round")
    g.add_edge("finish", END)
    # Matches are kept in memory, so restarting the server clears them.
    return g.compile(checkpointer=InMemorySaver())


GRAPH = build_graph()


def _run(match_id, graph_input):
    config = {"configurable": {"thread_id": match_id}}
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


def start_match(match_id, topic):
    return _run(match_id, {
        "topic": topic, "difficulty": 1, "round_number": 0, "used_ids": [], "seen": [],
        "turn": 0, "player_score": 0, "ai_score": 0, "last": {}, "lies": [], "verdict": "",
    })


def next_round(match_id):
    return _run(match_id, Command(resume=True))


def take_turn(match_id, objected, explanation=""):
    return _run(match_id, Command(resume={"objected": objected, "explanation": explanation}))


if __name__ == "__main__":
    print(GRAPH.get_graph().draw_mermaid())
