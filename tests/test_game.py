import pytest
from fastapi.testclient import TestClient

import game
import graph
import rounds
from server import app

client = TestClient(app)


@pytest.mark.parametrize("is_lie, objected, explained, expected", [
    (True, True, False, ("caught", 10, 0)),
    (True, True, True, ("caught", 15, 0)),
    (True, False, False, ("missed", 0, 10)),
    (False, True, False, ("wrong_objection", 0, 5)),
    (False, True, True, ("wrong_objection", 0, 5)),
    (False, False, False, ("continue", 0, 0)),
])
def test_score_turn(is_lie, objected, explained, expected):
    assert game.score_turn(is_lie, objected, explained) == expected


def test_winner_and_win_score():
    assert game.winner(50, 20) == "player"
    assert game.winner(20, 25) == "ai"
    assert game.winner(20, 20) == "draw"
    assert not game.reached_win_score(45, 45)
    assert game.reached_win_score(50, 0)
    assert game.reached_win_score(0, 50)


def test_difficulty_follows_the_score():
    assert game.next_difficulty(1, 10, 0) == 2
    assert game.next_difficulty(3, 10, 0) == 3
    assert game.next_difficulty(2, 0, 10) == 1
    assert game.next_difficulty(1, 0, 10) == 1
    assert game.next_difficulty(2, 5, 5) == 2


def test_handwritten_rounds_are_valid():
    for r in rounds.ROUNDS:
        assert len(r["statements"]) == 5
        assert sum(s["is_lie"] for s in r["statements"]) in (1, 2)
        for s in r["statements"]:
            assert s["is_lie"] == (s["text"] != s["truth"])


def play_match(topic, choose):
    """Play a full match over the API. choose(is_lie) says whether to object."""
    view = client.post("/api/matches", json={"topic": topic}).json()
    while not view["over"]:
        state = graph.get_state(view["match_id"])
        is_lie = state["statements"][state["index"]]["is_lie"]
        response = client.post(
            f"/api/matches/{view['match_id']}/turns",
            json={"turn": view["turn"], "objected": choose(is_lie)},
        )
        assert response.status_code == 200
        view = response.json()
    return view


@pytest.mark.parametrize("topic", rounds.topics())
def test_perfect_player_wins(topic):
    view = play_match(topic, lambda is_lie: is_lie)
    assert (view["result"], view["player_score"], view["ai_score"]) == ("player", 50, 0)
    assert all(lie["caught"] for lie in view["lies"])


@pytest.mark.parametrize("topic", rounds.topics())
def test_silent_player_loses(topic):
    view = play_match(topic, lambda is_lie: False)
    assert (view["result"], view["player_score"], view["ai_score"]) == ("ai", 0, 50)


def test_match_ends_when_rounds_run_out(monkeypatch):
    monkeypatch.setattr(game, "MAX_ROUNDS", 1)
    view = play_match("Everyday Science", lambda is_lie: is_lie)
    assert (view["round"], view["result"], view["player_score"]) == (1, "player", 10)


def test_double_click_does_not_score_twice():
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    url = f"/api/matches/{view['match_id']}/turns"
    body = {"turn": view["turn"], "objected": True}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409


def test_browser_is_not_told_the_answer():
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    assert "is_lie" not in str(view)
    assert "statements" not in view and "lies" not in view


def test_bad_requests():
    assert client.post("/api/matches", json={"topic": "Nope"}).status_code == 400
    response = client.post("/api/matches/nope/turns", json={"turn": 0, "objected": False})
    assert response.status_code == 404
