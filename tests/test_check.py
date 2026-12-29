import json

import pytest

import check
from evals import mark, suites
from evals.suites import Suite


def make_suite(answers, **options):
    """A suite whose model gives these answers, one list per case."""
    cases = [{"id": key, "group": "right"} for key in answers]
    return Suite("Test", ["game.py"], lambda: cases, lambda c: (answers[c["id"]].pop(0), "said"), **options)


@pytest.fixture
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(check, "BASELINE_FILE", tmp_path / "baseline.json")
    monkeypatch.setattr(check, "HISTORY_FILE", tmp_path / "history.jsonl")
    monkeypatch.setattr(suites.time, "sleep", lambda seconds: None)

    def run(answers, accept=False, **options):
        monkeypatch.setattr(suites, "SUITES", {"test": make_suite(answers, **options)})
        return check.run_ai_tests(["test"], accept)
    return run


def baseline():
    return check.read_baseline()["test"]["cases"]


def test_first_run_is_what_later_runs_are_compared_with(files):
    assert files({"a": [True], "b": [False]})
    assert baseline() == {"a": True, "b": False}
    assert not check.needs_run(suites.SUITES["test"], check.read_baseline()["test"])


def test_one_worse_answer_warns_but_two_fail(files):
    files({"a": [True], "b": [True], "c": [True]})
    assert files({"a": [False] * 3, "b": [True], "c": [True]})
    assert baseline()["a"], "a small drop must not lower the bar"
    assert not files({"a": [False] * 3, "b": [False] * 3, "c": [True]})


def test_a_failed_change_is_tested_again_next_time(files, monkeypatch):
    files({"a": [True], "b": [True]})
    monkeypatch.setattr(check, "fingerprint", lambda names: "changed")
    files({"a": [False] * 3, "b": [False] * 3})
    assert check.needs_run(suites.SUITES["test"], check.read_baseline()["test"])


def test_one_unlucky_answer_is_forgiven(files, capsys):
    files({"a": [True]})
    files({"a": [False, True, True]})
    assert "WARN" not in capsys.readouterr().out


def test_accept_lowers_the_bar(files):
    files({"a": [True], "b": [True]})
    assert files({"a": [False] * 3, "b": [False] * 3}, accept=True)
    assert baseline() == {"a": False, "b": False}


def test_a_critical_mistake_always_fails(files):
    assert not files({"a": [False]}, critical="right")
    assert not files({"a": [False]}, critical="right", accept=True)


def test_a_broken_call_is_an_error_not_a_wrong_answer(files):
    files({"a": [True]})
    assert not files({"a": []})
    assert baseline() == {"a": True}
    assert json.loads(check.HISTORY_FILE.read_text().splitlines()[-1])["tests"]["test"]["status"] == "error"


def test_every_suite_watches_files_that_exist():
    for suite in suites.SUITES.values():
        for name in suite.files + suites.SHARED:
            assert (check.ROOT / name).exists() or name == "evals/fact_cases.json", name


@pytest.mark.parametrize("name", [n for n in suites.SUITES if n != "facts"])
def test_case_ids_are_unique(name):
    ids = [case["id"] for case in suites.SUITES[name].cases()]
    assert ids and len(ids) == len(set(ids))


@pytest.mark.parametrize("label, human, verdict, right", [
    ("false", "false", "false", True),   # a good lie, approved
    ("false", "true", "false", False),   # really true, but approved as a lie
    ("false", "true", "true", True),
    ("true", "true", "false", False),    # a good fact, thrown away
    ("true", "unsure", "true", False),   # unclear, so it should not be played
    ("true", "unsure", "unsure", True),
])
def test_the_checker_is_marked_against_the_person(monkeypatch, label, human, verdict, right):
    monkeypatch.setattr(suites.checker, "check", lambda texts: [verdict])
    monkeypatch.setattr(suites, "wait_turn", lambda model: None)
    assert suites._ask_fact({"text": "x", "label": label, "human": human}) == (right, verdict)


def test_an_unusable_question_counts_as_wrong(monkeypatch):
    def write(state):
        raise ValueError("The truth gives the myth away")
    monkeypatch.setattr(suites.questions, "write", write)
    monkeypatch.setattr(suites, "wait_turn", lambda model, calls=1: None)
    right, said = suites._ask_writer({"topic": "Sports", "id": "golf"})
    assert not right and "gives the myth away" in said


def test_marking_page_picks_a_fair_mix_and_hides_the_answers(monkeypatch, tmp_path):
    checks = [{"topic": "T", "subject": f"s{i}", "truth": f"t{i}", "myth": f"m{i}",
               "truth_verdict": "true" if i % 3 else "unsure", "myth_verdict": "false" if i % 4 else "true"}
              for i in range(200)]
    facts = mark.pick(checks)
    assert len(facts) == len({f["subject"] for f in facts}) == 50
    assert sum(f["logged"] == f["label"] for f in facts) == 30
    monkeypatch.setattr(mark, "FACTS_FILE", tmp_path / "facts.json")
    monkeypatch.setattr(suites, "FACTS_FILE", tmp_path / "facts.json")
    mark.save(facts[:2])
    assert set(mark.facts()[0]) == {"text", "topic", "human"}
    mark.mark(mark.Mark(number=0, human="true"))
    assert suites.marked_facts() == []  # one is still unmarked
    assert mark.mark(mark.Mark(number=1, human="unsure")) == {"left": 0}
    assert len(suites.marked_facts()) == 2
