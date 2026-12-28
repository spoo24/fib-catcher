# Fib Catcher

A voice game where an AI teacher slips lies into its lessons and you interrupt to catch them. Built with Sarvam AI.

**Status:** work in progress. The game is playable in the browser with voice and AI-written rounds.

## How to play

Pick one of 5 topics, or type your own. A match has 2 rounds of 3 statements (set in `config.py`), and 1 or 2 statements in each round are lies. The AI reads them aloud. Talk over it when you spot one, or press Objection, and say why it is wrong, in English or mixed speech. If it sounds true, say so, or stay quiet and the lesson goes on.

| What happens | You | AI |
|---|---|---|
| You catch a lie | +10 | 0 |
| You explain it correctly | +5 | 0 |
| A lie slips past | 0 | +10 |
| You object to something true | 0 | +5 |

The higher score after the last round wins, or the first to 50. Change the match length in `config.py`, and the winning score follows it. The final screen corrects every lie.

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

## Put it online

`render.yaml` sets the game up on [Render](https://render.com)'s free plan. In Render, choose New, then Blueprint, pick this repository, and paste your `SARVAM_API_KEY` when asked.

Every match spends the owner's Sarvam credit, so three limits apply online, all set in `config.py`: 10 matches a day per visitor, no new matches after ₹100 in a day, and no paid calls at all after ₹120. The free plan forgets these counts when it restarts, so keep only a small Sarvam balance too.

## How it works

The game flow is a LangGraph graph that pauses at `play` until the player responds, and at `wait_for_round` while the next round is prepared.

```mermaid
graph TD
    start([Start]) --> wait_for_round
    wait_for_round --> teacher
    teacher -->|3 checked questions| liar
    liar --> play
    wait_for_round -->|AI turned off| saved_round
    teacher -->|not enough| saved_round
    saved_round --> play
    saved_round -->|no rounds left| finish
    saved_round -->|nothing to play yet| wait_for_round
    play -->|objected to a lie| judge
    play -->|anything else| score
    judge --> score
    score -->|next statement| play
    score -->|round over| adapt
    score -->|match over| finish
    adapt --> wait_for_round
    finish --> done([End])
```

The questions come from a second graph in `questions.py`. Each question is a truth and a matching myth about one subject. Several run side by side in the background, and the round starts as soon as 3 are ready.

```mermaid
graph TD
    start([Subject]) --> write
    write --> check
    check -->|truth is true, myth is false| bank([Ready to play, saved in the bank])
    check -->|rejected, with feedback| write
    check -->|rejected twice| dropped([Dropped])
```

To keep waiting short, round 1 uses unplayed questions from the bank when it has them, and round 2 is written during round 1. The bank also fills in when Sarvam is busy.

| File | Job |
|---|---|
| `graph.py` | Game flow |
| `config.py` | Settings: rounds, statements per round, where questions come from |
| `game.py` | Scoring and win rules |
| `topics.py` | Topic cards, and the safety check for typed topics (Sarvam 105B) |
| `questions.py` | Writes and checks questions in the background |
| `writer.py` | Prompts for subjects, truths and myths (DeepSeek V4.1 Flash) |
| `checker.py` | DeepSeek checks each sentence alone, without seeing our label |
| `judge.py` | Sarvam Prism decides whether an explanation is right |
| `question_bank.jsonl`, `fill_bank.py` | Checked questions, and the script that adds more |
| `evals/` | Scores the judge and the topic check, and shows questions for any topic |
| `reactions.py` | What the AI says after each turn |
| `usage.py` | Records tokens, time and cost of every call in `usage.jsonl` |
| `limits.py` | Limits matches per visitor and spending per day when online |
| `similar.py` | Spots repeated facts |
| `rounds.py`, `rounds.json` | Handwritten rounds and saved AI rounds |
| `voice.py` | Sarvam voice: Bulbul v4 Flash speaks, Saaras v4 listens |
| `lines/` | Voice clips of the fixed lines, shipped with the code |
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
