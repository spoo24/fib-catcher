import pytest

import config
import questions
import rounds
import topics
import writer
from tests.test_game import client, play_match
from tests.test_writer import llm  # noqa: F401 (llm is a fixture)


def new_match(topic):
    return client.post("/api/matches", json={"topic": topic})


def test_every_card_is_complete():
    for topic in topics.TOPICS.values():
        assert len(set(topic["subjects"])) >= 15
        assert topic["icon"] and topic["teaser"] and topic["colour"]
    assert set(rounds.topics()) <= set(topics.TOPICS)


def test_typed_topic_is_tidied_and_taught(llm):
    view = new_match("  masala   chai ").json()
    view = client.post(f"/api/matches/{view['match_id']}/rounds").json()
    assert (view["topic"], view["source"]) == ("Masala Chai", "ai")
    assert llm.prompts["topic"][0].endswith("Topic: masala chai")
    question = llm.prompts["question"][0]
    assert "Topic: Masala Chai" in question and "Subject: subject " in question
    assert (llm.models["topic"], llm.models["question"]) == ("sarvam-105b", writer.MODEL)


def test_typed_topic_played_again_avoids_recent_subjects(llm):
    rounds.save_ai_round("Karnataka", 1, [
        {"text": "x", "truth": "x", "is_lie": False, "subject": "Mysore Pak, created for a feast"}])
    llm.replies["topic"] += [{"concern": "none", "allowed": True, "name": "Karnataka"}]
    llm.replies["subjects"] += [{"subjects": ["Mysore Pak, invented in the palace"]
                                 + [f"place{i} thing{i}" for i in range(8)]}]
    new_match("karnataka")
    assert "Mysore Pak, created for a feast" in llm.prompts["subjects"][0]
    first = llm.prompts["question"][:questions.FIRST_BATCH]
    assert not any("Subject: Mysore Pak" in prompt for prompt in first)


def test_refused_topic(llm):
    llm.replies["topic"] += [{"concern": "politics", "allowed": False, "name": "Voting"}]
    response = new_match("who should I vote for")
    assert response.status_code == 400 and "can't teach" in response.json()["detail"]
    assert llm.prompts["question"] == []


def test_card_name_typed_by_hand_needs_no_check(llm):
    assert new_match("sports").json()["topic"] == "Sports"
    assert llm.prompts["topic"] == []


@pytest.mark.parametrize("topic", ["", "x", "x" * 61])
def test_bad_length_costs_nothing(llm, topic):
    assert new_match(topic).status_code == 400
    assert llm.prompts["topic"] == []


def test_failed_check_does_not_let_the_topic_through(llm):
    llm.replies["topic"] += ["not json", "not json"]
    assert new_match("volcanoes").status_code == 503


def test_only_handwritten_topics_without_the_ai():
    setup = client.get("/api/setup").json()
    assert [t["name"] for t in setup["topics"]] == rounds.topics()
    assert setup["own_topic"] is False
    assert new_match("History").status_code == 400


def test_all_cards_with_the_ai(monkeypatch):
    monkeypatch.setattr(config, "ROUND_SOURCE", "ai")
    setup = client.get("/api/setup").json()
    assert len(setup["topics"]) == 5 and setup["own_topic"] is True
