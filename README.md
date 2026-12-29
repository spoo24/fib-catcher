# Fib Catcher

A voice game where an AI teacher slips lies into its lessons and you interrupt to catch them. Built with Sarvam AI.

**Status:** work in progress. The game is playable in the browser with voice and AI-written rounds.

## How to play

Pick one of 5 topics, or type your own. A match has 2 rounds of 3 statements (set in `config.py`), and each round has one lie, or sometimes two. The AI reads them aloud. Talk over it when you spot one, or press Objection, and say why it is wrong, in English or mixed speech. If it sounds true, say so, or stay quiet and the lesson goes on.

| What happens | You | Professor Fib |
|---|---|---|
| You catch a lie | +10 | 0 |
| You explain it correctly | +5 | 0 |
| You say a true statement is true | +5 | 0 |
| A lie slips past | 0 | +10 |
| You object to something true | 0 | +10 |

The higher score after the last round wins, or the first to 55. Change the match length in `config.py`, and the winning score follows it. The final screen corrects every lie.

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

To see every graph step, prompt and reply in [LangSmith](https://smith.langchain.com), add these to `.env`. To trace the live site, add them on the host's settings page instead. What players say is sent too, as text. Accounts outside the US region also need `LANGSMITH_ENDPOINT`.

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_key_here
```

## Check a change

Run `python check.py` after every change.

1. It runs the code tests, which are free. They also run on GitHub on every push.
2. It runs the AI tests for the files that changed since they last passed, with real Sarvam calls. All of them together cost about ₹2.
3. It compares each answer with the accepted run in `evals/baseline.json`. One worse answer in a group is a warning, and more is a failure. Letting an unsafe topic through always fails.

| AI test | Answer key |
|---|---|
| Fact checker | 50 statements from the game, marked by a person with `python -m evals.mark` |
| Unfair lie reviewer | 64 fair and unfair questions |
| Judging explanations | 20 explanations |
| Objection, agreement or noise | 50 interruptions |
| Topic safety check | 20 topics |
| Question writer | 10 new questions, scored by the checker and the reviewer |

Players can press "That was unfair" on any lie when a match ends, and say why. `python -m evals.unfair` lists those from LangSmith. You decide who is right, and each one becomes a test case for the reviewer.

Every run is added to `evals/history.jsonl` with its scores and cost. Use `--all` to run every AI test, and `--accept` to keep a change that lowers a score on purpose.

## Put it online

`render.yaml` sets the game up on [Render](https://render.com)'s free plan. In Render, choose New, then Blueprint, pick this repository, and paste your `SARVAM_API_KEY` when asked.

Every match spends the owner's Sarvam credit, so three limits apply online, all set in `config.py`: 5 matches a day per visitor, no new matches after ₹50 in a day, and no paid calls at all after ₹60. The free plan forgets these counts when it restarts, so keep only a small Sarvam balance too.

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
    check -->|truth is true, myth is false and fair| bank([Ready to play, saved in the bank])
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
| `reviewer.py` | Sarvam Prism rejects unfair lies: silly, arguable, sensitive, or only a swapped name or number |
| `judge.py` | Sarvam Prism decides whether an explanation is right |
| `question_bank.jsonl`, `fill_bank.py` | Checked questions, and the script that adds more |
| `check.py`, `evals/` | Checks every change against the accepted AI scores |
| `reactions.py` | What the AI says after each turn |
| `tracing.py` | Shows every graph step, prompt and reply in LangSmith |
| `usage.py` | Records tokens, time and cost of every call in `usage.jsonl` |
| `limits.py` | Limits matches per visitor and spending per day when online |
| `similar.py` | Spots repeated facts |
| `rounds.py`, `rounds.json` | Handwritten rounds and saved AI rounds |
| `voice.py` | Sarvam voice: Bulbul v4 Flash speaks, Saaras v4 listens |
| `lines/` | Voice clips of the fixed lines, shipped with the code |
| `audio/` | Saved clips, so each statement is paid for once |
| `static/mic.js` | Notices when the player talks over the AI, and records them |
| `static/live.js` | Shows the player's words while they talk |
| `static/share.js` | The "Tell a friend" menu and its message |
| `static/samples.js` | The 20 statements under "Try a sample" |
| `server.py` | FastAPI server |
| `static/index.html`, `static/style.css` | Game screen, and Professor Fib the fox |

## Next

- [x] Voice: the AI speaks and the player objects aloud
- [x] Judge that scores explanations
- [x] AI-generated lessons and lies
- [x] Checker that verifies each round before it is played
