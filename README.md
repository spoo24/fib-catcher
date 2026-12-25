# Fib Catcher

A voice game where an AI teacher slips lies into its lessons and you interrupt to catch them. Built with Sarvam AI.

**Status:** work in progress. The game is playable in the browser with handwritten rounds. Voice and AI-generated rounds are not added yet.

## How to play

Pick a topic. Each round has 5 statements, and 1 or 2 of them are lies. Object when you spot one and say why it is wrong.

| What happens | You | AI |
|---|---|---|
| You catch a lie | +10 | 0 |
| You explain it correctly (coming soon) | +5 | 0 |
| A lie slips past | 0 | +10 |
| You object to something true | 0 | +5 |

First to 50 wins. If the rounds run out first, the higher score wins. The final screen corrects every lie.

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

Open http://127.0.0.1:8000. The game does not need an API key yet.

Run the tests with `python -m pytest`. They make no API calls.

## How it works

The game flow is a LangGraph graph that pauses at `play` until the player responds.

```mermaid
graph TD
    start([Start]) --> get_round
    get_round --> play
    get_round -->|no rounds left| finish
    play -->|objected to a lie| judge
    play -->|anything else| score
    judge --> score
    score -->|next statement| play
    score -->|round over| adapt
    score -->|someone reached 50| finish
    adapt --> get_round
    finish --> done([End])
```

| File | Job |
|---|---|
| `graph.py` | Game flow |
| `game.py` | Scoring and win rules |
| `rounds.py`, `rounds.json` | Handwritten rounds |
| `server.py` | FastAPI server |
| `static/index.html` | Game screen |

## Next

- [ ] Voice: the AI speaks and the player objects aloud
- [ ] Judge that scores explanations
- [ ] AI-generated lessons and lies
- [ ] Checker that verifies each round before it is played
