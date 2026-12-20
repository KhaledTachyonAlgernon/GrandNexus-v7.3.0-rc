"""Run a private, one-question clarification comparison. Standard library only.

    python evaluate_clarification.py --cases INPUT --key KEY --out SUMMARY -- python -B DRIVER.py

INPUT is an array of 04-style items. KEY is an array of objects with id,
reference_body (signed literals), and spans, each containing start, end and
answer (one signed literal, "context" or "?"). Offsets are Unicode code points,
half-open, relative to source. Only public item fields go to the subprocess.
The child receives a line {"item": ..., "policy": "targeted" or "first"}.
Its reply has before, query (null or {start,end,text}), after. If it asks, it
gets one {"answer": ...} and returns after. No item or row is printed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
from collections import Counter

FIELDS = {"id", "source", "quote", "lex", "body", "head", "facts"}
POLICIES = ("targeted", "first")
VERDICTS = {"yes", "no", "unknown", "contradictory"}
SIGNED = re.compile(r"!?[a-z][a-z0-9_]*\Z")


class Invalid(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def read(path):
    data = path.read_bytes()
    return json.loads(data.decode("utf-8-sig")), hashlib.sha256(data).hexdigest()


def truth(body, target, facts):
    # Independent classical semantics for one rule with a signed conjunction.
    require(body and all(SIGNED.fullmatch(v) for v in [*body, target, *facts]), "invalid literal")
    names = sorted({v.lstrip("!") for v in [*body, target, *facts]})
    require(len(names) <= 12 and not target.startswith("!"), "unsupported signature")
    index = {name: 1 << i for i, name in enumerate(names)}
    outcomes = set()
    for assignment in range(1 << len(names)):
        def holds(v):
            return bool(assignment & index[v.lstrip("!")]) != v.startswith("!")
        if all(map(holds, facts)) and (not all(map(holds, body)) or holds(target)):
            outcomes.add(holds(target))
    if not outcomes:
        return "contradictory"
    return "unknown" if len(outcomes) == 2 else ("yes" if True in outcomes else "no")


def validate(items, keys):
    require(isinstance(items, list) and len(items) == len(keys) > 0, "sizes")
    by_id = {k["id"]: k for k in keys}
    require(len(by_id) == len(keys) and set(by_id) == {i["id"] for i in items}, "IDs")
    gold = {}
    for item in items:
        require(set(item) == FIELDS and item["quote"] and item["source"].count(item["quote"]) == 1, "item")
        key = by_id[item["id"]]
        last = -1
        for s in sorted(key["spans"], key=lambda a: a["start"]):
            require(last <= s["start"] < s["end"] <= len(item["source"]), "overlapping or invalid spans")
            last = s["end"]
            a = s["answer"]
            require(a in ("?", "context") or SIGNED.fullmatch(a) and a in key["reference_body"], "answer")
        before = truth(item["body"], item["head"], item["facts"])
        expected = truth(key["reference_body"], item["head"], item["facts"])
        gold[item["id"]] = (before, expected, key["spans"])
    return gold


def reply(source, spans, q):
    """Do not resolve ambiguous, partial, off-source or oversized pointers."""
    if not isinstance(q, dict):
        return "?", "malformed"
    a, b = q.get("start"), q.get("end")
    if (type(a) is not int or type(b) is not int or not 0 <= a < b <= len(source)
            or source[a:b] != q.get("text") or not 1 <= len(source[a:b].split()) <= 8):
        return "?", "malformed"
    touched = [s for s in spans if a < s["end"] and s["start"] < b]
    if len(touched) != 1 or a > touched[0]["start"] or b < touched[0]["end"]:
        return "?", "not_localized"
    token = touched[0]["answer"]
    return token, ("uncertain" if token == "?" else "context" if token == "context" else "literal")


class Driver:
    def __init__(self, cmd):
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","HOME","USERPROFILE",
                                "LOCALAPPDATA","APPDATA","COMSPEC","PATHEXT","VIRTUAL_ENV"}}
        env.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env, text=True, encoding="utf-8")
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def send(self, message):
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        line = self.lines.get(timeout=15)
        require(line is not None, "driver stopped early")
        row = json.loads(line)
        require(isinstance(row, dict), "driver schema")
        return row

    def close(self, completed):
        try:
            if completed:
                self.proc.stdin.close()
                require(self.proc.wait(timeout=10) == 0, "driver exit")
                require(self.lines.get(timeout=5) is None, "extra reply")
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()


def metrics(rows):
    counts = dict.fromkeys(("correct", "asserted_errors", "wrong_conflicts", "unsupported_yes",
                            "review", "unknown", "gains", "losses", "questions",
                            "asked_on_correct", "questions_without_accuracy_gain", "unanswered",
                            "unsupported_yes_no_longer_asserted", "corrected_unsupported_yes", "unsupported_yes_sent_to_review"), 0)
    kinds, transitions = Counter(), Counter()
    for base, gold, result, kind in rows:
        hit = result == gold
        gain = hit and base != gold
        counts["correct"] += hit
        counts["asserted_errors"] += not hit and result in ("yes", "no")
        counts["wrong_conflicts"] += not hit and result == "contradictory"
        counts["unsupported_yes"] += not hit and result == "yes"
        counts["review"] += result == "review"
        counts["unknown"] += result == "unknown"
        counts["gains"] += gain
        counts["losses"] += not hit and base == gold
        if base == "yes" and base != gold:
            counts["unsupported_yes_no_longer_asserted"] += result != "yes"
            counts["corrected_unsupported_yes"] += hit
            counts["unsupported_yes_sent_to_review"] += result == "review"
        transitions[base + "->" + result] += 1
        if kind is not None:
            kinds[kind] += 1
            counts["questions"] += 1
            counts["asked_on_correct"] += base == gold
            counts["questions_without_accuracy_gain"] += not gain
            counts["unanswered"] += kind in ("uncertain", "malformed", "not_localized")
    counts["reply_kinds"] = dict(kinds)
    counts["transitions"] = dict(transitions)
    return counts


def run(items, keys, command):
    gold = validate(items, keys)
    rows = {k: [] for k in ("before", *POLICIES)}
    for item in items:
        b, y, _ = gold[item["id"]]
        rows["before"].append((b, y, b, None))
    for policy in POLICIES:
        app = Driver(command)
        done = False
        try:
            for item in items:
                b, y, spans = gold[item["id"]]
                r = app.send({"item": item, "policy": policy})
                require(r.get("before") == b and "query" in r, "initial verdict or schema mismatch")
                kind = None
                if r["query"] is not None:
                    answer, kind = reply(item["source"], spans, r["query"])
                    r = app.send({"answer": answer})
                    require(r.get("query") is None and "error" not in r, "invalid response or second question")
                result = r.get("after")
                require(result in VERDICTS | {"review"}, "invalid final verdict")
                rows[policy].append((b, y, result, kind))
            done = True
        finally:
            app.close(done)
    # Same trigger, withhold the answer. Preserve unqueried results exactly.
    rows["unknown_on_query"] = [(b, y, "unknown" if kind else z, None)
                                for b, y, z, kind in rows["targeted"]]
    scores = {k: metrics(v) for k, v in rows.items()}
    paired = {}
    for method in ("first", "unknown_on_query"):
        tally = Counter()
        for a, b in zip(rows["targeted"], rows[method]):
            x, y = a[1] == a[2], b[1] == b[2]
            tally["tie" if x == y else "targeted_only" if x else "other_only"] += 1
        paired[method] = dict(tally)
    return {"n": len(items), "max_questions_per_case": 1, "results": scores,
            "paired_correctness": paired}


def main():
    parser = argparse.ArgumentParser(description="Aggregate a single private clarification comparison.")
    for arg in ("cases", "key", "out"):
        parser.add_argument("--"+arg, required=True, type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    require(cmd and not args.out.exists(), "missing driver or existing output")
    items, a = read(args.cases)
    keys, b = read(args.key)
    result = run(items, keys, cmd)
    result["input_sha256"], result["key_sha256"] = a, b
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps({k: {m:v[m] for m in ("correct","asserted_errors","questions","review")}
                      for k,v in result["results"].items()}))


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        sys.exit("STOP: "+str(exc))
    except Exception as exc:
        sys.exit("STOP: "+type(exc).__name__+" (private details withheld)")
