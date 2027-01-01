#!/usr/bin/env python
"""
Logbook 366: retract(text, telling=position) withdraws ONE telling of a sentence told several times. The memory must then
answer as one told only the tellings that still stand. Offline, 0 API call, a scripted translator (test 354's).

  python -W ignore tests_lab/test_retract_telling_366.py [SEED N]        # default: seed 7, 300 random stories per reader
"""
import pathlib
import random
import sys
import tempfile
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests_lab"), str(ROOT / "tools")]

from grandnexus.cognition.living import LivingMemory          # noqa: E402
from conclusion_registry import Registry                      # noqa: E402
from test_retract_354 import SETTINGS, Scripted               # noqa: E402

OK = []
PILOT, NOT, NEVER = "Nora is a pilot.", "Nora is not a pilot.", "Nora was never a pilot."
LYON, RIGA = "Nora lives in Lyon.", "Nora lives in Riga."
POOLS = {"grammar": [PILOT, NOT, "Every pilot is calm.", "Nora is a singer.", LYON, RIGA],
         "translator": [PILOT, NEVER, "Every pilot is calm.", "Nora is a singer.", "Nora is a pilot and singer."]}
ASKED = ["Is Nora a pilot?", "Is Nora a singer?", "Is Nora calm?", "Does Nora live in Lyon?", "Does Nora live in Riga?"]


def check(name, good, info=""):
    OK.append(bool(good))
    print(f"{'PASS' if good else 'FAIL'}  {name}  {info}")


def memory(reader, setting, told=()):
    """told: (session, text). Returns the memory and whether a correction waited for the person's choice."""
    lm = LivingMemory(reader=reader, translator=Scripted() if reader == "translator" else None)
    lm.corrections, lm.premise_selection, lm.premise_rebuild = reader == "translator", *setting
    pending = False
    for s, t in told:
        lm.tell(t, session=s)
        pending = pending or lm.pending_correction is not None
    return lm, pending


def reload(lm, reader, setting):
    with tempfile.TemporaryDirectory() as d:
        f = lm.save(pathlib.Path(d) / "m.json")
        out, _ = memory(reader, setting)
        out.load(f)
    return out


def answers(lm):
    return [lm.ask(q) for q in ASKED]


def main(seed=7, n=300):
    for reader in POOLS:
        for s in SETTINGS:
            lm, _ = memory(reader, s, [(0, PILOT), (1, PILOT)])
            a, b = (x["journal"] for x in lm.sources)
            got = [lm.ask(ASKED[0]), lm.retract(PILOT, telling=a), lm.ask(ASKED[0]), reload(lm, reader, s).ask(ASKED[0]),
                   lm.retract(PILOT, telling=a), lm.retract(PILOT, telling=b), lm.ask(ASKED[0])]
            check(f"two sources, same words, one withdrawn then the other ({reader}, {s})",
                  got == ["yes", 1, "yes", "yes", 0, 1, "unknown"], got)
    lm, _ = memory("grammar", SETTINGS[0], [(0, PILOT), (1, NOT), (2, NOT)])
    lm.retract(NOT, telling=lm.sources[1]["journal"])
    check("a denial told twice, one withdrawn", lm.ask(ASKED[0]) == "contradictory")
    lm, _ = memory("grammar", SETTINGS[0], [(0, PILOT), (1, LYON), (2, PILOT)])
    before = list(lm.journal)
    check("a position that is not a telling of this text changes nothing",
          [lm.retract(PILOT, telling=p) for p in (0, lm.sources[1]["journal"], 99, -1)] == [0] * 4 and lm.journal == before)
    check("default unchanged: every telling", lm.retract(PILOT) == 2 and lm.ask(ASKED[0]) == "unknown")

    # the register of logbook 340-341 withdraws by occurrence id: same journal, same answer, step by step
    reg, lm, at, same = Registry(["Is Nora calm?"]), LivingMemory(), {}, []
    for op, key, text in [("tell", "rule", "Every pilot is calm."), ("tell", "log", PILOT), ("tell", "witness", PILOT),
                          ("retract", "log", PILOT), ("retract", "witness", PILOT)]:
        row, = reg.apply({"op": op, "id": key, "text": text} if op == "tell" else {"op": op, "id": key})
        if op == "tell":
            lm.tell(text)
            at[key] = lm.sources[-1]["journal"]
        else:
            lm.retract(text, telling=at[key])
        same.append(lm.journal == reg._state.memory.journal and lm.ask("Is Nora calm?") == row["answer"])
    check("same journal and answers as the register of 340-341", all(same) and len(same) == 5, same)

    r = random.Random(seed)
    for reader, pool in POOLS.items():
        out, bad = Counter(), []
        for _ in range(n):
            told = [(k // 2, r.choice(pool)) for k in range(r.randint(3, 8))]
            s = r.choice(SETTINGS)
            lm, pending = memory(reader, s, told)
            live = list(zip([x["journal"] for x in lm.sources], told))       # every telling has one source, in order
            for _step in range(2):
                if pending or len(live) != len(told) - _step:                # a choice was asked: not comparable
                    out["choice_pending"] += 1
                    break
                pos, (_s, text) = gone = r.choice(live)
                out["repeated"] += sum(t == text for _p, (_q, t) in live) > 1
                live.remove(gone)
                ref, pending = memory(reader, s, [t for _p, t in live])
                if pending:
                    out["choice_pending"] += 1
                    break
                k = lm.retract(text, telling=pos)
                out["compared"] += 1
                if k != 1 or answers(lm) != answers(ref) or answers(reload(lm, reader, s)) != answers(ref):
                    bad.append((told, pos, text, s, answers(lm), answers(ref)))
        check(f"random stories ({reader}): as if that telling had never been made",
              not bad and out["compared"] > n // 2 and out["repeated"] > n // 6, dict(out, different=len(bad)))
        for b in sorted(bad, key=lambda b: len(b[0]))[:3]:
            print("   ", b)
    print(f"{'PASS' if all(OK) else 'FAIL'}: {sum(OK)}/{len(OK)}")
    return 0 if all(OK) else 1


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in sys.argv[1:])))
