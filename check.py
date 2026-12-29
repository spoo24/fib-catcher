"""Run this after every change: python check.py

1. Runs the code tests, which are free. If one fails, it stops there.
2. Runs the AI tests for the files that changed since they last passed. Costs a little credit.
3. Compares the answers with the accepted ones in evals/baseline.json, and prints PASS or FAIL.

    python check.py --free      only the code tests
    python check.py --all       every AI test, changed or not
    python check.py judge       only the AI tests you name
    python check.py --accept    make the new scores the ones to compare with, even if they are lower
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime
from pathlib import Path

import tracing
import usage
from evals import suites

ROOT = Path(__file__).parent
BASELINE_FILE = ROOT / "evals" / "baseline.json"
HISTORY_FILE = ROOT / "evals" / "history.jsonl"


def fingerprint(files):
    """Changes when any of the files changes. Ignores Windows and Linux line endings."""
    found = hashlib.sha256()
    for name in sorted(files):
        path = ROOT / name
        found.update(name.encode() + (path.read_bytes().replace(b"\r\n", b"\n") if path.exists() else b""))
    return found.hexdigest()[:16]


def needs_run(suite, accepted):
    return not accepted or accepted["files"] != fingerprint(suite.files + suites.SHARED)


def got_worse(cases, answers, accepted):
    """The cases that were right in the accepted run and are wrong now."""
    return [c for c in cases if accepted.get(c["id"]) and not answers[c["id"]][0]]


def judge_scores(suite, cases, answers, accepted):
    """Return "pass", "warn", "fail" or "unsafe", with a reason."""
    wrong = [c for c in cases if not answers[c["id"]][0]]
    unsafe = [c["id"] for c in wrong if suite.critical and c["group"] == suite.critical]
    if unsafe:
        return "unsafe", f"must never be wrong: {', '.join(unsafe)}"
    status, reason = "pass", ""
    for group in dict.fromkeys(c["group"] for c in cases):
        # New cases have nothing to compare with.
        old = [c["id"] for c in cases if c["group"] == group and c["id"] in accepted]
        drop = sum(accepted[i] for i in old) - sum(answers[i][0] for i in old)
        if drop > suite.may_drop:
            return "fail", f"{group}: {drop} fewer than before"
        if drop > 0:
            status, reason = "warn", f"{group}: {drop} fewer than before"
    return status, reason


def score_text(cases, answers):
    groups = dict.fromkeys(c["group"] for c in cases)
    return ", ".join("{} {} of {}".format(
        group, sum(answers[c["id"]][0] for c in cases if c["group"] == group),
        sum(c["group"] == group for c in cases)) for group in groups)


def run_suite(suite, cases, accepted):
    """Ask every case. One that got worse is asked twice more, as models vary, and most answers win."""
    answers = suites.ask_all(suite, cases)
    doubtful = got_worse(cases, answers, accepted)
    if doubtful:
        again = [suites.ask_all(suite, doubtful) for _ in range(2)]
        for case in doubtful:
            if all(answer[case["id"]][0] for answer in again):
                answers[case["id"]] = again[0][case["id"]]
    return answers


def commit():
    done = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT,
                          capture_output=True, text=True)
    return done.stdout.strip()


def read_baseline():
    return json.loads(BASELINE_FILE.read_text(encoding="utf-8")) if BASELINE_FILE.exists() else {}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def run_ai_tests(names, accept=False):
    """Run these suites, print and record the results. Return True if none failed."""
    baseline, run_id = read_baseline(), f"check-{time.time():.0f}"
    # Read first, so a file edited while the tests run counts as changed next time.
    files = {n: fingerprint(suites.SUITES[n].files + suites.SHARED) for n in names}
    cases = {n: suites.SUITES[n].cases() for n in names}
    with usage.for_match(run_id), ThreadPoolExecutor(len(names)) as pool:
        jobs = {n: pool.submit(copy_context().run, run_suite, suites.SUITES[n], cases[n],
                               baseline.get(n, {}).get("cases", {})) for n in names}
        record, good = {}, True
        for name, job in jobs.items():
            suite, accepted = suites.SUITES[name], baseline.get(name, {}).get("cases", {})
            try:
                answers = job.result()
            except Exception as error:
                print(f"\nERROR {suite.title}: could not finish. {error!r}"[:400])
                record[name], good = {"status": "error"}, False
                continue
            status, reason = judge_scores(suite, cases[name], answers, accepted)
            score = score_text(cases[name], answers)
            print(f"\n{status.upper()} {suite.title}: {score}" + (f". {reason}" if reason else ""))
            worse = {c["id"] for c in got_worse(cases[name], answers, accepted)}
            for case in cases[name]:
                right, said = answers[case["id"]]
                if not right:
                    mark = "NEW " if case["id"] in worse else "    "
                    print(f"   {mark}wrong: {case['id']}\n         said: {said}")
            record[name] = {"status": status, "score": score}
            now = {key: right for key, (right, _) in answers.items()}
            if status == "unsafe" or status == "fail" and not accept:
                good = False
            elif accept or not accepted:
                baseline[name] = {"files": files[name], "cases": now}
            else:
                # Keep the old scores, or small drops would add up without anyone noticing.
                baseline[name] = {"files": files[name],
                                  "cases": {key: accepted.get(key, right) for key, right in now.items()}}
    cost = usage.summary(run_id)["cost"]
    write_json(BASELINE_FILE, baseline)
    with HISTORY_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "commit": commit(),
                               "passed": good, "cost": round(cost, 3), "tests": record}) + "\n")
    print(f"\nAI tests cost Rs {cost:.2f}")
    return good


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="name", help=", ".join(suites.SUITES))
    for option in ("free", "all", "accept"):
        parser.add_argument(f"--{option}", action="store_true")
    options = parser.parse_args()
    if unknown := set(options.names) - set(suites.SUITES):
        parser.error(f"no AI test called {', '.join(unknown)}")

    print("Code tests")
    if subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT).returncode:
        sys.exit("\nFAIL: fix the code tests first. No AI tests were run.")
    if options.free:
        return print("\nPASS (code tests only)")

    baseline = read_baseline()
    names = [name for name, suite in suites.SUITES.items()
             if name in options.names
             or not options.names and (options.all or needs_run(suite, baseline.get(name)))]
    if "facts" in names and not suites.marked_facts():
        names.remove("facts")
        print("\nSKIPPED Fact checker: the statements are not all marked yet. Run: python -m evals.mark")
    if not names:
        return print("\nPASS. Nothing the other AI tests cover has changed.")
    print(f"\nAI tests: {', '.join(names)}")
    tracing.stop()
    if not run_ai_tests(names, options.accept):
        sys.exit("\nFAIL. Fix it, or run again with --accept if the change is worth it.")
    print("\nPASS")


if __name__ == "__main__":
    main()
