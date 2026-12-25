"""Game settings. Change these, then restart the server."""

MAX_ROUNDS = 2            # rounds in a match
STATEMENTS_PER_ROUND = 3  # statements in a round
WIN_SCORE = 50            # reaching this ends the match early

# "ai":    Sarvam writes every round. Saved rounds are the backup if a call fails.
# "saved": replay handwritten rounds and earlier AI rounds, with no LLM calls.
#          Topics have at least 4 saved rounds, with up to 5 statements each.
ROUND_SOURCE = "ai"
