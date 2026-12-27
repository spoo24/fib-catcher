"""Game settings. Change these, then restart the server."""

MAX_ROUNDS = 2            # rounds in a match
STATEMENTS_PER_ROUND = 3  # statements in a round
WIN_SCORE = 50            # reaching this ends the match early

# "handwritten": only the fixed rounds in rounds.json, with no LLM calls.
#                4 rounds per topic, with up to 5 statements each.
# "saved":       handwritten rounds and earlier checked AI rounds, with no LLM calls.
# "ai":          Sarvam writes every round. Saved rounds are the backup.
# ROUND_SOURCE = "handwritten"

ROUND_SOURCE="ai"

# Show "Behind the scenes" (AI calls and cost) on the final screen.
# Costs are always recorded in the terminal and usage.jsonl.
SHOW_USAGE = True

# Start with "Interrupt by talking" switched on. Players can switch it off on the page.
VOICE_INTERRUPT = True
