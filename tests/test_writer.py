import json
import re
import threading
import time
from types import SimpleNamespace

import pytest

import config
import graph
import questions
import reviewer
import rounds
import sarvam
import server
import topics
import usage
import writer
from similar import same_subject
from tests.test_game import client, play_match, start

ANIMALS = ("otter heron gecko panda bison camel dingo eagle ferret gibbon hyena iguana jackal koala "
           "lemur moose newt ocelot puffin quail raven sloth tapir urchin viper walrus").split()


def reply(content, finish="stop"):
    used = SimpleNamespace(prompt_tokens=1000, completion_tokens=200,
                           prompt_tokens_details=SimpleNamespace(cached_tokens=400))
    message = SimpleNamespace(content=content)
    return SimpleNamespace(usage=used, choices=[SimpleNamespace(finish_reason=finish, message=message)])


class FakeModels:
    """Answers by the kind of question asked. Put replies in a list to use them first."""

    def __init__(self):
        self.replies = {"question": [], "check": [], "subjects": [], "topic": []}
        self.prompts = {name: [] for name in self.replies}
        self.models = {}
        self.finish = "stop"
        self.count = 0
        self.reviews = []  # fair chance of each myth, or an error. Fair once this is empty.

    def review(self, **kwargs):
        fair = self.reviews.pop(0) if self.reviews else 0.9
        if isinstance(fair, Exception):
            raise fair
        choice = lambda **chances: SimpleNamespace(probabilities=chances)
        return SimpleNamespace(usage=SimpleNamespace(input_tokens=300), answers={
            "lie": choice(fair=fair, detail=1 - fair, silly=0), "subject": choice(yes=0.1, no=0.9)})

    def ask(self, **kwargs):
        name = kwargs["response_format"]["json_schema"]["name"]
        prompt = kwargs["messages"][0]["content"]
        self.prompts[name].append(prompt)
        self.models[name] = kwargs["model"]
        waiting = self.replies[name]
        content = waiting.pop(0) if waiting else getattr(self, name)(prompt)
        if isinstance(content, Exception):
            raise content
        return reply(content if isinstance(content, str) else json.dumps(content),
                     self.finish if name == "check" else "stop")

    def question(self, prompt):
        animal = ANIMALS[self.count % len(ANIMALS)]
        self.count += 1
        return pair(animal)

    def check(self, prompt):
        return {"verdict": "false" if "myth" in prompt.split("Statement: ")[1] else "true"}

    def subjects(self, prompt):
        return {"subjects": [f"subject {i}" for i in range(14)]}

    def topic(self, prompt):
        return {"concern": "none", "allowed": True, "name": "Masala Chai"}


def pair(animal):
    return {"truth": f"The {animal} {animal}1 {animal}2.", "myth": f"The {animal} myth.",
            "explanation": f"Why {animal}."}


@pytest.fixture
def llm(monkeypatch):
    fake = FakeModels()
    client = SimpleNamespace(chat=SimpleNamespace(completions=fake.ask, completions_v2=fake.ask),
                             decisions=SimpleNamespace(create=fake.review))
    monkeypatch.setattr(sarvam, "get_client", lambda: client)
    monkeypatch.setattr(config, "ROUND_SOURCE", "ai")
    monkeypatch.setattr(config, "STATEMENTS_PER_ROUND", 3)
    return fake


def next_round(view):
    """Let every statement pass, then ask for the next round."""
    while not view.get("needs_round") and not view["over"]:
        view = client.post(f"/api/matches/{view['match_id']}/turns",
                           json={"turn": view["turn"], "objected": False}).json()
    return client.post(f"/api/matches/{view['match_id']}/rounds").json()


# Writing one question

def test_question_is_written_again_with_feedback(llm):
    llm.replies["check"] += [{"verdict": "unsure"}, {"verdict": "false"}]
    question = questions.make_question("Sports", "chess", 1, [])
    assert question["truth"].startswith("The gecko") or question["truth"].startswith("The heron")
    assert "rejected your last try" in llm.prompts["question"][1]
    assert "The otter myth." in llm.prompts["question"][1]


def test_question_is_dropped_after_too_many_tries(llm):
    llm.replies["check"] += [{"verdict": "unsure"}] * 4
    assert questions.make_question("Sports", "chess", 1, []) is None
    assert len(llm.prompts["question"]) == 2
    assert rounds.bank("Sports") == []
    assert len(rounds.CHECKS_FILE.read_text().splitlines()) == 2


def test_unfair_myth_is_written_again_with_advice(llm):
    llm.reviews += [0.1]
    question = questions.make_question("Sports", "chess", 1, [])
    retry = llm.prompts["question"][1]
    assert "The otter myth." in retry and reviewer.ADVICE["detail"] in retry
    assert question["myth"] != "The otter myth."


def test_unfair_myth_is_dropped_if_the_second_try_is_no_better(llm):
    llm.reviews += [0.1, 0.1]
    assert questions.make_question("Sports", "chess", 1, []) is None
    assert rounds.bank("Sports") == []


def test_question_is_played_but_not_saved_if_the_reviewer_fails(llm):
    llm.reviews += [RuntimeError("busy")]
    assert questions.make_question("Sports", "chess", 1, [])
    assert rounds.bank("Sports") == []


def test_card_gets_new_subjects_that_it_does_not_have(llm):
    old = topics.TOPICS["Sports"]["subjects"][0]
    llm.replies["subjects"] += [{"subjects": [old, *(f"{animal} racing" for animal in ANIMALS[:8])]}]
    stock = questions.Stock("match", "Sports", topics.TOPICS["Sports"]["subjects"])
    stock._find_subjects()
    assert old in llm.prompts["subjects"][0]  # so it is asked for others
    assert stock.subjects.count(old) == 1
    assert "otter racing" in stock.subjects


def test_new_subjects_come_before_those_played_lately(llm):
    own = topics.TOPICS["Sports"]["subjects"]
    rounds.save_ai_round("Sports", 1, [{"truth": s, "subject": s} for s in own])
    llm.replies["subjects"] += [{"subjects": [f"{animal} racing" for animal in ANIMALS[:8]]}]
    stock = questions.Stock("match", "Sports", own)
    stock._find_subjects()
    assert all(subject.endswith("racing") for subject in stock.subjects[:8])


def test_card_still_works_if_new_subjects_fail(llm):
    llm.replies["subjects"] += [RuntimeError("busy")]
    assert len(start("Sports")["statement"]) > 0


def test_checker_sees_one_sentence_at_a_time(llm):
    questions.make_question("Sports", "chess", 1, [])
    first, second = sorted(p.split("Statement: ")[1] for p in llm.prompts["check"])
    assert (first, second) == ("The otter myth.", "The otter otter1 otter2.")


def test_checker_that_thinks_too_long_counts_as_unsure(llm):
    llm.finish = "length"
    assert questions.make_question("Sports", "chess", 1, []) is None


@pytest.mark.parametrize("bad", [
    "not json",
    {"truth": "They swim.", "myth": "Otters fly.", "explanation": "Why."},
    {"truth": "Otters swim.", "myth": "It flies.", "explanation": "Why."},
    {"truth": "Vikings did not wear horned helmets.", "myth": "Vikings had horns.", "explanation": "Why."},
    {"truth": "...,", "myth": "Otters fly.", "explanation": "Why."},
    {"truth": "Otters swim.", "myth": "otters swim.", "explanation": "Why."},
])
def test_unusable_question_is_asked_for_again(llm, bad):
    llm.replies["question"] += [bad]
    assert writer.write_question("Sports", "chess", 1)["truth"] == "The otter otter1 otter2."


# Rounds

def test_ai_round_is_labelled_by_code_and_saved(llm):
    view = start("AI and Tech")
    assert view["source"] == "ai" and view["statement_count"] == 3
    saved = rounds.ai_rounds()[0]["statements"]
    assert 1 <= sum(s["is_lie"] for s in saved) <= 2
    for s in saved:
        assert s["text"] == (s["myth"] if s["is_lie"] else s["truth"])


def test_match_never_repeats_a_fact(llm):
    llm.replies["question"] += [pair("otter")] * 5
    next_round(start("AI and Tech"))
    truths = [s["truth"] for r in rounds.ai_rounds() for s in r["statements"]]
    assert len(truths) == 6 == len(set(truths))


def test_match_never_repeats_a_subject_in_other_words(llm):
    moral = "Snakes and Ladders began as a moral board game in ancient India."
    karma = "Snakes and Ladders started as a game about karma and spiritual ascent."
    subject = "snakes and ladders and its Indian origin"
    for truth, about in ((moral, subject), (karma, subject), ("Otters hold hands.", "otters"),
                         ("Owls hunt at night.", "owls")):
        rounds.save_question("Discover India", {**pair("x"), "truth": truth, "subject": about,
                                                "difficulty": 1})
    assert len(rounds.bank("Discover India")) == 4
    next_round(start("Discover India"))
    subjects = [s["subject"] for r in rounds.ai_rounds() for s in r["statements"]]
    assert len(subjects) == 6 and subjects.count(subject) == 1
    assert not any(subject in p for p in llm.prompts["question"])  # not written again either


@pytest.mark.parametrize("first, second, same", [
    ("Mysore Pak, created for a king's feast", "Mysore Pak \u2014 invented in the palace", True),
    ("Karnataka's Kambala \u2014 buffalo race", "Kambala buffalo race, run on slush", True),
    ("Mysore Pak, created for a king's feast", "Mysore Palace, lit by many bulbs", False),
    ("Karnataka's name, from two words", "Karnataka's Yakshagana, all night drama", False),
])
def test_same_subject(first, second, same):
    assert same_subject(first, second, "Karnataka") is same


def test_next_round_is_written_during_this_one_at_the_new_level(llm):
    view = start("AI and Tech")
    before = len(llm.prompts["question"])
    url = f"/api/matches/{view['match_id']}/turns"
    is_lie = [s["is_lie"] for s in rounds.ai_rounds()[0]["statements"]]
    for turn in range(2):
        assert len(llm.prompts["question"]) == before
        client.post(url, json={"turn": turn, "objected": is_lie[turn]})
    new = llm.prompts["question"][before:]
    ahead = graph.get_state(view["match_id"])["player_score"] > 0
    assert len(new) == questions.NEXT_BATCH
    assert all(writer.LEVELS[2 if ahead else 1] in prompt for prompt in new)


def test_every_question_in_a_match_has_its_own_subject(llm):
    next_round(start("AI and Tech"))
    subjects = [re.search("Subject: (.*)", p)[1] for p in llm.prompts["question"]]
    assert len(subjects) == len(set(subjects))


def test_second_match_starts_from_the_bank_with_unplayed_questions(llm):
    start("AI and Tech")  # writes 6 and plays 3
    llm.prompts["question"].clear()
    llm.replies["question"] += [RuntimeError("busy")] * 50
    view = start("AI and Tech")
    first, second = [{s["truth"] for s in r["statements"]} for r in rounds.ai_rounds()]
    assert view["source"] == "ai" and not first & second


def test_bank_fills_in_when_sarvam_is_busy(llm):
    start("AI and Tech")
    llm.replies["question"] += [RuntimeError("busy")] * 100
    start("AI and Tech")
    assert start("AI and Tech")["source"] == "ai"  # every saved question has been played by now


def test_slow_questions_do_not_hold_up_the_round(llm, monkeypatch):
    monkeypatch.setattr(questions, "in_background", lambda function, *args: threading.Thread(
        target=function, args=args, daemon=True).start())
    slow = threading.Event()

    def make(topic, subject, difficulty, avoid):
        if subject in ("a", "b"):
            slow.wait(5)
            return None
        return {**pair(subject), "subject": subject, "difficulty": 1}

    monkeypatch.setattr(questions, "make_question", make)
    stock = questions.Stock("m", "Sports", ["a", "b", "otter", "heron", "gecko"])
    stock.start(5, 1)
    begun = time.monotonic()
    assert len(stock.take(3, 2, 1, 4)) == 3 and time.monotonic() - begun < 2
    slow.set()


def test_topic_with_nothing_to_play_is_never_swapped(llm):
    llm.replies["question"] += [RuntimeError("busy")] * 60
    view = client.post("/api/matches", json={"topic": "masala chai"}).json()
    response = client.post(f"/api/matches/{view['match_id']}/rounds")
    assert response.status_code == 503
    llm.replies["question"].clear()
    # The match is still there, so the player can try again.
    assert client.get(f"/api/matches/{view['match_id']}").json()["needs_round"] is True


def test_short_round_is_better_than_none(llm):
    llm.replies["question"] += [pair("otter"), pair("heron")] + [RuntimeError("busy")] * 60
    view = client.post("/api/matches", json={"topic": "masala chai"}).json()
    view = client.post(f"/api/matches/{view['match_id']}/rounds").json()
    assert (view["topic"], view["statement_count"]) == ("Masala Chai", 2)


def test_wrong_objection_shows_the_explanation(llm):
    view = start("AI and Tech")
    statements = rounds.ai_rounds()[0]["statements"]
    turn = [s["is_lie"] for s in statements].index(False)
    url = f"/api/matches/{view['match_id']}/turns"
    for i in range(turn):
        client.post(url, json={"turn": i, "objected": False})
    last = client.post(url, json={"turn": turn, "objected": True}).json()["last"]
    assert (last["outcome"], last["explanation"]) == (
        "wrong_objection", statements[turn]["explanation"])


def test_match_still_works_without_a_key(monkeypatch):
    def missing():
        raise sarvam.KeyMissing("no key")
    monkeypatch.setattr(sarvam, "get_client", missing)
    monkeypatch.setattr(config, "ROUND_SOURCE", "ai")
    assert play_match("Everyday Science", lambda is_lie: is_lie)["result"] == "player"


def test_round_cannot_be_requested_twice():
    view = start("AI and Tech")
    assert client.post(f"/api/matches/{view['match_id']}/rounds").status_code == 409


# Saved rounds

def test_handwritten_mode_ignores_ai_rounds(monkeypatch):
    rounds.save_ai_round("AI and Tech", 1, [])
    used = [r["id"] for r in rounds.ROUNDS]
    assert rounds.pick_round("AI and Tech", 1, used) is not None
    monkeypatch.setattr(config, "ROUND_SOURCE", "handwritten")
    assert rounds.pick_round("AI and Tech", 1, used) is None


def test_saved_round_avoids_facts_already_seen(monkeypatch):
    first = rounds.pick_round("AI and Tech", 1, [])
    copy = {**first, "id": "copy"}
    monkeypatch.setattr(rounds, "ROUNDS", [first, copy, rounds.ROUNDS[-1]])
    seen = [s["truth"] for s in first["statements"]]
    assert rounds.pick_round("AI and Tech", 1, [first["id"]], seen)["id"] == rounds.ROUNDS[-1]["id"]


def test_older_rounds_are_not_replayed():
    old = {"id": "old", "topic": "AI and Tech", "difficulty": 1, "checked": True,
           "statements": []}
    rounds.AI_ROUNDS_FILE.write_text(json.dumps(old) + "\n")
    assert rounds.pick_round("AI and Tech", 1, [r["id"] for r in rounds.ROUNDS]) is None


def test_bank_does_not_keep_near_copies():
    for truth in ("Ice floats on water.", "Water: ice floats on it.", "Owls hunt at night."):
        rounds.save_question("Sports", {"truth": truth})
    assert len(rounds.bank("Sports")) == 2 and rounds.bank("History") == []


@pytest.mark.parametrize("file", ["BANK_FILE", "AI_ROUNDS_FILE"])
@pytest.mark.parametrize("damage", [b'{"topic": "AI and T', b"\xff\xfe broken\n", b"\n\n", b"12\n"])
def test_damaged_line_does_not_stop_matches(llm, file, damage):
    start("AI and Tech")
    with getattr(rounds, file).open("ab") as saved:
        saved.write(damage)
    questions_before, rounds_before = len(rounds.bank("AI and Tech")), len(rounds.ai_rounds())
    assert start("AI and Tech")["source"] == "ai"
    # What is saved after the damage can still be read.
    assert len(rounds.ai_rounds()) == rounds_before + 1
    assert len(rounds.bank("AI and Tech")) > questions_before


# Memory

def test_abandoned_match_is_forgotten_but_a_live_one_is_not(llm, monkeypatch):
    now = time.monotonic()
    abandoned, playing = start("AI and Tech"), start("AI and Tech")
    monkeypatch.setattr(graph.time, "monotonic", lambda: now + graph.FORGET_AFTER - 60)
    client.post(f"/api/matches/{playing['match_id']}/turns", json={"turn": 0, "objected": False})
    monkeypatch.setattr(graph.time, "monotonic", lambda: now + graph.FORGET_AFTER + 60)
    start("AI and Tech")
    gone, kept = abandoned["match_id"], playing["match_id"]
    assert client.get(f"/api/matches/{gone}").status_code == 404
    assert client.get(f"/api/matches/{kept}").status_code == 200
    assert gone not in graph._stocks and gone not in usage._calls and gone not in server.locks
    assert kept in graph._stocks


# Usage

# 600 full-price tokens, 400 cached and 200 written, at the DeepSeek prices.
CALL_COST = (600 * 14 + 400 * 0.25 + 200 * 55) / 1_000_000


def test_match_ends_with_its_total_cost(llm, monkeypatch):
    monkeypatch.setattr(config, "SHOW_USAGE", True)
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    llm.replies["question"] += ["not json"]
    view = play_match("AI and Tech", lambda is_lie: False)
    steps = {step["step"]: step["calls"] for step in view["usage"]["steps"]}
    # The unusable first reply is still paid for.
    assert steps == {"question": questions.FIRST_BATCH + 1, "checker": questions.FIRST_BATCH * 2,
                     "reviewer": questions.FIRST_BATCH, "subjects": 1}
    reviews = questions.FIRST_BATCH * 300 * 4 / 1_000_000
    calls = sum(steps.values()) - questions.FIRST_BATCH
    assert view["usage"]["cost"] == pytest.approx(calls * CALL_COST + reviews)
    saved = [json.loads(line) for line in usage.USAGE_FILE.read_text().splitlines()]
    assert len(saved) == sum(steps.values()) and saved[0]["match"] == view["match_id"]


def test_failed_call_is_recorded():
    with pytest.raises(RuntimeError), usage.for_match("failed-match"):
        with usage.measure("question", "sarvam-105b"):
            raise RuntimeError("no reply")
    assert usage.summary("failed-match")["calls"] == 1
    assert json.loads(usage.USAGE_FILE.read_text())["failed"] is True
