#!/usr/bin/env python
"""
Blind dialogue trial: when does a follow-up question help? SANDBOX (logbook 165, Khaled's request 2026-12-10 21:08).
Offline, grammar reader, 0 API call, $0. No seed of the registry is used (seed 61 untouched): names, cities and the
order of the two situations are drawn by the operating system's random source, and written to the log.

Two short situations, in an order the user does not know. In each, GrandNexus already knows a residence; the user then
sends one message (proposed, editable). Before recording it, GrandNexus lists the readings of the message:
  "X lives in C."           with X known to live in O: a move (O becomes a former residence) OR a correction (O was a
                            mistake and is retracted)
  "X moved (from O) to C."  "X now lives in C."  "X no longer lives in O, X lives in C.": a move only
  "Actually, X lives in C." "In fact, X lives in C.": a correction only
It replays each reading on a fresh copy of the memory and asks the questions whose answer could change (Where does X
live? Where did X live before? Who lives in O? Who lives in C?). If the readings give different answers, it asks the user
(moved / mistake / pass); otherwise it records the message and answers directly. On "pass" it keeps both readings and
answers "I don't know (two readings)" wherever they disagree.
After each situation the user gives an opinion BEFORE any explanation; then GrandNexus shows its choice, the readings and
what the user's answer changed (or what let it answer directly), and what "never ask" and "always ask" would have done.

  PowerShell / bash:  python -W ignore tools/living_clarify.py
  test:               python -W ignore tools/living_clarify.py --script answers.txt --order 0
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
NAMES = ["Ann", "Dan", "Eve", "Hugo", "Lea", "Tom", "Max", "Zoe", "Ivan", "Nina", "Paul", "Rita"]
CITIES = ["Lyon", "Paris", "Lille", "Nice", "Rouen", "Dijon", "Brest", "Metz", "Caen", "Toulon"]
RATINGS = {"1": "the follow-up question helped me", "2": "it was superfluous",
           "3": "I would have liked it to ask me for a precision", "4": "no opinion",
           "5": "answering directly was right"}             # logbook 166: missing from the first run
MOVE_WORDS = {"moved", "move", "moves", "now", "longer", "anymore"}
FIX_WORDS = {"actually", "fact", "mistake", "wrong", "correction"}


def boot():
    from grandnexus.boot import boot as _boot
    logging.disable(logging.INFO)
    return _boot(log_level=logging.CRITICAL, llm="off", profile="living")


def parse(msg: str, known: dict):
    """(person, new city, readings) where readings is a subset of {"move", "mistake"}; None if not a residence message.
    known: person -> current city told."""
    low = msg.lower().strip()
    m = (re.search(r"\b([a-z]+) (?:has )?moved (?:from [a-z]+ )?to ([a-z]+)\b", low)
         or re.search(r"\b([a-z]+) (?:now |actually |really )?lives in ([a-z]+)\b", low)
         or re.search(r"\b([a-z]+) is (?:now )?in ([a-z]+)\b", low))
    if not m:
        return None
    p, c = m.group(1).capitalize(), m.group(2).capitalize()
    words = set(re.findall(r"[a-z]+", low))
    old = known.get(p)
    if not old or old == c:
        return p, c, {"move"}                     # nothing to replace: one reading
    if words & FIX_WORDS:
        return p, c, {"mistake"}
    if words & MOVE_WORDS:
        return p, c, {"move"}
    return p, c, {"move", "mistake"}


def render(gn, q: str) -> str:
    d = gn.ask(q, detail=True)
    if "open" in d:
        vals = sorted(e["value"] for e in d["answers"])
        return ", ".join(vals) if vals else "I don't know"
    return d["answer"]


class Copy:
    """A memory replayed from the context and one reading of the user's message."""

    def __init__(self, context: list, p: str, c: str, reading: str | None, old: str | None) -> None:
        self.gn = boot()
        self.gn.new_session()
        for f in context:
            self.gn.tell(f)
        if reading is not None:
            self.gn.new_session()
            self.gn.tell(f"{p} lives in {c}.")
            if reading == "mistake" and old:
                self.gn.core_modules["living_memory"].retract(f"{p} lives in {old}.")

    def ask(self, q: str) -> str:
        return render(self.gn, q)

    def close(self) -> None:
        self.gn.shutdown()


def probes(p: str, old: str | None, c: str) -> list:
    qs = [f"Where does {p} live?", f"Where did {p} live before?"]
    qs += [f"Who lives in {x}?" for x in ([old] if old else []) + [c]]
    return qs


def situations(rng: random.Random) -> list:
    names, cities = rng.sample(NAMES, 4), rng.sample(CITIES, 4)
    a_p, a_other, b_p, b_other = names
    a_old, a_new, b_old, b_new = cities
    return [
        {"id": "two_readings", "context": [f"{a_p} lives in {a_old}.", f"{a_other} lives in {a_old}.", f"{a_p} is a pilot."],
         "story": f"Earlier you told GrandNexus where {a_p} lives. Today you learn that {a_p} is in {a_new}.",
         "message": f"{a_p} lives in {a_new}.", "person": a_p, "old": a_old},
        {"id": "enough_information", "context": [f"{b_p} lives in {b_old}.", f"{b_other} lives in {b_old}.", f"{b_p} is a baker."],
         "story": f"Earlier you told GrandNexus where {b_p} lives. Today you learn that {b_p} is in {b_new}.",
         "message": f"{b_p} moved to {b_new}.", "person": b_p, "old": b_old},
    ]


def run_situation(k: int, s: dict, inp, out) -> dict:
    out(f"\n=== Situation {k} ===")
    out(s["story"])
    out("GrandNexus already knows (session 0):")
    for f in s["context"]:
        out(f"   {f}")
    out(f"Your message (press Enter to send it as is, or type your own): {s['message']}")
    typed = inp("> ").strip()
    msg = typed or s["message"]
    known = {s["person"]: s["old"]}
    parsed = parse(msg, known)
    rec = {"id": s["id"], "context": s["context"], "message": msg, "edited": bool(typed)}
    if not parsed:
        out("  GrandNexus: I read no residence in this message; I record nothing. (sandbox: residence messages only)")
        rec.update({"readings": [], "asked": False, "reply": None})
        p, c, readings = s["person"], None, set()
    else:
        p, c, readings = parsed
        rec["readings"] = sorted(readings)
    old = known.get(p)
    qs = probes(p, old, c) if c else []
    copies = {r: Copy(s["context"], p, c, r, old) for r in sorted(readings)}
    before_msg = Copy(s["context"], p, c or "", None, old)
    try:
        table = {r: {q: cp.ask(q) for q in qs} for r, cp in copies.items()}
        differ = [q for q in qs if len({table[r][q] for r in table}) > 1]
        rec["answers_by_reading"] = table
        rec["questions_that_differ"] = differ
        active = set(readings)
        if differ:
            rec["asked"] = True
            out(f"  GrandNexus: before I record it: did {p} move from {old} to {c}, or was \"{p} lives in {old}.\" a mistake?")
            out("  (answer: moved / mistake / pass)")
            while True:
                r = inp("> ").strip().lower()
                if r in ("moved", "move", "m", "1", "déménagé", "demenage", "déménagement"):
                    active, rec["reply"] = {"move"}, "moved"
                    break
                if r in ("mistake", "x", "2", "erreur", "wrong"):
                    active, rec["reply"] = {"mistake"}, "mistake"
                    break
                if r in ("pass", "passe", "p", "3"):
                    rec["reply"] = "pass"
                    break
                out("  (moved / mistake / pass)")
            if rec["reply"] == "pass":
                out(f"  GrandNexus: understood, I keep both readings: {p} lives in {c}; whether {old} was a former residence "
                    f"or a mistake stays open, and I will say so.")
            else:
                out(f"  GrandNexus: noted: {p} lives in {c}; " + (f"{old} becomes a former residence." if rec["reply"] == "moved"
                                                                    else f"\"{p} lives in {old}.\" is withdrawn as a mistake."))
        elif c:
            rec["asked"], rec["reply"] = False, None
            r0 = sorted(readings)[0]
            out(f"  GrandNexus: noted: {p} lives in {c}" + (f"; {old} becomes a former residence." if r0 == "move" and old
                                                            else f"; \"{p} lives in {old}.\" is withdrawn as a mistake." if old else "."))
        rec["kept_readings"] = sorted(active)
        out(f"Ask GrandNexus what you like (questions ending with '?'), e.g. {'  '.join(qs[:3]) if qs else 'Where does ' + p + ' live?'}")
        out("Type 'end' when you are done with this situation.")
        asked_free = []
        while True:
            q = inp("? ").strip()
            if q.lower() in ("end", "fin", "quit", ""):
                break
            if not q.endswith("?"):
                out("  (a question ends with '?'; 'end' to finish)")
                continue
            ans = {r: copies[r].ask(q) for r in active} if active else {"none": before_msg.ask(q)}
            vals = set(ans.values())
            a = vals.pop() if len(vals) == 1 else "I don't know: it depends on the reading (" + \
                "; ".join(f"{'moved' if r == 'move' else 'mistake'}: {v}" for r, v in sorted(ans.items())) + ")"
            out(f"  GrandNexus: {a}")
            asked_free.append([q, a])
        rec["free_questions"] = asked_free
        out("\nYour opinion, BEFORE any explanation:")
        for key, lab in RATINGS.items():
            out(f"   {key}  {lab}")
        while True:
            r = inp("> ").strip()
            if r in RATINGS:
                break
            out("  (1, 2, 3, 4 or 5)")
        rec["rating"] = RATINGS[r]
        rec["comment"] = inp("A comment (optional, Enter to skip): ").strip()
        out("\n--- What GrandNexus did and why ---")
        if not c:
            out("  Nothing was read.")
        elif len(readings) == 1:
            r0 = sorted(readings)[0]
            cue = sorted(set(re.findall(r"[a-z]+", msg.lower())) & (MOVE_WORDS | FIX_WORDS))
            out(f"  It answered directly: your message has one reading ({'a move' if r0 == 'move' else 'a correction'})"
                + (f", fixed by the word(s) {cue}." if cue else " (nothing earlier to replace)."))
            out("  What it then holds:")
            for q in qs:
                out(f"     {q:30s} {table[r0][q]}")
        else:
            out("  Your message had two readings, a move and a correction of an earlier mistake. It replayed both on copies of")
            out("  its memory; these answers differ, so your answer was worth asking for:")
            for q in differ:
                out(f"     {q:30s} if moved: {table['move'][q]:14s} if mistake: {table['mistake'][q]}")
            same = [q for q in qs if q not in differ]
            if same:
                out("  These were the same either way: " + "; ".join(f"{q} {table['move'][q]}" for q in same))
            if rec["reply"] == "pass":
                out("  You passed: both readings are kept, and the questions above answer \"I don't know\" until you say more.")
            else:
                out(f"  Your answer \"{rec['reply']}\" settled them: " + "; ".join(
                    f"{q} {table['move' if rec['reply'] == 'moved' else 'mistake'][q]}" for q in differ))
        if c:
            dflt = table.get("move") or next(iter(table.values()))
            out("  Controls: 'never ask' would have recorded a move by default ("
                + "; ".join(f"{q} {dflt[q]}" for q in differ or qs[:2]) + "); 'always ask' would have asked here too"
                + ("." if differ else ", about a reading your message already settles."))
    finally:
        for cp in copies.values():
            cp.close()
        before_msg.close()
    return rec


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--script", help="(tests) read the user's inputs from this file, one per line")
    ap.add_argument("--order", type=int, help="(tests) a fixed draw; default: the operating system's random source")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args(argv)
    lines = pathlib.Path(a.script).read_text(encoding="utf-8").splitlines() if a.script else None
    transcript = []

    def out(x: str) -> None:
        print(x)
        transcript.append(x)

    def inp(prompt: str) -> str:
        if lines is None:
            x = input(prompt)
        else:
            if not lines:
                raise SystemExit("STOP: the script ran out of inputs")
            x = lines.pop(0)
            print(prompt + x)
        transcript.append(prompt + x)
        return x

    rng = random.Random(a.order) if a.order is not None else random.SystemRandom()
    sits = situations(rng)
    rng.shuffle(sits)
    out("Blind dialogue trial (sandbox, offline, 0 API call). Two short situations, in a random order.")
    recs = [run_situation(k, s, inp, out) for k, s in enumerate(sits, 1)]
    log = {"logbook": 165, "order": [r["id"] for r in recs], "situations": recs,
           "stamp": datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S"), "transcript": transcript}
    if not a.no_save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"clarify_trial_{log['stamp']}.json"
        path.write_text(json.dumps(log, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"\nlog: {path.relative_to(ROOT)}")
    return log


if __name__ == "__main__":
    main()
