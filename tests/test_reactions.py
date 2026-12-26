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
