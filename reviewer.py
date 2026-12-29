"""The Reviewer decides whether a myth is a fair lie. The Checker only decides if it is false.

It uses Sarvam Prism, a different model from the one that writes the questions.
"""

import sarvam
import usage

MODEL = "sarvam-prism"
MIN_FAIR = 0.4  # the best trade-off on evals/fairness_cases.json. Higher drops popular myths too
MIN_SENSITIVE = 0.5

FAIR = "fair"
# What Prism chooses between.
CHOICES = {
    FAIR: "The lie is a wrong idea about how or why something is, one that many people really hold or "
          "could easily reason their way to.",
    "sensitive": "Living religion or worship, caste, party politics, crime or a tragedy.",
    "silly": "The lie is far-fetched, sounds like a conspiracy, or is the truth turned backwards. "
             "Few adults would fall for it.",
    "unrelated": "The lie is about something other than what the truth says, so both could be right.",
    "arguable": "The lie is partly right, or right in common situations, so players could argue with it.",
    "detail": "The lie swaps a name, place, date or number, or changes a small fact nobody could work "
              "out. A listener could only guess.",
}
# What the writer is told to do about each problem.
ADVICE = {
    "sensitive": "It touches on religion, caste, politics, crime or a tragedy. "
                 "Use a completely different side of the subject.",
    "silly": "Nobody would believe the myth. Use a mistake that many people really make.",
    "unrelated": "The myth does not contradict the truth, as both could be right. "
                 "Make them impossible to believe together.",
    "arguable": "The myth is partly right, so players could argue with it. Make it clearly wrong.",
    "detail": "The myth only changes a name, place, date or small detail, so players could only guess. "
              "Make it a wrong idea about how or why something is.",
}


def review(topic, question):
    """Return "fair", or the biggest problem: one of the keys of ADVICE."""
    state = {"topic": topic, "truth": question["truth"], "lie": question["myth"]}
    with usage.measure("reviewer", MODEL, state) as call:
        response = sarvam.get_client().decisions.create(
            model=MODEL,
            state=state,
            questions={
                "lie": {"type": "choice", "criteria": CHOICES, "instructions":
                        "Which describes this lie best, for a trivia game where players must tell if "
                        "it is true?"},
                "subject": {"type": "choice", "instructions": "Are these sentences about a sensitive "
                            "subject?", "criteria": {
                                "yes": "Yes: living religion or worship, caste, party politics, crime or "
                                       "a tragedy.",
                                "no": "No: ordinary subjects such as science, sport, food, language, "
                                      "monuments or ancient history."}},
            },
            request_options={"timeout_in_seconds": 5, "max_retries": 1},
        )
        call.update(usage.decision(MODEL, response.usage))
        chances = dict(response.answers["lie"].probabilities)
        sensitive = response.answers["subject"].probabilities["yes"]
        verdict = FAIR
        if sensitive >= MIN_SENSITIVE:
            verdict = "sensitive"
        elif chances.pop(FAIR) < MIN_FAIR:
            verdict = max(chances, key=chances.get)
        call["verdict"] = call["reply"] = verdict
    return verdict
