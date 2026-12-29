import pytest
from fastapi.testclient import TestClient

import config
import game
import graph
import rounds
from server import app

client = TestClient(app)


@pytest.fixture
def long_match(monkeypatch):
    """Use every handwritten round in full, whatever config.py says."""
    monkeypatch.setattr(config, "MAX_ROUNDS", 8)
    monkeypatch.setattr(config, "STATEMENTS_PER_ROUND", 5)
    monkeypatch.setattr(game, "win_score", lambda: 50)


@pytest.mark.parametrize("is_lie, objected, explained, expected", [
    (True, True, False, ("caught", 10, 0)),
    (True, True, True, ("caught", 15, 0)),
    (True, False, False, ("missed", 0, 10)),
    (False, True, False, ("wrong_objection", 0, 10)),
    (False, True, True, ("wrong_objection", 0, 10)),
    (False, False, False, ("continue", 0, 0)),
])
def test_score_turn(is_lie, objected, explained, expected):
    assert game.score_turn(is_lie, objected, explained) == expected


def test_agreeing_with_a_true_statement_earns_points():
    assert game.score_turn(False, False, agreed=True) == ("continue", game.AGREE_POINTS, 0)
    assert game.score_turn(True, False, agreed=True) == ("missed", 0, game.MISSED_LIE_POINTS)


def test_agreeing_with_everything_never_wins():
    for lies in range(2, 5):  # in a match of 6 statements
        assert (6 - lies) * game.AGREE_POINTS <= lies * game.MISSED_LIE_POINTS


def test_objecting_to_everything_does_not_pay():
    """Without listening, a player should lose far more matches than they win."""
    wins = losses = 0
    for _ in range(2000):
        lies = game.count_lies(3) + game.count_lies(3)
        player = lies * game.CATCH_POINTS
        ai = (6 - lies) * game.WRONG_OBJECTION_POINTS
        wins, losses = wins + (player > ai), losses + (player < ai)
    assert losses > 5 * wins


def test_most_rounds_have_one_lie():
    counts = [game.count_lies(3) for _ in range(2000)]
    assert set(counts) == {1, 2} and 0.65 < counts.count(1) / len(counts) < 0.85
    assert {game.count_lies(1) for _ in range(50)} == {1}


def test_winner_and_win_score(long_match):
    assert game.winner(50, 20) == "player"
    assert game.winner(20, 25) == "ai"
    assert game.winner(20, 20) == "draw"
    assert not game.reached_win_score(45, 45)
    assert game.reached_win_score(50, 0)
    assert game.reached_win_score(0, 50)


@pytest.mark.parametrize("max_rounds, statements, expected", [
    (2, 3, 55), (1, 3, 30), (4, 3, 110), (2, 5, 70), (2, 2, 30), (4, 1, 50), (1, 1, 10)])
def test_win_score_follows_the_match_length(monkeypatch, max_rounds, statements, expected):
    monkeypatch.setattr(config, "MAX_ROUNDS", max_rounds)
    monkeypatch.setattr(config, "STATEMENTS_PER_ROUND", statements)
    assert game.win_score() == expected
    assert client.get("/api/setup").json()["win_score"] == expected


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


def start(topic):
    view = client.post("/api/matches", json={"topic": topic}).json()
    return client.post(f"/api/matches/{view['match_id']}/rounds").json()


def play_match(topic, choose):
    """Play a full match over the API. choose(is_lie) says whether to object."""
    view = start(topic)
    while not view["over"]:
        if view.get("needs_round"):
            view = client.post(f"/api/matches/{view['match_id']}/rounds").json()
            continue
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
def test_perfect_player_wins(topic, long_match):
    view = play_match(topic, lambda is_lie: is_lie)
    assert (view["result"], view["player_score"], view["ai_score"]) == ("player", 50, 0)
    assert all(lie["caught"] for lie in view["lies"])


@pytest.mark.parametrize("topic", rounds.topics())
def test_silent_player_loses(topic, long_match):
    view = play_match(topic, lambda is_lie: False)
    assert (view["result"], view["player_score"], view["ai_score"]) == ("ai", 0, 50)


@pytest.mark.parametrize("max_rounds, count", [(2, 3), (1, 1), (3, 5)])
def test_match_length_follows_config(monkeypatch, max_rounds, count):
    monkeypatch.setattr(config, "MAX_ROUNDS", max_rounds)
    monkeypatch.setattr(config, "STATEMENTS_PER_ROUND", count)
    monkeypatch.setattr(game, "win_score", lambda: 1000)
    view = play_match("Everyday Science", lambda is_lie: is_lie)
    assert (view["round"], view["turn"]) == (max_rounds, max_rounds * count)
    assert view["result"] == "player"


def test_shortened_rounds_keep_order_and_a_lie():
    for r in rounds.ROUNDS:
        for _ in range(30):
            short = rounds.shorten(r["statements"], 3)
            places = [r["statements"].index(s) for s in short]
            assert len(set(places)) == 3 and places == sorted(places)
            assert any(s["is_lie"] for s in short)


def test_double_click_does_not_score_twice():
    view = start("AI and Tech")
    url = f"/api/matches/{view['match_id']}/turns"
    body = {"turn": view["turn"], "objected": True}
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409


def test_browser_is_not_told_the_answer():
    view = start("AI and Tech")
    assert "is_lie" not in str(view)
    assert "statements" not in view and "lies" not in view


@pytest.mark.parametrize("agreed", [True, False])
def test_only_a_spoken_yes_is_answered(agreed):
    view = start("AI and Tech")
    url = f"/api/matches/{view['match_id']}/turns"
    truths = 0
    for turn in range(view["statement_count"]):
        state = graph.get_state(view["match_id"])
        is_lie = state["statements"][state["index"]]["is_lie"]
        last = client.post(url, json={"turn": turn, "objected": False, "agreed": agreed}).json()["last"]
        assert bool(last["speech"]) == (is_lie or agreed)
        # Only saying it earns points. Silence does not.
        assert (last["player_points"], last["ai_points"]) == (
            5 if agreed and not is_lie else 0, 10 if is_lie else 0)
        truths += not is_lie
    assert truths


def test_instructions_use_the_real_points(monkeypatch):
    monkeypatch.setattr(game, "WRONG_OBJECTION_POINTS", 7)
    setup = client.get("/api/setup").json()
    assert setup["points"] == {"catch": 10, "explain": 5, "agree": 5, "missed": 10, "wrong": 7}
    assert setup["statements"] == config.STATEMENTS_PER_ROUND


def test_bad_requests():
    assert client.post("/api/matches", json={"topic": "Nope"}).status_code == 400
    response = client.post("/api/matches/nope/turns", json={"turn": 0, "objected": False})
    assert response.status_code == 404


@pytest.mark.parametrize("shown", [True, False])
def test_usage_can_be_hidden(monkeypatch, shown):
    monkeypatch.setattr(config, "SHOW_USAGE", shown)
    view = play_match("Everyday Science", lambda is_lie: False)
    final = client.get(f"/api/matches/{view['match_id']}").json()
    assert ("usage" in final) == shown


def test_shared_link_has_a_preview():
    page = client.get("/").text
    assert 'property="og:title"' in page and "/share.png" in page
    picture = client.get("/share.png")
    assert picture.headers["content-type"] == "image/png" and picture.content.startswith(b"\x89PNG")
