# Fib Catcher

A voice game where an AI teacher slips lies into its lessons and you interrupt to catch them. Built with Sarvam AI.

**Status:** work in progress. The game is playable in the browser with voice and AI-written rounds.

## How to play

Pick a topic. A match has 2 rounds of 3 statements, and 1 or 2 statements in each round are lies. The AI reads them aloud. Talk over it when you spot one, or press Objection, and say why it is wrong, in English or mixed speech.

| What happens | You | AI |
|---|---|---|
| You catch a lie | +10 | 0 |
| You explain it correctly | +5 | 0 |
| A lie slips past | 0 | +10 |
| You object to something true | 0 | +5 |

The higher score after the last round wins, or the first to 50. Change the match length in `config.py`. The final screen corrects every lie.

## Run it

You need Python 3.11. These commands are for Windows PowerShell.

```powershell
git clone https://github.com/spoo24/fib-catcher.git
cd fib-catcher
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python server.py
```

For voice, create a `.env` file with your Sarvam key: `SARVAM_API_KEY=your_key_here`. Without it, the game still works as text with handwritten rounds. `ROUND_SOURCE` in `config.py` chooses between handwritten, saved and new AI rounds.

Open http://127.0.0.1:8000.

Run the tests with `python -m pytest`. They make no API calls.

## How it works

The game flow is a LangGraph graph that pauses at `play` until the player responds, and at `wait_for_round` while the next round is prepared.

```mermaid
graph TD
    start([Start]) --> wait_for_round
    wait_for_round --> teacher
    teacher --> liar
    liar --> checker
    checker -->|all correct| play
    checker -->|wrong fact| teacher
    checker -->|bad lie| liar
    checker -->|rejected twice| saved_round
    wait_for_round -->|AI turned off| saved_round
    teacher -->|failed| saved_round
    liar -->|failed| saved_round
    saved_round --> play
    saved_round -->|no rounds left| finish
    play -->|objected to a lie| judge
    play -->|anything else| score
    judge --> score
    score -->|next statement| play
    score -->|round over| adapt
    score -->|match over| finish
    adapt --> wait_for_round
    finish --> done([End])
```

| File | Job |
|---|---|
| `graph.py` | Game flow |
| `config.py` | Settings: rounds, statements per round, winning score |
| `game.py` | Scoring and win rules |
| `writer.py` | Teacher and Liar prompts (Sarvam 105B) |
| `checker.py` | DeepSeek labels each AI statement without seeing our labels |
| `judge.py` | Sarvam Prism decides whether an explanation is right |
| `evals/` | Scores the judge on hand-labelled explanations |
| `reactions.py` | What the AI says after each turn |
| `usage.py` | Records tokens, time and cost of every call in `usage.jsonl` |
| `similar.py` | Spots repeated facts |
| `rounds.py`, `rounds.json` | Handwritten rounds and saved AI rounds |
| `voice.py` | Sarvam voice: Bulbul v4 Flash speaks, Saaras v4 listens |
| `audio/` | Saved clips, so each statement is paid for once |
| `static/mic.js` | Notices when the player talks over the AI, and records them |
| `static/live.js` | Shows the player's words while they talk |
| `server.py` | FastAPI server |
| `static/index.html` | Game screen |

## Next

- [x] Voice: the AI speaks and the player objects aloud
- [x] Judge that scores explanations
- [x] AI-generated lessons and lies
- [x] Checker that verifies each round before it is played
