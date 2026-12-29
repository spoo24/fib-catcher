import importlib
import json
from types import SimpleNamespace

import langsmith
import pytest

import config
import reviewer
import rounds
import tracing
import usage
from evals import unfair
from tests.test_game import client
from tests.test_writer import llm, play_match  # noqa: F401 (llm is a fixture)


@pytest.fixture
def runs(monkeypatch):
    """Turn tracing on, with a LangSmith client that keeps the runs here instead of sending them."""
    kept = {}

    class Client(langsmith.Client):
        def create_run(self, name, inputs, run_type, **rest):
            kept[str(rest["id"])] = {"name": name, "inputs": inputs, "run_type": run_type, **rest}

        def update_run(self, run_id, **rest):
            kept[str(run_id)].update({k: v for k, v in rest.items() if v is not None})

    monkeypatch.setattr(tracing, "ON", True)
    langsmith.configure(enabled=True, client=Client(api_key="test", api_url="http://127.0.0.1:9",
                                                    auto_batch_tracing=False))
    yield kept
    langsmith.configure(enabled=False, client=None)


def test_match_is_traced_with_prompts_and_replies(llm, runs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    match_id = play_match("AI and Tech", lambda is_lie: False)["match_id"]
    names = {run["name"] for run in runs.values()}
    assert {"match", "write a question", "question", "checker", "reviewer", "subjects"} <= names
    assert {run["extra"]["metadata"].get("thread_id") for run in runs.values()} == {match_id}
    assert {run["session_name"] for run in runs.values()} == {"fib-catcher"}

    call = next(run for run in runs.values() if run["name"] == "question")
    assert call["run_type"] == "llm"
    assert call["inputs"]["messages"][0]["content"] and call["outputs"]["reply"]
    assert call["extra"]["metadata"]["usage_metadata"]["total_tokens"] > 0
    assert call["extra"]["metadata"]["cost_rupees"] > 0
    assert runs[str(call["parent_run_id"])]["name"] == "write"  # inside its graph step


@pytest.mark.parametrize("on", [True, False])
def test_players_are_told_when_a_record_is_kept(monkeypatch, on):
    monkeypatch.setattr(tracing, "ON", on)
    assert client.get("/api/setup").json()["recorded"] is on


def test_player_can_call_a_lie_unfair_once(llm, runs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    view = play_match("AI and Tech", lambda is_lie: False)
    url = f"/api/matches/{view['match_id']}/unfair"
    said = {"lie": 0, "reason": "other", "note": "Both are right"}
    for _ in range(2):  # a second click changes nothing
        assert client.post(url, json=said).status_code == 200
    sent, = [run for run in runs.values() if run["name"] == "unfair"]
    assert sent["inputs"] == {"topic": "AI and Tech", "truth": view["lies"][0]["truth"],
                              "myth": view["lies"][0]["text"],
                              "reason": "other", "note": "Both are right"}
    assert sent["extra"]["metadata"]["thread_id"] == view["match_id"]
    assert client.post(url, json={"lie": 9, "reason": "silly"}).status_code == 404
    assert client.post(url, json={"lie": 0, "reason": "made up"}).status_code == 422
    assert client.post("/api/matches/none/unfair", json=said).status_code == 404


def test_lies_cannot_be_flagged_before_the_match_ends():
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    said = {"lie": 0, "reason": "silly"}
    assert client.post(f"/api/matches/{view['match_id']}/unfair", json=said).status_code == 404


def test_flags_are_grouped_with_what_players_said(monkeypatch):
    assert set(unfair.MEANINGS) == {reviewer.FAIR, *reviewer.ADVICE, unfair.FACTS}
    sent = [{"myth": "a", "reason": "silly", "note": ""}, {"myth": "b", "reason": "facts", "note": ""},
            {"myth": "b", "reason": "other", "note": "It is true"}, {"myth": "b"}]
    fake = SimpleNamespace(list_runs=lambda **_: [SimpleNamespace(inputs=item) for item in sent])
    monkeypatch.setattr(langsmith, "Client", lambda: fake)
    assert [(q["myth"], why) for q, why in unfair.flagged()] == [
        ("b", ["facts", "It is true", "no reason"]), ("a", ["silly"])]


@pytest.mark.parametrize("answer, cases, left", [
    ("silly", ["silly"], ["other"]), ("fair", ["fair"], ["myth", "other"]),
    (unfair.FACTS, [], ["other"])])
def test_decision_on_a_flagged_lie(monkeypatch, tmp_path, answer, cases, left):
    monkeypatch.setattr(unfair, "CASES_FILE", tmp_path / "cases.json")
    monkeypatch.setattr(unfair, "DONE_FILE", tmp_path / "done.json")
    question = {"topic": "Sports", "truth": "truth", "myth": "myth"}
    rounds.BANK_FILE.write_text("".join(
        json.dumps({**question, "myth": myth}) + "\n" for myth in ("myth", "other")))
    unfair.decide(question, answer)
    assert [case["expect"] for case in unfair._load(unfair.CASES_FILE)] == cases
    assert [q["myth"] for q in rounds.bank("Sports")] == left
    assert unfair._load(unfair.DONE_FILE) == ["myth"]


def test_failed_call_is_traced_with_its_error(runs):
    with pytest.raises(RuntimeError), usage.measure("judge", "sarvam-prism"):
        raise RuntimeError("no reply")
    run, = runs.values()
    assert "no reply" in run["error"]


def test_prompts_and_replies_stay_out_of_the_log_file():
    with usage.measure("judge", "sarvam-prism", {"heard": "secret words"}) as call:
        call["reply"] = "secret reply"
    assert "secret" not in usage.USAGE_FILE.read_text()


@pytest.mark.parametrize("switch, key, on", [
    ("true", "key", True), ("false", "key", False), ("true", "", False), ("", "key", False)])
def test_tracing_needs_the_switch_and_a_key(monkeypatch, switch, key, on):
    monkeypatch.setenv("LANGSMITH_TRACING", switch)
    monkeypatch.setenv("LANGSMITH_API_KEY", key)
    try:
        assert importlib.reload(tracing).ON is on
    finally:
        monkeypatch.setenv("LANGSMITH_TRACING", "false")
        importlib.reload(tracing)
