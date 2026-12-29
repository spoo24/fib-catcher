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
    "unsure": [
        "You caught me! Here is the full story.",
        "Good catch! Let me put it properly.",
    ],
    "off_topic": ["You caught the lie, but that doesn't explain it."],
    "unavailable": ["You caught me!"],
    "wrong_objection": [
        "Nope! That one was true.",
        "Gotcha! I was telling the truth.",
    ],
    "agreed": [  # very short, as the next statement follows
        "Yes, true!",
        "Correct!",
        "That's right!",
    ],
    "fooled": [
        "Ha! You agreed with a lie.",
        "Got you! That was not true at all.",
    ],
    "missed": [
        "Ha! That was a lie, and you missed it.",
        "Too slow! I just lied to you.",
    ],
}


# Said as soon as a topic is picked, while the round is prepared. Short, as nobody likes to wait.
INTROS = [
    "Class is in session. Catch me if you can!",
    "Listen closely. I am not always honest!",
    "Good choice! Try not to believe me.",
]


def speech(outcome, verdict, statement, agreed=False):
    """Return the lines to say, or an empty list if the lesson should just continue.

    `agreed` means the player said the statement is true, rather than staying silent.
    """
    if outcome == "continue":
        return [random.choice(CATCHPHRASES["agreed"])] if agreed else []
    kind = verdict if outcome == "caught" else outcome
    if outcome == "missed" and agreed:
        kind = "fooled"
    lines = [random.choice(CATCHPHRASES[kind])]
    if outcome == "wrong_objection":
        correction = statement.get("explanation", "")
    else:
        correction = "" if verdict == "correct" else statement["truth"]
    return lines + [correction] if correction else lines

def closing(result, lies):
    """Return how the AI sums up the match: how many lies were caught, then who won."""
    total, caught = len(lies), sum(lie["caught"] for lie in lies)
    every = {1: "my only lie", 2: "both of my lies"}.get(total, f"all {total} of my lies")
    if caught == total:
        count = f"You caught {every}."
    elif caught:
        count = f"You caught {caught} of my {total} lies."
    else:
        count = f"{every[0].upper()}{every[1:]} got past you."
    if result == "draw":
        ending = "So it's a draw. Or is that a lie too?"
    elif result == "player":
        ending = ("Okay, you win. Outfoxed by a detective!" if caught == total
                  else "That's enough to win. Nicely done, detective!" if caught
                  else "And you still win? Very suspicious, detective!")
    else:  # someone who caught every lie can only lose by objecting to true statements
        ending = ("But you doubted my truths too, so I win!" if caught == total
                  else "So I win! Stay suspicious, detective." if caught
                  else "I win! Never trust a fox, detective.")
    return f"{count} {ending}"
