import json
from types import SimpleNamespace

import pytest

import config
import rounds
import sarvam
import usage
import writer
from tests.test_game import client, play_match, start


@pytest.fixture
def llm(monkeypatch):
    """A fake model. Put replies in the list; they are used in order."""
    replies, prompts = [], []

    def completions(**kwargs):
        prompts.append(kwargs["messages"][0]["content"])
        message = SimpleNamespace(content=replies.pop(0))
        used = SimpleNamespace(prompt_tokens=1000, completion_tokens=200,
                               prompt_tokens_details=SimpleNamespace(cached_tokens=400))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=used)

    def completions_v2(**kwargs):
        """The checker. It agrees with our labels unless `verdicts` has something else."""
        checks = verdicts.pop(0) if verdicts else ["false", "true", "true"]
        content = json.dumps({"checks": [
            {"id": i, "verdict": v} for i, v in enumerate(checks, 1)]})
        checked.append(kwargs["messages"][0]["content"])
        return SimpleNamespace(usage=None, choices=[
            SimpleNamespace(message=SimpleNamespace(content=content))])

    verdicts, checked = [], []
    fake = SimpleNamespace(chat=SimpleNamespace(
        completions=completions, completions_v2=completions_v2))
    monkeypatch.setattr(sarvam, "get_client", lambda: fake)
    monkeypatch.setattr(config, "ROUND_SOURCE", "ai")
    monkeypatch.setattr(config, "STATEMENTS_PER_ROUND", 3)
    # Always turn the first fact into the only lie.
    monkeypatch.setattr(writer.random, "randint", lambda low, high: 1)
    monkeypatch.setattr(writer.random, "sample", lambda options, count: list(options)[:count])
    return SimpleNamespace(
        replies=replies, prompts=prompts, verdicts=verdicts, checked=checked)


def facts_reply(count=3):
    return json.dumps({"facts": [
        {"truth": f"Fact {i}.", "explanation": f"Reason {i}."} for i in range(count)]})


LIE_REPLY = json.dumps({"lies": [{"id": 1, "text": "A lie."}]})


def test_ai_round_is_labelled_by_code_and_saved(llm):
    llm.replies += [facts_reply(), LIE_REPLY]
    view = start("AI and Tech")
    assert (view["source"], view["statement"]) == ("ai", "A lie.")
    saved = rounds.ai_rounds()[0]["statements"]
    assert [s["is_lie"] for s in saved] == [True, False, False]
    assert saved[0]["truth"] == "Fact 0."


def test_teacher_is_told_what_to_avoid(llm):
    llm.replies += [facts_reply(), LIE_REPLY, facts_reply(), LIE_REPLY]
    start("AI and Tech")
    start("AI and Tech")
    assert "Fact 2." in llm.prompts[2]


def test_wrong_objection_shows_the_explanation(llm):
    llm.replies += [facts_reply(), LIE_REPLY]
    view = start("AI and Tech")
    url = f"/api/matches/{view['match_id']}/turns"
    client.post(url, json={"turn": 0, "objected": False})
    last = client.post(url, json={"turn": 1, "objected": True}).json()["last"]
    assert (last["outcome"], last["explanation"]) == ("wrong_objection", "Reason 1.")


def test_bad_reply_is_retried(llm):
    llm.replies += ["not json", facts_reply(), json.dumps({"lies": []}), LIE_REPLY]
    assert start("AI and Tech")["source"] == "ai"


@pytest.mark.parametrize("replies", [
    [facts_reply(2), facts_reply(2)],
    [facts_reply(), json.dumps({"lies": [{"id": 1, "text": "Fact 0."}]}), "{}"],
])
def test_failure_falls_back_to_a_saved_round(llm, replies):
    llm.replies += replies
    assert start("AI and Tech")["source"] == "saved"
    assert rounds.ai_rounds() == []


def test_match_still_works_without_a_key(monkeypatch):
    def missing():
        raise sarvam.KeyMissing("no key")
    monkeypatch.setattr(sarvam, "get_client", missing)
    monkeypatch.setattr(config, "ROUND_SOURCE", "ai")
    assert play_match("Everyday Science", lambda is_lie: is_lie)["result"] == "player"


def test_round_cannot_be_requested_twice():
    view = start("AI and Tech")
    assert client.post(f"/api/matches/{view['match_id']}/rounds").status_code == 409


# 600 full-price tokens, 400 cached and 200 written, at the sarvam-105b prices.
CALL_COST = (600 * 10 + 400 * 0.25 + 200 * 25) / 1_000_000


def test_match_ends_with_its_total_cost(llm, monkeypatch):
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    llm.replies += ["not json", facts_reply(), LIE_REPLY]
    view = play_match("AI and Tech", lambda is_lie: is_lie)
    steps = {step["step"]: step for step in view["usage"]["steps"]}
    # The unusable first reply is still paid for.
    assert (steps["teacher"]["calls"], steps["liar"]["calls"]) == (2, 1)
    assert view["usage"]["tokens"] == 3600
    assert view["usage"]["cost"] == pytest.approx(3 * CALL_COST)
    saved = [json.loads(line) for line in usage.USAGE_FILE.read_text().splitlines()]
    assert len(saved) == 4 and saved[0]["match"] == view["match_id"]


def test_failed_call_is_recorded():
    with pytest.raises(RuntimeError), usage.for_match("failed-match"):
        with usage.measure("teacher", "sarvam-105b"):
            raise RuntimeError("no reply")
    assert usage.summary("failed-match")["calls"] == 1
    assert json.loads(usage.USAGE_FILE.read_text())["failed"] is True


def test_handwritten_mode_ignores_ai_rounds(monkeypatch):
    rounds.save_ai_round("AI and Tech", 1, [])  # saved rounds have passed the checker
    used = [r["id"] for r in rounds.ROUNDS]
    assert rounds.pick_round("AI and Tech", 1, used) is not None
    monkeypatch.setattr(config, "ROUND_SOURCE", "handwritten")
    assert rounds.pick_round("AI and Tech", 1, used) is None


def named_facts(*truths):
    return json.dumps({"facts": [{"truth": t, "explanation": "Why."} for t in truths]})


def test_match_never_repeats_a_fact_even_if_the_teacher_does(llm):
    spin = "Earth spins on its axis once every twenty four hours."
    again = "Earth spins once on its axis every twenty four hours."
    llm.replies += [named_facts(spin, "Magnets attract iron.", "Ice floats on water."), LIE_REPLY]
    view = start("Everyday Science")
    llm.replies += [named_facts(again, "Bees see ultraviolet light.", "Owls hunt at night.",
                                "Bees can see ultraviolet light.", "Lava is melted rock."),
                    LIE_REPLY]
    while not view.get("needs_round"):
        view = client.post(f"/api/matches/{view['match_id']}/turns",
                           json={"turn": view["turn"], "objected": False}).json()
    client.post(f"/api/matches/{view['match_id']}/rounds")
    truths = [s["truth"] for s in rounds.ai_rounds()[1]["statements"]]
    assert truths == ["Bees see ultraviolet light.", "Owls hunt at night.", "Lava is melted rock."]


def test_facts_from_earlier_matches_are_the_last_choice():
    facts = [{"truth": t} for t in ("Ice floats on water.", "Owls hunt at night.", "Lava is hot.")]
    chosen = writer._choose(facts, 2, seen=[], recent=["Ice floats on water."])
    assert [f["truth"] for f in chosen] == ["Owls hunt at night.", "Lava is hot."]


def test_saved_round_avoids_facts_already_seen(monkeypatch):
    first = rounds.pick_round("AI and Tech", 1, [])
    copy = {**first, "id": "copy"}
    monkeypatch.setattr(rounds, "ROUNDS", [first, copy, rounds.ROUNDS[-1]])
    seen = [s["truth"] for s in first["statements"]]
    assert rounds.pick_round("AI and Tech", 1, [first["id"]], seen)["id"] == rounds.ROUNDS[-1]["id"]


def test_checker_does_not_see_our_labels(llm):
    llm.replies += [facts_reply(), LIE_REPLY]
    start("AI and Tech")
    assert "1. A lie." in llm.checked[0] and "2. Fact 1." in llm.checked[0]
    assert "Fact 0." not in llm.checked[0]  # the truth behind the lie would give it away


def test_wrong_fact_goes_back_to_the_teacher(llm):
    new = ["Ice floats on water.", "Owls hunt at night.", "Lava is melted rock."]
    llm.verdicts += [["false", "false", "true"]]
    llm.replies += [facts_reply(), LIE_REPLY, named_facts(*new), LIE_REPLY]
    view = start("AI and Tech")
    assert view["source"] == "ai" and len(llm.checked) == 2
    assert [s["truth"] for s in rounds.ai_rounds()[0]["statements"]] == new


def test_lie_that_is_true_goes_back_to_the_liar_only(llm):
    llm.verdicts += [["true", "true", "true"]]
    better = json.dumps({"lies": [{"id": 1, "text": "A better lie."}]})
    llm.replies += [facts_reply(), LIE_REPLY, better]
    assert start("AI and Tech")["statement"] == "A better lie."
    assert rounds.ai_rounds()[0]["statements"][0]["truth"] == "Fact 0."


def test_unsure_twice_falls_back_to_a_handwritten_round(llm):
    llm.verdicts += [["false", "unsure", "true"]] * 2
    llm.replies += [facts_reply(), LIE_REPLY] * 2
    assert start("AI and Tech")["source"] == "saved"
    assert rounds.ai_rounds() == [] and len(rounds.CHECKS_FILE.read_text().splitlines()) == 2


def test_checker_that_skips_a_statement_is_not_trusted(llm):
    llm.verdicts += [["false", "true"]]
    llm.replies += [facts_reply(), LIE_REPLY]
    assert start("AI and Tech")["source"] == "saved"


def test_unchecked_rounds_are_not_replayed():
    old = {"id": "old", "topic": "AI and Tech", "difficulty": 1, "statements": []}
    rounds.AI_ROUNDS_FILE.write_text(json.dumps(old) + "\n")
    assert rounds.pick_round("AI and Tech", 1, [r["id"] for r in rounds.ROUNDS]) is None
