import pytest

import reactions

LIE = {"text": "A lie.", "truth": "The truth.", "explanation": "Because."}


@pytest.mark.parametrize("outcome, verdict, correction", [
    ("caught", "correct", None),
    ("caught", "vague", "The truth."),
    ("caught", "wrong_reason", "The truth."),
    ("caught", "off_topic", "The truth."),
    ("caught", "unavailable", "The truth."),
    ("missed", "", "The truth."),
    ("wrong_objection", "", "Because."),
])
def test_catchphrase_then_correction(outcome, verdict, correction):
    lines = reactions.speech(outcome, verdict, LIE)
    assert lines[0] in reactions.CATCHPHRASES[verdict or outcome]
    assert lines[1:] == ([correction] if correction else [])


def test_nothing_is_said_when_the_lesson_continues():
    assert reactions.speech("continue", "", LIE) == []


def test_handwritten_statement_without_an_explanation():
    assert len(reactions.speech("wrong_objection", "", {"text": "x", "truth": "x"})) == 1


def test_agreeing_gets_an_answer():
    truth = {"text": "x", "truth": "x"}
    assert reactions.speech("continue", "", truth, agreed=True)[0] in reactions.CATCHPHRASES["agreed"]
    fooled = reactions.speech("missed", "", LIE, agreed=True)
    assert fooled[0] in reactions.CATCHPHRASES["fooled"] and fooled[1] == "The truth."


@pytest.mark.parametrize("result, caught, expected", [
    ("player", [1, 1], "You caught both of my lies. Okay, you win."),
    ("player", [1, 1, 0], "You caught 2 of my 3 lies. That's enough to win."),
    ("player", [0, 0], "Both of my lies got past you. And you still win?"),
    ("ai", [1], "You caught my only lie. But you doubted my truths too, so I win!"),
    ("ai", [1, 0], "You caught 1 of my 2 lies. So I win!"),
    ("ai", [0, 0, 0], "All 3 of my lies got past you. I win!"),
    ("draw", [1, 0], "You caught 1 of my 2 lies. So it's a draw."),
])
def test_closing_matches_how_the_match_went(result, caught, expected):
    assert reactions.closing(result, [{"caught": bool(c)} for c in caught]).startswith(expected)
