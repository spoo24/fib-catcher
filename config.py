"""Game settings. Change these, then restart the server."""

import os

MAX_ROUNDS = 2            # rounds in a match
STATEMENTS_PER_ROUND = 3  # statements in a round

# "handwritten": only the fixed rounds in rounds.json, with no LLM calls.
#                4 rounds per topic, with up to 5 statements each.
# "saved":       handwritten rounds and earlier checked AI rounds, with no LLM calls.
# "ai":          Sarvam writes every round. Saved rounds are the backup.
# ROUND_SOURCE = "handwritten"

ROUND_SOURCE="ai"

# Limits, in rupees and matches a day (Indian time). They only apply online, not on your laptop.
# A match costs about Rs 2.
DAILY_BUDGET = 50        # after this, no new matches start
HARD_STOP = 60           # after this, every paid call is refused, even during a match
MATCHES_PER_VISITOR = 15  # people on the same Wi-Fi count as one visitor
LISTENS_PER_MATCH = 60   # recordings in one match. A normal match needs about 10

# Hosts such as Render set PORT. Without it, only this computer can open the game.
ONLINE = "PORT" in os.environ

# Show "Behind the scenes" (AI calls and cost) on the final screen. Players do not need it.
# Costs are always recorded in the terminal and usage.jsonl.
SHOW_USAGE = False

# Start with "Interrupt by talking" switched on. Players can switch it off on the page.
VOICE_INTERRUPT = True
