#!/usr/bin/env python
"""
Logbook 354: retract() with the translator reader. Retracting a told text must leave the memory as if that text had
never been told, a retroactive correction (logbook 154) included. Offline, 0 API call, a scripted translator.

  python -W ignore tests_lab/test_retract_354.py [SEED N]        # default: seed 7, 400 random stories
"""
import pathlib
import random
import sys
import tempfile
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from grandnexus.cognition.living import LivingMemory          # noqa: E402
from grandnexus.nexus_logic import parse                      # noqa: E402

OK = []


def check(name, good, info=""):
    OK.append(bool(good))
    print(f"{'PASS' if good else 'FAIL'}  {name}  {info}")


class Scripted:
    """The programs a translator would write for three sentence forms, anchored on the text."""
    require_anchor, corrective_rounds = True, 0

    def translate(self, text, _query, _block):
        out = []
        for s in text.rstrip(".").split(". "):
            w = s.split()
            who = w[0].lower()
            if w[1:3] == ["was", "never"]:
                out.append(f'not {w[-1]}({who}). @ "{s}"')
            elif w[1] == "is":
                out += [f'{x}({who}). @ "{s}"' for x in w[2:] if x not in ("a", "and")]
            else:                                              # Every pilot is calm
                out.append(f'{w[1]}(X) => {w[-1]}(X). @ "{s}"')
        p = "\n".join(out)
        return {"program": p, "parsed": parse(p, source_text=text, require_anchor=True)}


SETTINGS = [(False, "per_write"), (True, "per_write"), (True, "grouped")]


def memory(texts, selection=False, mode="per_write"):
    lm = LivingMemory(translator=Scripted(), reader="translator")
    lm.corrections, lm.premise_selection, lm.premise_rebuild = True, selection, mode
    pending = False
    for k, t in enumerate(texts):
        lm.tell(t, session=k // 3)
        pending = pending or lm.pending_correction is not None
    return lm, pending


def answers(lm):
    return {(p, q): lm.ask(f"Is {p} a {q}?") for p in ("Nora", "Omar") for q in ("pilot", "singer", "calm")}


def reload(lm, *setting):
    with tempfile.TemporaryDirectory() as d:
        f = lm.save(pathlib.Path(d) / "m.json")
        out, _ = memory([], *setting)
        out.load(f)
    return out


def main(seed=7, n=400):
    pilot, never = "Nora is a pilot.", "Nora was never a pilot."
    for s in SETTINGS:
        lm, _ = memory([pilot, never], *s)
        before = lm.ask("Is Nora a pilot?")
        r = lm.retract(never)
        check(f"Codex P's case {s}", (before, r, lm.ask("Is Nora a pilot?"), lm.retract(never)) == ("no", 1, "yes", 0)
              and reload(lm, *s).ask("Is Nora a pilot?") == "yes" and lm.retracted_statements() == {})
    lm, _ = memory([pilot, "Omar is a singer."])
    lm.tell(pilot)
    lm.tell(never)                                              # two tellings: the person chooses, then changes their mind
    check("ambiguous correction waits", lm.pending_correction is not None)
    lm.resolve_correction(0)
    lm.retract(never)
    check("chosen correction withdrawn", lm.ask("Is Nora a pilot?") == "yes" and lm.retracted_statements() == {})
    lm, _ = memory(["Nora is a pilot and singer.", never])
    lm.retract("nora is a pilot and singer")
    check("first text withdrawn, correction kept", answers(lm)[("Nora", "singer")] == "unknown"
          and answers(lm)[("Nora", "pilot")] == "no" and lm._told_lines()[0][2] == never)
    lm.retract(never)
    check("then the correction", set(answers(lm).values()) == {"unknown"} and lm._told_lines() == [])

    r, out, bad = random.Random(seed), Counter(), []
    pool = ["Nora is a pilot.", "Nora is a singer.", "Nora is a pilot and singer.", "Omar is a pilot.", "Every pilot is calm.",
            never, "Nora was never a singer.", "Omar was never a pilot.", "Nora was never a calm.", "Nora is a calm.",
            "Nora was never really a pilot."]
    for _ in range(n):
        texts = [r.choice(pool) for _ in range(r.randint(2, 7))]
        s = r.choice(SETTINGS)
        lm, pending = memory(texts, *s)
        for gone in r.sample(sorted(set(texts)), min(2, len(set(texts)))):       # one text withdrawn, then another
            texts = [t for t in texts if t != gone]
            ref, p2 = memory(texts, *s)
            pending = pending or p2
            if pending:                                         # a choice was asked in one of the two stories: not comparable
                out["choice_pending"] += 1
                break
            lm.retract(gone)
            out["compared"] += 1
            if answers(lm) != answers(ref) or answers(reload(lm, *s)) != answers(ref):
                out["different"] += 1
                bad.append((texts, gone, {k: (v, answers(ref)[k]) for k, v in answers(lm).items() if v != answers(ref)[k]}))
    check("random stories: as if never told", out["different"] == 0 and out["compared"] > n // 4, dict(out))
    for b in sorted(bad, key=lambda b: len(b[0]))[:3]:
        print("   ", b)
    print(f"{'PASS' if all(OK) else 'FAIL'}: {sum(OK)}/{len(OK)}")
    return 0 if all(OK) else 1


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:3])))
