#!/usr/bin/env python
"""
Logbook 366: retract(text, telling=position) withdraws ONE telling of a sentence told several times. The memory must then
answer as one told only the tellings that still stand. Logbook 367: so must every cancellation made by a retroactive
correction, the choices already made being kept. Offline, 0 API call, scripted translators.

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
from grandnexus.nexus_logic import parse                      # noqa: E402
from conclusion_registry import Registry                      # noqa: E402
from test_retract_354 import SETTINGS, Scripted               # noqa: E402

OK = []
PILOT, NOT, NEVER = "Nora is a pilot.", "Nora is not a pilot.", "Nora was never a pilot."
LYON, RIGA = "Nora lives in Lyon.", "Nora lives in Riga."
POOLS = {"grammar": [PILOT, NOT, "Every pilot is calm.", "Nora is a singer.", LYON, RIGA],
         "translator": [PILOT, NEVER, "Every pilot is calm.", "Nora is a singer.", "Nora is a pilot and singer."]}
BOTH = "Nora is a pilot and singer."
STORY = [PILOT, PILOT, BOTH, "Nora is a singer.", NEVER, NEVER, "Nora was never really a pilot.", "Nora was never a singer.",
         "Every pilot is calm.", "Nora is a calm.", "Nora was never a calm.", LYON, RIGA, "Nora never lived in Lyon.", "(unreadable)"]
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


class Wider(Scripted):
    """Residence, its retroactive denial, and a reading that fails."""
    def translate(self, text, query, block):
        w = text.rstrip(".").split()
        if text == "(unreadable)":
            raise RuntimeError("no reading")
        if w[-2] != "in":
            return super().translate(text, query, block)
        p = f'{"not " if "never" in w else ""}lives_in({w[0].lower()}, {w[-1].lower()}). @ "{text.rstrip(".")}"'
        return {"program": p, "parsed": parse(p, source_text=text, require_anchor=True)}


def story(setting, told, chosen, r=None):
    """Tell (id, session, text) in order, answering the choices: the source `chosen` names for that correction while it is a
    candidate, else one drawn with r (None: the person cancels, the correction is not stored). Without r the correction is
    stored as an ordinary negation: nobody is there to choose. Returns the memory, journal position -> id, and the sources
    each correction cancelled."""
    lm, _ = memory("translator", setting)
    lm.translator = Wider()
    at, made = {}, {}
    for tid, ses, text in told:
        before = lm.retracted_statements()
        lm.tell(text, session=ses)
        pc = lm.pending_correction
        if pc:
            cands = [c["journal"] for c in pc["candidates"]]
            pick = next((k for k, j in enumerate(cands) if at[j] in chosen.get(tid, ())), None)
            if pick is None and r is None:
                lm.pending_correction = None
                lm._store_program(text, pc["program"], parse(pc["program"], source_text=text, require_anchor=True))
            else:
                pick = r.choice([None, *range(len(cands))]) if pick is None else pick
                lm.resolve_correction(pick)
                if pick is None:
                    continue
        if text != "(unreadable)":
            at[lm.sources[-1]["journal"]] = tid
        made[tid] = {at[j] for j, ls in lm.retracted_statements().items() if ls != before.get(j)}
    return lm, at, made


def chosen_stories(seed, n):
    """Random stories with corrections, choices, withdrawals in sequence, reloads, and withdrawals by text in between."""
    r, out, bad = random.Random(seed), Counter(), []
    for _ in range(n):
        s = r.choice(SETTINGS)
        told = [(k, k // 2, r.choice(STORY)) for k in range(r.randint(4, 9))]
        lm, at, made = story(s, told, {}, r)
        live = [t for t in told if t[0] in at.values() or t[2] == "(unreadable)"]
        out["choices"] += any(len(e) == 4 for e in lm.journal if e[0] == "retract")
        trace = []
        for _step in range(4):
            stand = [(j, t) for j, i in at.items() for t in live if t[0] == i]
            if not stand:
                break
            if r.random() < .3:
                lm = reload(lm, "translator", s)
                lm.translator = Wider()
            pos, t = r.choice(stand)
            if r.random() < .2 and "never" not in t[2]:              # by text: every telling, as before 366
                lm.retract(t[2])
                live = [x for x in live if x[2] != t[2]]
                trace.append(("by text", t))
                out["by_text"] += 1
                continue
            out["correction" if "never" in t[2] else "source"] += 1
            k = lm.retract(t[2], telling=pos)
            live.remove(t)
            trace.append(t)
            ref, _at, made = story(s, live, made)
            if k != 1 or answers(lm) != answers(ref) or answers(reload(lm, "translator", s)) != answers(ref):
                bad.append((told, trace, made, s, answers(lm), answers(ref)))
                break
    return out, bad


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

    for s in SETTINGS:                                          # Codex P's case (logbook 367), then one positive source
        got = []
        for pick in (0, 1):
            for which in (2, 3):
                lm, _ = memory("translator", s, [(0, PILOT), (1, BOTH), (2, NEVER)])
                lm.resolve_correction(pick)
                lm.tell(NEVER, session=3)
                lm.retract(NEVER, telling=lm.sources[which]["journal"])
                got += [lm.ask(ASKED[0]), reload(lm, "translator", s).ask(ASKED[0])]
        check(f"a correction told twice over two sources, one withdrawn {s}", got == ["contradictory"] * 8, got)
        lm, _ = memory("translator", s, [(0, PILOT), (1, NEVER), (2, NEVER)])
        a, b = (x["journal"] for x in lm.sources[1:])
        got = [lm.retract(NEVER, telling=a), lm.ask(ASKED[0]), lm.retract(NEVER, telling=b), lm.ask(ASKED[0])]
        check(f"the same over one source, both withdrawn in turn {s}", got == [1, "no", 1, "yes"], got)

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
    out, bad = chosen_stories(seed, n)
    check("random stories with choices: as if that telling had never been made", not bad and out["correction"] > n // 3
          and out["source"] > n // 3, dict(out, different=len(bad)))
    for b in sorted(bad, key=lambda b: len(b[0]))[:3]:
        print("   ", b)
    print(f"{'PASS' if all(OK) else 'FAIL'}: {sum(OK)}/{len(OK)}")
    return 0 if all(OK) else 1


if __name__ == "__main__":
    sys.exit(main(*(int(x) for x in sys.argv[1:])))
