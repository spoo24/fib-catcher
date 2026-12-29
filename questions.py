"""Prepares checked questions in the background, so the player hardly waits.

Each question goes through its own small LangGraph graph: write -> check, and back to write
with feedback if it is rejected. The checker looks for wrong facts, and the reviewer for unfair lies. Many of these run side by side, and a round starts
as soon as enough of them are ready. The rest are kept for the next round.

Every good question also goes into a bank. If the bank has unplayed questions on the topic, the
first round uses those and starts at once. They also fill in when Sarvam is slow or busy.
"""

import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import checker
import reviewer
import rounds
import topics
import usage
import writer
from similar import is_repeat, same_subject

log = logging.getLogger("fibcatcher")

MAX_TRIES = 2       # times to write one question before giving up on its subject
# One question takes 3 DeepSeek calls, and Sarvam allows 50 a minute on the basic plan. The review
# uses Prism, which has its own limit of 120.
FIRST_BATCH = 6     # questions to start at once. More than needed, so slow ones do not matter.
NEXT_BATCH = 4      # started during a round, for the next one
PATIENCE = 5        # seconds to wait for new questions if the bank can fill in
NEW_SUBJECTS = 10   # asked for in each match on a topic card, so the cards never run out


class QuestionState(TypedDict, total=False):
    topic: str
    subject: str
    difficulty: int
    avoid: list
    question: dict
    verdicts: list   # what the checker said about the truth and the myth
    problem: str     # what the reviewer said about the myth: "fair", a problem, or "" if it failed
    tries: int


GOOD = ["true", "false"]


def write(state):
    feedback = ""
    if state.get("verdicts") and state["verdicts"] == GOOD:
        feedback = (f'A reviewer rejected your last try, with the myth "{state["question"]["myth"]}". '
                    f'{reviewer.ADVICE[state["problem"]]}')
    elif state.get("verdicts"):
        old, (truth, myth) = state["question"], state["verdicts"]
        feedback = (f'A fact checker rejected your last try. It called the truth "{old["truth"]}" '
                    f'{truth}, and the myth "{old["myth"]}" {myth}. '
                    "Use a different fact about the same subject, one you are surer of.")
    question = writer.write_question(
        state["topic"], state["subject"], state["difficulty"], state["avoid"], feedback)
    return {"question": question, "tries": state["tries"] + 1}


def check(state):
    # The checker sees each sentence alone, and is not told which one is meant to be true.
    question = state["question"]
    with ThreadPoolExecutor(1) as pool:  # at the same time, so it adds no waiting
        reviewing = pool.submit(copy_context().run, _review, state["topic"], question)
        verdicts = checker.check([question["truth"], question["myth"]])
        problem = reviewing.result()
    rounds.log_check(state["topic"], state["difficulty"], state["subject"], question, verdicts, problem)
    return {"verdicts": verdicts, "problem": problem}


def _review(topic, question):
    try:
        return reviewer.review(topic, question)
    except Exception as error:
        log.warning("  not reviewed: %r", error)
        return ""  # the facts are still checked, so it can be played, but it is not saved


def passed(state):
    return state["verdicts"] == GOOD and state["problem"] in (reviewer.FAIR, "")


def after_check(state):
    return END if passed(state) or state["tries"] >= MAX_TRIES else "write"


def build_graph():
    g = StateGraph(QuestionState)
    g.add_node("write", write)
    g.add_node("check", check)
    g.add_edge(START, "write")
    g.add_edge("write", "check")
    g.add_conditional_edges("check", after_check, ["write", END])
    return g.compile()


QUESTION_GRAPH = build_graph()


def in_background(function, *args):
    threading.Thread(target=function, args=args, daemon=True).start()


def make_question(topic, subject, difficulty, avoid):
    """Return a checked question, saved in the bank if it is fair, or None if none passed."""
    state = QUESTION_GRAPH.invoke({"topic": topic, "subject": subject, "difficulty": difficulty,
                                   "avoid": avoid, "tries": 0}, {"run_name": "write a question"})
    if not passed(state):
        return None
    question = {**state["question"], "subject": subject, "difficulty": difficulty}
    if state["problem"] == reviewer.FAIR:
        rounds.save_question(topic, question)
    return question


class Stock:
    """The questions of one match: some ready, some still being written."""

    def __init__(self, match_id, topic, subjects):
        self.match_id, self.topic = match_id, topic
        # Subjects from recent matches go last, so playing again gives new questions.
        recent = self.recent_subjects = rounds.recent_subjects(topic)
        self.played = {s for s in subjects if any(same_subject(s, old, topic) for old in recent)}
        self.subjects = self._fresh_first(subjects)
        self.ready = []
        self.truths = []   # every truth in this match, so none is repeated
        self.covered = []  # and every subject, as two wordings of one fact can look different
        self.working = 0
        self.changed = threading.Condition()

        self.recent = rounds.recent_facts(topic, 60)
        saved = rounds.bank(topic)
        self.known = [(q["subject"], q["truth"]) for q in saved]
        self.bank = random.sample(saved, len(saved))
        # Fresh ones have not been played lately, in any wording.
        self.fresh = {q["truth"] for q in saved if not is_repeat(q["truth"], self.recent)
                      and not any(same_subject(q["subject"], old, topic) for old in recent)}

    def _fresh_first(self, subjects):
        return sorted(random.sample(subjects, len(subjects)), key=lambda s: s in self.played)

    def begin(self, count, difficulty):
        """Get the first round going, from the bank if it has enough unplayed questions."""
        self._fill(count, difficulty, fresh_only=True)
        if len(self.ready) < count:
            self.start(FIRST_BATCH, difficulty)
            in_background(self._find_subjects)
        else:  # nobody is waiting, so the next round can use the new subjects too
            in_background(self._find_subjects, difficulty)

    def _find_subjects(self, difficulty=None):
        """Add new subjects to a topic card's own, then start on the next round if asked to."""
        if self.topic in topics.TOPICS:
            try:
                known = [*topics.TOPICS[self.topic]["subjects"], *self.recent_subjects,
                         *(subject for subject, _ in self.known)]
                with usage.for_match(self.match_id):
                    new = writer.name_subjects(
                        self.topic, list(dict.fromkeys(known)), NEW_SUBJECTS,
                        like=random.sample(topics.TOPICS[self.topic]["subjects"], 6))
                new = [s for s in new if not any(same_subject(s, old, self.topic) for old in known)]
                with self.changed:
                    self.subjects = self._fresh_first([*self.subjects, *new])
            except Exception as error:
                log.warning("  no new subjects: %r", error)  # the card's own will do
        if difficulty:
            self.start(NEXT_BATCH, difficulty)

    def _fill(self, count, difficulty, fresh_only=False):
        """Move questions from the bank to `ready` until it has `count`."""
        # Taken from the end: fresh ones first, then the closest level.
        self.bank.sort(key=lambda q: (q["truth"] in self.fresh,
                                      -abs(q["difficulty"] - difficulty)))
        while len(self.ready) < count and self.bank:
            if fresh_only and self.bank[-1]["truth"] not in self.fresh:
                return
            self._add(self.bank.pop())

    def _is_covered(self, subject):
        return any(same_subject(subject, other, self.topic) for other in self.covered)

    def _add(self, question):
        if not (is_repeat(question["truth"], self.truths)
                or self._is_covered(question["subject"])):
            self.truths.append(question["truth"])
            self.covered.append(question["subject"])
            self.ready.append(question)

    def start(self, count, difficulty):
        """Start writing up to `count` more questions, one per subject."""
        with self.changed:
            self.subjects = [s for s in self.subjects if not self._is_covered(s)]
            chosen, self.subjects = self.subjects[:count], self.subjects[count:]
            self.working += len(chosen)
        for subject in chosen:
            in_background(self._work, subject, difficulty)

    def _work(self, subject, difficulty):
        question = None
        try:
            avoid = [truth for other, truth in self.known
                     if same_subject(other, subject, self.topic)]
            with usage.for_match(self.match_id):
                question = make_question(self.topic, subject, difficulty, avoid)
        except Exception as error:
            log.warning("  no question about %s: %r", subject, error)
        with self.changed:
            self.working -= 1
            if question:
                self._add(question)
            self.changed.notify_all()

    def take(self, count, least, difficulty, seconds):
        """Return `count` questions as soon as they are ready.

        After a while the bank fills in. If it cannot, `least` questions will do. Otherwise [].
        """
        with self.changed:
            deadline = time.monotonic() + (min(PATIENCE, seconds) if self.bank else seconds)
            while len(self.ready) < count:
                missing = count - len(self.ready) - self.working
                if missing > 0 and self.subjects:
                    self.start(missing, difficulty)
                    continue
                left = deadline - time.monotonic()
                if not self.working or left <= 0:
                    break
                self.changed.wait(left)
            self._fill(count, difficulty)
            if len(self.ready) < least:
                return []
            self.ready.sort(key=lambda question: abs(question["difficulty"] - difficulty))
            taken, self.ready = self.ready[:count], self.ready[count:]
            return taken
