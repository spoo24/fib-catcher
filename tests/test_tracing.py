import importlib

import langsmith
import pytest

import config
import tracing
import usage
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
