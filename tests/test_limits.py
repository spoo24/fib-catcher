"""The limits that protect the Sarvam credit online. No paid calls are made."""

from collections import Counter
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import config
import limits
import reactions
import server
import usage
import voice

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def online(monkeypatch):
    monkeypatch.setattr(config, "ONLINE", True)
    monkeypatch.setattr(config, "MATCHES_PER_VISITOR", 2)
    monkeypatch.setattr(limits, "_visits", Counter())
    monkeypatch.setattr(limits, "_day", None)
    monkeypatch.setattr(usage, "_spent", {"day": None, "rupees": 0.0})


def start(address="1.1.1.1", **headers):
    return client.post("/api/matches", json={"topic": "Everyday Science"},
                       headers={"cf-connecting-ip": address, **headers})


def spend(rupees):
    with usage.measure("speak", "test") as call:
        call["cost"] = rupees


def test_each_visitor_has_a_daily_limit():
    assert [start().status_code for _ in range(3)] == [200, 200, 429]
    assert "Come back tomorrow" in start().json()["detail"]
    assert start("2.2.2.2").status_code == 200


def test_a_faked_forwarded_address_or_new_browser_does_not_help():
    start(), start()
    assert start(**{"x-forwarded-for": "9.9.9.9", "user-agent": "another"}).status_code == 429


def test_one_home_on_ipv6_is_one_visitor():
    start("2001:db8:1:2::1"), start("2001:db8:1:2::2")
    assert start("2001:db8:1:2::3").status_code == 429
    assert start("2001:db8:1:3::1").status_code == 200


def test_the_daily_budget_stops_new_matches_but_not_running_ones():
    match = start().json()
    spend(config.DAILY_BUDGET)
    assert start("2.2.2.2").status_code == 429
    spend(1)  # below the hard stop, so calls still go through
    assert client.post(f"/api/matches/{match['match_id']}/rounds").status_code == 200


def test_the_hard_stop_refuses_every_paid_call():
    spend(config.HARD_STOP)
    with pytest.raises(usage.BudgetSpent):
        spend(1)
    assert usage.spent_today() == config.HARD_STOP


def test_a_match_can_be_finished_without_voice_after_the_hard_stop():
    match = start().json()["match_id"]
    client.post(f"/api/matches/{match}/rounds")
    spend(config.HARD_STOP)
    assert client.get(f"/api/matches/{match}/audio?turn=0").status_code == 503
    turn = client.post(f"/api/matches/{match}/turns",
                       json={"turn": 0, "objected": True, "explanation": "That is wrong"})
    assert turn.status_code == 200


def test_counts_start_again_the_next_day(monkeypatch):
    start(), start(), spend(config.HARD_STOP)
    assert start().status_code == 429
    tomorrow = usage.today() + timedelta(days=1)
    monkeypatch.setattr(usage, "today", lambda: tomorrow)
    assert usage.spent_today() == 0
    assert start().status_code == 200


def test_there_are_no_limits_on_your_own_computer(monkeypatch):
    monkeypatch.setattr(config, "ONLINE", False)
    spend(config.HARD_STOP)
    spend(1)
    assert all(start().status_code == 200 for _ in range(5))


def test_every_fixed_line_ships_with_the_code(monkeypatch):
    """Otherwise the free host pays to voice them again each time it wakes up."""
    monkeypatch.undo()
    lines = voice.Path(voice.__file__).parent / "lines"
    monkeypatch.setattr(voice, "LINES_DIR", lines)
    for line in [*reactions.INTROS, *sum(reactions.CATCHPHRASES.values(), [])]:
        assert voice.speak(line).parent == lines, line
