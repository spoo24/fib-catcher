import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import judge
import sarvam
import usage
import voice
from server import app

client = TestClient(app)


@pytest.fixture
def match():
    view = client.post("/api/matches", json={"topic": "AI and Tech"}).json()
    client.post(f"/api/matches/{view['match_id']}/rounds")
    return view["match_id"]


class FakeSaaras:
    """Replies with a partial for each piece of audio, then a final."""

    def __init__(self, fail=False):
        self.messages, self.fail, self.audio = asyncio.Queue(), fail, 0

    def say(self, event, **fields):
        self.messages.put_nowait(SimpleNamespace(event=event, **fields))

    async def send_realtime_speech_start(self, _):
        pass

    async def send_realtime_audio_input(self, _):
        self.audio += 1
        if self.fail:
            self.say("error", is_fatal=True, message="down")
        self.say("transcript.partial", text="galat" if self.audio == 1 else "galat hai")

    async def send_realtime_speech_end(self, _):
        self.say("transcript.final", text="गलत है")

    async def send_realtime_end(self, _):
        self.say("session.end")

    async def __aiter__(self):
        while True:
            yield await self.messages.get()


@pytest.fixture
def saaras(monkeypatch):
    options = SimpleNamespace(fail=False)

    @asynccontextmanager
    async def connect(**_):
        yield FakeSaaras(options.fail)

    fake = SimpleNamespace(speech_to_text_realtime_streaming=SimpleNamespace(connect=connect))
    monkeypatch.setattr(sarvam, "get_live_client", lambda: fake)
    return options


def test_words_arrive_while_talking(match, saaras):
    with client.websocket_connect(f"/api/matches/{match}/listen?turn=0") as socket:
        second = b"\0" * voice.LIVE_BYTES_PER_SECOND
        socket.send_bytes(second)
        assert socket.receive_json() == {"partial": "galat"}
        socket.send_bytes(second)
        assert socket.receive_json() == {"partial": "galat hai"}
        socket.send_text("end")
        assert socket.receive_json() == {"text": "गलत है", "objection": True,
                                         "agreed": False, "noise": False}
    assert usage.summary(match)["cost"] == pytest.approx(2 * usage.LISTEN_PRICE)


def test_live_interruption_is_checked(match, saaras, monkeypatch):
    monkeypatch.setattr(judge, "interruption", lambda statement, heard: "agreement")
    url = f"/api/matches/{match}/listen?turn=0&interrupted=true"
    with client.websocket_connect(url) as socket:
        socket.send_text("end")
        heard = socket.receive_json()
        assert (heard["objection"], heard["agreed"]) == (False, True)


@pytest.mark.parametrize("kind", ["agreement", "objection"])
def test_only_a_clear_yes_is_answered_at_a_pause(match, saaras, monkeypatch, kind):
    monkeypatch.setattr(judge, "interruption", lambda statement, heard: kind)
    url = f"/api/matches/{match}/listen?turn=0&interrupted=true"
    with client.websocket_connect(url) as socket:
        socket.send_bytes(b"\0" * voice.LIVE_BYTES_PER_SECOND)
        assert socket.receive_json() == {"partial": "galat"}
        socket.send_text("pause")
        if kind == "objection":  # the reason may still be coming
            socket.send_bytes(b"\0" * voice.LIVE_BYTES_PER_SECOND)
            assert socket.receive_json() == {"partial": "galat hai"}
        else:
            assert socket.receive_json()["agreed"] is True


def test_bare_yes_waits_for_a_second_pause(match, saaras, monkeypatch):
    monkeypatch.setattr(judge, "is_plain_yes", lambda heard: heard == "galat")
    monkeypatch.setattr(judge, "interruption", lambda statement, heard: "agreement")
    url = f"/api/matches/{match}/listen?turn=0&interrupted=true"
    with client.websocket_connect(url) as socket:
        socket.send_bytes(b"\0" * voice.LIVE_BYTES_PER_SECOND)
        assert socket.receive_json() == {"partial": "galat"}
        socket.send_text("pause")
        socket.send_bytes(b"\0" * voice.LIVE_BYTES_PER_SECOND)  # "yes, but..."
        assert socket.receive_json() == {"partial": "galat hai"}


@pytest.mark.parametrize("turn, fail", [(0, True), (7, False)])
def test_closes_without_an_answer_when_it_cannot_work(match, saaras, turn, fail):
    saaras.fail = fail
    with client.websocket_connect(f"/api/matches/{match}/listen?turn={turn}") as socket:
        if fail:
            socket.send_bytes(b"\0\0")
        with pytest.raises(WebSocketDisconnect):
            while True:
                socket.receive_json()
