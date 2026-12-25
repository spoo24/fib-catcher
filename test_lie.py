import json
import os
import sys

from dotenv import load_dotenv
from sarvamai import SarvamAI

# Stops Windows terminals crashing on characters such as the rupee sign.
sys.stdout.reconfigure(encoding="utf-8")

load_dotenv()
api_key = os.environ.get("SARVAM_API_KEY")
if not api_key:
    sys.exit("SARVAM_API_KEY is missing. Add it to a .env file in this folder.")

client = SarvamAI(api_subscription_key=api_key)

prompt = """You are writing one round of a game where players spot a false statement.
Topic: how RAG (retrieval-augmented generation) works.

Write exactly 5 items, with ids 1 to 5. Exactly 1 item is a lie, at any position.

For each item, fill the fields in this order:
1. "truth": one short, well-established, true sentence about the topic.
2. "is_lie": true for the one lie, false for the other 4.
3. "text": what the teacher says aloud.
   - If is_lie is false, copy "truth" exactly, word for word.
   - If is_lie is true, rewrite "truth" so it states a mistake that real beginners
     commonly believe about this point. An expert must be able to say it is clearly false.

Rules for the lie:
- It must describe something that sounds sensible and could plausibly work that way.
- Do not just swap a word for its opposite or for something absurd.
- Example from another topic. Truth: "Seasons are caused by the tilt of Earth's axis."
  Good lie: "Seasons are caused by Earth moving closer to and further from the Sun."
  Bad lie: "Seasons are caused by the tilt of the Moon's axis."
- Keep the same tone and a similar length to the true statements.
- Do not use giveaway words such as always, never, completely, guarantees or 100%.

Each item must cover a different point. Keep every sentence under 25 words.

Reply with only JSON in this shape, with all 5 items:
{"statements": [{"id": 1, "truth": "...", "is_lie": false, "text": "..."}]}"""

response = client.chat.completions(
    model="sarvam-105b",
    messages=[{"role": "user", "content": prompt}],
    reasoning_effort=None,
    response_format={"type": "json_object"},
    max_tokens=1000,
)

reply = response.choices[0].message.content
print(reply)

if not reply:
    sys.exit(f"Empty reply. Finish reason: {response.choices[0].finish_reason}")

statements = json.loads(reply)["statements"]
lies = [s for s in statements if s["is_lie"]]

# A true statement must match its truth exactly, and a lie must differ from it.
bad_labels = [s for s in statements if s["is_lie"] == (s["text"] == s["truth"])]

print("\nStatements:", len(statements))
print("Lies:", len(lies))
print("Bad labels:", len(bad_labels))
for s in lies:
    print("\nLie:  ", s["text"])
    print("Truth:", s["truth"])

passed = len(statements) == 5 and len(lies) == 1 and not bad_labels
print("\nFormat check:", "PASS" if passed else "FAIL")
