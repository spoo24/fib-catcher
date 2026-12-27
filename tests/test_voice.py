import base64
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import judge
import sarvam as sarvam_module
import usage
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
    response = client.post(f"{match}/transcript?turn=0&seconds=5.2", content=b"sound",
                           headers={"Content-Type": "audio/webm;codecs=opus"})
    assert response.json() == {"text": "RAG retrain nahi karta", "objection": True}
    assert sarvam[0]["file"] == ("objection.webm", b"sound", "audio/webm")
    total = usage.summary(match.split("/")[-1])
    assert total["cost"] == pytest.approx(6 * 0.49 / 60)  # billed per second, rounded up


@pytest.mark.parametrize("answer, objection", [
    (lambda statement, heard: True, True),
    (lambda statement, heard: False, False),
    (lambda statement, heard: 1 / 0, False),  # if the check fails, the lesson carries on
])
def test_talking_over_the_ai_is_checked(match, sarvam, monkeypatch, answer, objection):
    monkeypatch.setattr(judge, "is_objection", answer)
    response = client.post(f"{match}/transcript?turn=0&interrupted=true", content=b"sound",
                           headers={"Content-Type": "audio/wav"})
    assert response.json()["objection"] is objection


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
