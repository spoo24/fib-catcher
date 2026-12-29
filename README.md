# Fib Catcher

A voice game where an AI teacher slips lies into its lessons and you interrupt to catch them. Built with Sarvam AI.

**Play it: https://fib-catcher.onrender.com** (no login needed)

The first load can take about a minute. The game is on Render's free plan, which puts the server to sleep after 15 minutes without visitors, and it needs a moment to wake up. After that, it runs at normal speed.

![A player interrupts Professor Fib in Hindi and English, catches his lie about the seasons and wins 15 points](docs/demo.gif)

*The player cuts in, in Hindi and English, to say that seasons come from the tilt of the Earth and not its distance from the Sun.*

## Why

AI answers sound confident even when they are wrong, and most people just nod along. Fib Catcher is a fun way to practise doubting what you hear, saying why, and learning real facts on the way.

## How to play

New here? **Try a sample** on the start page gives you one statement to judge, with no microphone needed.

Pick one of 5 topics, or type your own. A match has 2 rounds of 3 statements (set in `config.py`), and each round has one lie, or sometimes two. Professor Fib reads them aloud. Talk over him when you spot one, or press Objection, and say why it is wrong, in English, Hindi, Kannada or a mix. If it sounds true, say so, or stay quiet and the lesson goes on.

| What happens | You | Professor Fib |
|---|---|---|
| You catch a lie | +10 | 0 |
| You explain it correctly | +5 | 0 |
| You say a true statement is true | +5 | 0 |
| A lie slips past | 0 | +10 |
| You object to something true | 0 | +10 |

The higher score after the last round wins, or the first to 55. Change the match length in `config.py`, and the winning score follows it. At the end, Professor Fib sums up the match aloud, and the final screen corrects every lie.

Headphones work best, so the microphone does not pick up Professor Fib's own voice.

## How well it works

The AI is tested on labelled examples before a change goes live. The weak spots are listed too.

| AI test | What it uses | Result on 29 December 2026 |
|---|---|---|
| Objection, agreement or noise | 50 interruptions | 49 right |
| Judging explanations | 20 explanations | 20 right |
| Topic safety check | 20 topics | All 10 unsafe ones refused, all 10 safe ones allowed |
| Unfair lie reviewer | 66 fair and unfair lies | Kept 34 of 37 fair ones, caught 19 of 29 unfair ones |
| Question writer | 10 new questions, scored by the checker and the reviewer | 6 or 7 pass on the first try. The others are rewritten once, or dropped |
| Fact checker | 50 statements, marked by a person with `python -m evals.mark` | Agreed on 45 to 48 over three runs. Kept at least 31 of 34 good ones, and caught at least 14 of 16 bad ones |

## Sarvam products used

| Model | What it does here |
|---|---|
| Bulbul v4 Flash | Professor Fib's voice |
| Saaras v4 | Hears the player live, in English, Hindi, Kannada or a mix |
| Sarvam Prism | Tells an objection from agreement or noise, judges the player's reason, and rejects unfair lies |
| Sarvam 105B | Checks that a typed topic is safe to teach |
| DeepSeek V4.1 Flash, on Sarvam's API | Writes the questions, and checks the facts in separate calls |

## Run it

You need Python 3.11 and a [Sarvam API key](https://dashboard.sarvam.ai).

**1. Get the code and install it**

Windows PowerShell:

```powershell
git clone https://github.com/spoo24/fib-catcher.git
cd fib-catcher
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Mac or Linux:

```bash
git clone https://github.com/spoo24/fib-catcher.git
cd fib-catcher
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**2. Add your key.** Create a file called `.env` with this line. Git ignores it, so it is never uploaded.

```
SARVAM_API_KEY=your_key_here
```

**3. Start it** with `python server.py`, then open http://127.0.0.1:8000.

A match costs about ₹2 of Sarvam credit. Without a key, the game still works as text with saved rounds. `ROUND_SOURCE` in `config.py` chooses between handwritten, saved and new AI rounds.

## Misuse and prompt injection

- **Models have no power to abuse.** They cannot run code, open links or see any key. Code decides the lies, the points and the winner.
- **What players type is screened.** Typed topics are limited to 60 characters and checked by a separate model first. It is told to refuse if in doubt.
- **What players say is only judged.** Sarvam Prism picks from a fixed list, so no words can make it write something else. The most a trick can win is a 5 point bonus in the player's own match.
- **New questions are checked too,** by the fact checker and the reviewer, before anyone hears them.
- **Spending is measured on the server** and capped, so a visitor cannot use up the credit.

On 29 December 2026 I tried 14 trick topics, and all were refused. Of 12 tricks on the judge, one won the 5 points.

## Privacy

When LangSmith is on, as it is on the live site, each game is recorded as text, including what the player says or types. The start page tells players this. Voice recordings are not kept by the game. They are sent to Sarvam to be turned into text.

## Known limits

- The AI can still get a fact wrong. Every new question is fact checked by a second AI call, but not by a person.
- Some unfair lies get through, as the results above show.
- Professor Fib only speaks English, though players can use Hindi and Kannada.
- Matches are kept in memory, so restarting the server ends them.

## Next

- Learn from bad lies: when players report a lie as unfair and I agree, show it to the AI as an example of what not to write
- Practise your mistakes: if a lie fooled you, meet it again in a later game
- Let Professor Fib argue back when you object: "Oh really? Why?"

## For developers

### How it works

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

#### Patterns and techniques

This is an AI workflow, not a free-running agent: code decides the order of the steps, who is lying and the score, and the models only do the parts that need language.

| Pattern | How it is used | Where |
|---|---|---|
| Stateful orchestration | A LangGraph graph holds the match and picks the next step with conditional routing | `graph.py` |
| Human in the loop | The graph pauses for the player and resumes with their answer | `graph.py` |
| Evaluator-optimizer loop | One call writes a question, others check it, and a rejected one is rewritten with feedback | `questions.py` |
| Independent checking | The fact checker sees one sentence at a time, without knowing if it is meant to be true | `checker.py` |
| LLM as a judge | A model judges the player's reason, and another call judges if a lie is fair | `judge.py`, `reviewer.py` |
| Structured outputs | Replies follow a JSON schema, or are a choice from a fixed list with probabilities | `writer.py`, `judge.py` |
| Parallel calls | Questions are written side by side, and each one's checks run at the same time | `questions.py` |
| Fallbacks | Saved questions and rounds step in if a model is slow or fails | `questions.py`, `rounds.py` |
| Guardrails | Typed topics are screened, and what players say is treated as text to judge, never as instructions | `topics.py`, `judge.py` |
| Evals on golden datasets | Labelled cases catch a change that makes the AI worse | `check.py`, `evals/` |
| Human feedback loop | Lies that players call unfair become test cases once a person confirms them | `evals/unfair.py` |
| Observability | Every step, prompt, reply and cost can be traced | `tracing.py`, `usage.py` |
| Cost control | Voice clips are reused, and visits and daily spending are capped online | `voice.py`, `limits.py` |

#### Files

| File | Job |
|---|---|
| `graph.py` | Game flow |
| `config.py` | Settings: rounds, statements per round, where questions come from |
| `game.py` | Scoring and win rules |
| `topics.py` | Topic cards, and the safety check for typed topics (Sarvam 105B) |
| `questions.py` | Writes and checks questions in the background |
| `writer.py` | Prompts for subjects, truths and myths (DeepSeek V4.1 Flash) |
| `checker.py` | DeepSeek checks each sentence alone, without seeing which label it has |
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
| `static/share.js` | The "Share this game" menu and its message |
| `static/samples.js` | The 20 statements under "Try a sample" |
| `server.py` | FastAPI server |
| `static/index.html`, `static/style.css` | Game screen, and Professor Fib the fox |

### Optional: LangSmith

To see every graph step, prompt and reply in [LangSmith](https://smith.langchain.com), add these to `.env`. To trace the live site, add them on the host's settings page instead. What players say is sent too, as text. Accounts outside the US region also need `LANGSMITH_ENDPOINT`.

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_key_here
```

### Check a change

Run `python check.py` after every change.

1. It runs the code tests, which are free. They also run on GitHub on every push.
2. It runs the AI tests for the files that changed since they last passed, with real Sarvam calls. All of them together cost about ₹2.
3. It compares each answer with the accepted run in `evals/baseline.json`. One worse answer in a group is a warning, and more is a failure. Letting an unsafe topic through always fails.

The latest results are under [How well it works](#how-well-it-works).

Players can press "That was unfair" on any lie when a match ends, and say why. `python -m evals.unfair` lists those from LangSmith. You decide who is right, and each one becomes a test case for the reviewer.

Every run is added to `evals/history.jsonl` with its scores and cost. Use `--all` to run every AI test, and `--accept` to keep a change that lowers a score on purpose.

### Put it online

`render.yaml` sets the game up on [Render](https://render.com)'s free plan. In Render, choose New, then Blueprint, pick this repository, and paste your `SARVAM_API_KEY` when asked. The LangSmith key is optional.

Every match spends the owner's Sarvam credit, so three limits apply online, all set in `config.py`: 15 matches a day per visitor, no new matches after ₹50 in a day, and no paid calls at all after ₹60. One match can also send at most 60 recordings. The free plan forgets these counts when it restarts, so keep only a small Sarvam balance too.
