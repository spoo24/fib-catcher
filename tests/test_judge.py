from types import SimpleNamespace

import pytest

import judge
import sarvam
from tests.test_game import client, start


@pytest.fixture
def prism(monkeypatch):
    """A fake Prism. Set `choice` and `probability` to control its answer."""
    fake = SimpleNamespace(choice="correct", probability=0.95, calls=[], error=None)

    def create(**kwargs):
        fake.calls.append(kwargs)
        if fake.error:
            raise fake.error
        answer = SimpleNamespace(choice=fake.choice, probabilities={fake.choice: fake.probability})
        return SimpleNamespace(answers={"verdict": answer},
                               usage=SimpleNamespace(input_tokens=500, output_tokens=0))

    monkeypatch.setattr(sarvam, "get_client",
                        lambda: SimpleNamespace(decisions=SimpleNamespace(create=create)))
    return fake


def object_to(is_lie, explanation):
    """Play until a statement of the wanted kind, object to it, and return the result."""
    import graph
    view = start("Everyday Science")
    while True:
        state = graph.get_state(view["match_id"])
        objected = state["statements"][state["index"]]["is_lie"] == is_lie
        url = f"/api/matches/{view['match_id']}/turns"
        view = client.post(url, json={"turn": view["turn"], "objected": objected,
                                      "explanation": explanation if objected else ""}).json()
        if objected:
            return view["last"]


@pytest.mark.parametrize("choice, points", [
    ("correct", 15), ("vague", 10), ("wrong_reason", 10), ("off_topic", 10)])
def test_bonus_only_for_a_correct_explanation(prism, choice, points):
    prism.choice = choice
    last = object_to(True, "my reason")
    assert (last["verdict"], last["player_points"]) == (choice, points)
    assert prism.calls[0]["state"]["player_said"] == "my reason"


def test_unsure_judge_gives_no_bonus(prism):
    prism.probability = judge.MIN_PROBABILITY - 0.01
    last = object_to(True, "my reason")
    assert (last["verdict"], last["player_points"]) == ("unsure", 10)
    assert "didn't say why" not in last["speech"][0]  # they did


@pytest.mark.parametrize("heard, plain", [
    ("Yes.", True), ("Yeah, true!", True), ("haan sahi", True), ("हाँ।", True), ("ಹೌದು, ಸರಿ", True),
    ("Right?", False), ("yes but no", False), ("no", False), ("", False)])
def test_plain_yes_needs_no_model(prism, heard, plain):
    prism.choice = "reaction"
    assert (judge.interruption("A statement.", heard) == "agreement") == plain
    assert len(prism.calls) == (0 if plain else 1)


def test_player_keeps_catch_points_if_the_judge_fails(prism):
    prism.error = RuntimeError("down")
    last = object_to(True, "my reason")
    assert (last["verdict"], last["player_points"]) == ("unavailable", 10)


def test_judge_is_not_paid_when_there_is_nothing_to_judge(prism):
    assert object_to(True, "  ")["player_points"] == 10
    assert object_to(False, "my reason")["outcome"] == "wrong_objection"
    assert prism.calls == []
