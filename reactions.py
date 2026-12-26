"""What the AI says after a turn: a catchphrase, then a short correction if one is needed."""

import random

# Each line is voiced once and then reused, so keep the lists short.
CATCHPHRASES = {
    "correct": [
        "That's right! You got me.",
        "Spot on! Nothing gets past you.",
        "Ouch. Exactly right!",
    ],
    "vague": [
        "You caught me! But you didn't say why.",
        "Good ear! Here is what's actually true.",
    ],
    "wrong_reason": [
        "You caught me, but your explanation is off.",
        "Right to object, but wrong reason!",
    ],
    "off_topic": ["You caught the lie, but that doesn't explain it."],
    "unavailable": ["You caught me!"],
    "wrong_objection": [
        "Nope! That one was true.",
        "Gotcha! I was telling the truth.",
    ],
    "missed": [
        "Ha! That was a lie, and you missed it.",
        "Too slow! I just lied to you.",
    ],
}


def speech(outcome, verdict, statement):
    """Return the lines to say, or an empty list if the lesson should just continue."""
    if outcome == "continue":
        return []
    kind = verdict if outcome == "caught" else outcome
    lines = [random.choice(CATCHPHRASES[kind])]
    if outcome == "wrong_objection":
        correction = statement.get("explanation", "")
    else:
        correction = "" if verdict == "correct" else statement["truth"]
    return lines + [correction] if correction else lines
