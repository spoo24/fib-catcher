import base64
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import config
import graph
import judge
import reactions
import sarvam as sarvam_module
import server
import usage
import voice
from server import app

client = TestClient(app)


@pytest.fixture
def match():
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    client.post(f"/api/matches/{view['match_id']}/rounds")
    return f"/api/matches/{view['match_id']}"


@pytest.fixture
def sarvam(monkeypatch):
    calls = []

    def convert(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(audios=[base64.b64encode(b"mp3 data").decode()])

    def transcribe(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(transcript=" RAG retrain nahi karta ")

    fake = SimpleNamespace(
        text_to_speech=SimpleNamespace(convert=convert),
        speech_to_text=SimpleNamespace(transcribe=transcribe),
    )
    monkeypatch.setattr(sarvam_module, "get_client", lambda: fake)
    return calls


def test_clip_is_paid_for_once(match, sarvam):
    for _ in range(2):
        response = client.get(f"{match}/audio?turn=0")
        assert response.status_code == 200
        assert response.content == b"mp3 data"
    assert len(sarvam) == 1
    total = usage.summary(match.split("/")[-1])
    assert total["cost"] == pytest.approx(len(sarvam[0]["text"]) * 0.002)


def test_transcript(match, sarvam):
    sound = b"x" * int(5.2 * voice.LIVE_BYTES_PER_SECOND)
    response = client.post(f"{match}/transcript?turn=0", content=sound,
                           headers={"Content-Type": "audio/wav"})
    assert response.json() == {"text": "RAG retrain nahi karta", "objection": True, "agreed": False,
                               "noise": False}
    assert sarvam[0]["file"] == ("objection.wav", sound, "audio/wav")
    total = usage.summary(match.split("/")[-1])
    assert total["cost"] == pytest.approx(6 * 0.49 / 60)  # billed per second, rounded up


@pytest.mark.parametrize("answer, objection, agreed", [
    (lambda statement, heard: "objection", True, False),
    (lambda statement, heard: "agreement", False, True),
    (lambda statement, heard: "reaction", False, False),
    (lambda statement, heard: 1 / 0, False, False),  # if the check fails, the lesson carries on
])
def test_talking_over_the_ai_is_checked(match, sarvam, monkeypatch, answer, objection, agreed):
    monkeypatch.setattr(judge, "interruption", answer)
    response = client.post(f"{match}/transcript?turn=0&interrupted=true", content=b"sound",
                           headers={"Content-Type": "audio/wav"})
    heard = response.json()
    assert (heard["objection"], heard["agreed"]) == (objection, agreed)


def test_player_cannot_hide_the_cost_of_a_recording(match, sarvam):
    client.post(f"{match}/transcript?turn=0&seconds=0", content=b"small but long",
                headers={"Content-Type": "audio/webm"})
    assert usage.summary(match.split("/")[-1])["cost"] == pytest.approx(30 * usage.LISTEN_PRICE)


def test_recordings_in_one_match_are_limited(match, sarvam, monkeypatch):
    monkeypatch.setattr(config, "LISTENS_PER_MATCH", 2)
    codes = [client.post(f"{match}/transcript?turn=0", content=b"x").status_code for _ in range(3)]
    assert codes == [200, 200, 429] and len(sarvam) == 2


def test_wrong_turn_or_match_costs_nothing(match, sarvam):
    assert client.get(f"{match}/audio?turn=7").status_code == 409
    assert client.get("/api/matches/nope/audio?turn=0").status_code == 404
    assert client.post(f"{match}/transcript?turn=7", content=b"x").status_code == 409
    assert client.post(f"{match}/transcript?turn=0", content=b"").status_code == 400
    too_big = b"x" * 2_000_001
    assert client.post(f"{match}/transcript?turn=0", content=too_big).status_code == 413
    assert sarvam == []


def test_reaction_is_spoken_for_the_turn_just_played(match, sarvam):
    assert client.get(f"{match}/reaction?turn=0&part=0").status_code == 409
    last = client.post(f"{match}/turns", json={"turn": 0, "objected": True}).json()["last"]
    assert client.get(f"{match}/reaction?turn=1&part=0").status_code == 200
    assert sarvam[-1]["text"] == last["speech"][0]
    missing = len(last["speech"])
    assert client.get(f"{match}/reaction?turn=1&part={missing}").status_code == 409


def test_missing_key_is_a_clear_error(match, monkeypatch):
    def missing():
        raise sarvam_module.KeyMissing("no key")
    monkeypatch.setattr(sarvam_module, "get_client", missing)
    assert client.get(f"{match}/audio?turn=0").status_code == 503


def test_opening_line(sarvam):
    response = client.get("/api/intro")
    assert response.status_code == 200 and response.content == b"mp3 data"
    assert sarvam[0]["text"] in reactions.INTROS


def test_every_clip_of_a_round_is_prepared_early(monkeypatch):
    prepared = []
    monkeypatch.setattr(server, "prepare_clip", lambda match_id, text: prepared.append(text))
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    view = client.post(f"/api/matches/{view['match_id']}/rounds").json()
    assert prepared[0] == view["statement"] and len(prepared) > view["statement_count"]
    state = graph.get_state(view["match_id"])
    assert {s["truth"] for s in state["statements"] if s["is_lie"]} <= set(prepared)


def test_match_ends_with_a_spoken_summary(match, sarvam, monkeypatch):
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    assert client.get(f"{match}/closing").status_code == 404  # not over yet
    view = {"over": False, "turn": 0}
    while not view["over"]:
        view = client.post(f"{match}/turns", json={"turn": view["turn"], "objected": False}).json()
    assert view["closing"] == reactions.closing(view["result"], view["lies"])
    assert client.get(f"{match}/closing").status_code == 200
    assert view["closing"] in [call.get("text") for call in sarvam]


@pytest.mark.parametrize("shown, said", [
    ("Wi-Fi's name means nothing.", "Wifi's name means nothing."),
    ("GPUs and LEDs, but not a GPU.", "G.P.U.s and LEDs, but not a GPU."),
    ("It began in 2008.", "It began in two thousand and eight."),
    ("CAPTCHAs cost $12,008 in 2000 and 1908.", "CAPTCHAs cost $12,008 in 2000 and 1908."),
])
def test_hard_words_are_respelled_for_the_voice(sarvam, shown, said):
    voice.speak(shown)
    assert sarvam[-1]["text"] == said
