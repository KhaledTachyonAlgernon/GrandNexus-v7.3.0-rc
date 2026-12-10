#!/usr/bin/env python
"""
Sandbox trial of retroactive correction on the LLM reader (logbook 154), Khaled's example: Ann lived in Lyon, then moved
to Marseille. Three trials from the same history, each in a fresh memory, sentences told one by one:
  A  "Ann no longer lives in Lyon."         Lyon must stay a former residence (no retraction)
  B  "Actually, Ann never lived in Lyon."   the told statement it denies is identified and retracted, the journal keeps
                                            the statement and the correction, Marseille is still justified as current
  C  ambiguity: Ann moved back to Lyon in a third session, then "Actually, Ann never lived in Lyon.": two told texts
     hold the statement, so nothing changes and GrandNexus asks which one (the candidates are printed)
After each trial: "Where does Ann live?" and "Where did Ann live before?" (canonical open questions, 0 call) with their
sources, and the journal. Sandbox only: sentences written by Khaled and Claude, no test item, no claim.

  python -W ignore tools/correction_trial.py --dry-run     # the script, the number of calls, the estimated cost
  python -W ignore tools/correction_trial.py --fake        # canned readings, 0 call (what the code does with them)
  PowerShell: $env:ANTHROPIC_API_KEY = $env:GRANDNEXUS_API_KEY; python -W ignore tools/correction_trial.py; Remove-Item Env:ANTHROPIC_API_KEY
"""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

HISTORY = [("tell", "Ann lives in Lyon."), ("session", None), ("tell", "Ann lives in Marseille.")]
TRIALS = {
    "A": HISTORY + [("tell", "Ann no longer lives in Lyon.")],
    "B": HISTORY + [("tell", "Actually, Ann never lived in Lyon.")],
    "C": HISTORY + [("session", None), ("tell", "Ann lives in Lyon."), ("tell", "Actually, Ann never lived in Lyon.")],
}
QUESTIONS = ["Where does Ann live?", "Where did Ann live before?"]
CANNED = {"Ann lives in Lyon.": 'lives_in(ann, lyon). @ "Ann lives in Lyon"',
          "Ann lives in Marseille.": 'lives_in(ann, marseille). @ "Ann lives in Marseille"',
          "Ann no longer lives in Lyon.": 'not lives_in(ann, lyon). @ "Ann no longer lives in Lyon"',
          "Actually, Ann never lived in Lyon.": 'not lives_in(ann, lyon). @ "Ann never lived in Lyon"'}
USD_READ = 0.0076                        # per reading, standard rate, claude-sonnet-5-5 (as tools/reader_compare.py)


def counts() -> dict:
    n = sum(k == "tell" for t in TRIALS.values() for k, _ in t)
    return {"readings": n, "calls_max": n, "calls_worst": 2 * n, "usd": round(1.15 * n * USD_READ, 2),
            "usd_worst": round(2.3 * n * USD_READ, 2)}


def run_trial(name: str, client) -> dict:
    import reader_compare as RC
    gn, tr = RC.boot_reader("translator", client)
    lm = gn.core_modules["living_memory"]
    lm.corrections = True
    print(f"\nTRIAL {name}")
    for k, t in TRIALS[name]:
        if k == "session":
            print(f"  session {gn.new_session()}")
            continue
        n = gn.tell(t)
        last = lm.journal[-1]
        if lm.pending_correction:
            read = lm.pending_correction["program"].strip().splitlines()
        else:
            read = last[2].strip().splitlines() if last[0] == "program" else ["(failed reading)"]
        print(f"  TELL {t}  -> {n} stored; read {read}")
        if lm.pending_correction:
            pc = lm.pending_correction
            print("    AMBIGUOUS, nothing changed; which told statement is wrong?")
            for i, c in enumerate(pc["candidates"]):
                print(f"      [{i}] session {c['session']}: {c['sentence']}  ({', '.join(c['statements'])})")
        elif lm.last_correction and lm.last_correction["text"] == t:
            for r in lm.last_correction["retracted"]:
                print(f"    RETRACTED from session {r['session']}: {r['sentence']}  ({', '.join(r['statements'])})")
    out = {"pending": bool(lm.pending_correction), "answers": {}}
    for q in QUESTIONS:
        d = gn.ask(q, detail=True)
        out["answers"][q] = d["answer"]
        cites = "; ".join(f"{e['value']} <- " + " + ".join(f"s{u['session']}: {u['sentence']}" for u in e["support"])
                          for e in d["answers"])
        print(f"  ASK {q} -> {d['answer'] or 'I dont know'}" + (f"  [{cites}]" if cites else ""))
    done, part = lm.retracted(), lm.retracted_statements()
    print("  JOURNAL")
    ses, fixes = -1, {e[1] for e in lm.journal if e[0] == "retract"}
    for j, e in enumerate(lm.journal):
        if e[0] == "session":
            ses += 1
        elif e[0] == "program" and e[1] in fixes:
            continue                                  # shown on its CORRECTION line
        elif e[0] == "program":
            mark = f"   [RETRACTED: {', '.join(part.get(j, ['all']))}]" if j in done else ""
            print(f"    s{ses}: {e[1]}{mark}")
        elif e[0] == "retract":
            print(f"    s{ses}: CORRECTION: {e[1]}  (retracts {', '.join(e[3]) if len(e) > 3 else 'the whole text'}; stored as told)")
    out["calls"] = len(tr.receipts)
    import living_world as LW
    out["usd"] = (LW.cost_of(tr, tr.model) or {}).get("usd", 0.0)
    return out


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fake", action="store_true", help="canned readings, 0 call")
    a = ap.parse_args(argv)
    c = counts()
    print(f"3 trials, {c['readings']} sentences told one by one; LLM reader: at most {c['calls_max']} calls "
          f"({c['calls_worst']} if every reading needs its corrective round), estimated ${c['usd']} (worst ${c['usd_worst']}); "
          "the questions are canonical (0 call)")
    if a.dry_run:
        for name, steps in TRIALS.items():
            print(f"  {name}: " + " | ".join(t or "session" for _k, t in steps))
        return c
    logging.disable(logging.CRITICAL)
    from grandnexus.llm_interface.translator_v5 import FakeClient
    res = {}
    for name in TRIALS:
        if a.fake:
            cl = FakeClient([CANNED[t] for k, t in TRIALS[name] if k == "tell"])
        else:
            if client is None:
                from grandnexus.llm_interface.translator_v5 import _default_client
                client = _default_client()
            cl = client
        res[name] = run_trial(name, cl)
    print(f"\ncalls: {sum(r['calls'] for r in res.values())}" + ("" if a.fake else
          f" (real LLM reader), cost ${round(sum(r['usd'] or 0 for r in res.values()), 4)}"))
    return res


if __name__ == "__main__":
    main()
