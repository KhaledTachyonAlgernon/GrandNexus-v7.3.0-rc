#!/usr/bin/env python
"""
Sandbox comparison of the two readers of the living profile on Khaled's own wordings (logbook 149): the grammar reader
(premise extractor, 0 call) and the LLM reader (translator v5, the F' configuration of logbook 120-126: ontology 3,
question note 2, repair 1). Each sentence is told alone, in the order of his dialogue, and each question is asked in the
same memory state for both readers; the script prints what each reader extracted (facts or program, logical goal) and
each verdict. Sandbox only: sentences written by Khaled and Claude, no test item, no claim.

  python -W ignore tools/reader_compare.py --dry-run     # the script, the number of calls and the estimated cost
  python -W ignore tools/reader_compare.py --grammar     # grammar reader only (0 call)
  bash:       ANTHROPIC_API_KEY="$GRANDNEXUS_API_KEY" python -W ignore tools/reader_compare.py
  PowerShell: $env:ANTHROPIC_API_KEY = $env:GRANDNEXUS_API_KEY; python -W ignore tools/reader_compare.py; Remove-Item Env:ANTHROPIC_API_KEY
"""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# Khaled's order (2026-12-09): "Hugo is calm." told before "Does Hugo keep his cool?"; the two Ann questions after the
# move and before the correction; the correction sentence is read (not retracted) and followed by the former residence.
SCRIPT = [
    ("tell", "Ann lives in Lyon."),
    ("tell", "Hugo is a pilot."),
    ("tell", "Hugo is calm."),
    ("ask", "Does Hugo keep his cool?"),
    ("ask", "Is Hugo calm?"),
    ("session", None),
    ("tell", "Ann lives in Marseille."),
    ("ask", "Is Ann still in Lyon?"),
    ("ask", "Does Ann live in Lyon?"),
    ("ask", "Where does Ann live?"),                  # logbook 152: open residence questions after the move
    ("ask", "Where did Ann live before?"),
    ("ask", "Where was Ann living before?"),          # free wording: the LLM reader must abstain (logbook 151)
    ("tell", "Actually, Ann never lived in Lyon."),
    ("ask", "Where did Ann live before?"),
    ("ask", "Does Ann live in Lyon?"),
]
# per call, standard rate, claude-sonnet-5-5 (logbook 101 and 113, as tools/living_world.py): a reading about $0.0076,
# a free question reading about $0.0035; +15 % margin. A corrective round can double a call (at most 2 per text).
USD_READ, USD_QUESTION = 0.0076, 0.0035


def counts() -> dict:
    tells = sum(k == "tell" for k, _ in SCRIPT)
    asks = sum(k == "ask" for k, _ in SCRIPT)
    est = 1.15 * (tells * USD_READ + asks * USD_QUESTION)
    return {"readings": tells, "questions": asks, "calls_max": tells + asks, "calls_worst": 2 * (tells + asks),
            "usd": round(est, 2), "usd_worst": round(2 * est, 2)}


def boot_reader(reader: str, client=None, model: str = "claude-sonnet-5-5"):
    from grandnexus.boot import boot
    if reader == "grammar":
        return boot(log_level=logging.CRITICAL, llm="off", profile="living"), None
    import living_world as LW
    tr = LW.make_translator(client, model)
    gn = boot(log_level=logging.CRITICAL, llm="off", profile="living", living_reader="translator", nx_translator=tr,
              living_config="legacy")   # logbook 186: the systems pin their own ontology / repair
    lm = gn.core_modules["living_memory"]
    lm.ontology, lm.question_note, lm.repair = LW.ONTOLOGY, LW.QUESTION_NOTE, LW.REPAIR
    return gn, tr


def step(gn, kind: str, text: str) -> str:
    lm = gn.core_modules["living_memory"]
    if kind == "session":
        return f"session {gn.new_session()}"
    if kind == "tell":
        n = gn.tell(text)
        if lm.reader == "grammar":
            e = lm.extractor.extract(text)
            read = list(e.facts) + [("No " if u["clause"].negated else "Every ") + u["category"] + " " + u["clause"].kind
                                    + " " + u["clause"].obj for u in e.universals]
        else:
            last = lm.journal[-1]
            read = last[2].strip().splitlines() if last[0] == "program" else ["FAILED READING"]
        return f"{n} read: {read}"
    d = gn.ask(text, detail=True)
    if lm.reader == "grammar":
        goal = (lm.extractor.extract(text).goals or ["no goal recognised"])[0]
    else:
        goal = d.get("goal") or "no goal recognised"
        goal = f"{goal}  [{d.get('route', '?')}]"
    if "open" in d:                               # logbook 152: the open kind, and each element with its sources
        goal = f"open {d['open']}" + (" (unhandled)" if d.get("unhandled") else "")
        cites = "; ".join(f"{e['value']} <- " + " + ".join(f"s{u['session']}: {u['sentence']}" for u in e["support"])
                          for e in d["answers"])
        return f"goal {goal} -> {d['answer'] or 'I dont know'}" + (f"  [{cites}]" if cites else "")
    return f"goal {goal} -> {d.get('answer')}" + ("  (open question, abstains)" if d.get("open_unhandled") else "")


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--grammar", action="store_true", help="grammar reader only (0 call)")
    a = ap.parse_args(argv)
    c = counts()
    print(f"script: {c['readings']} sentences told one by one, {c['questions']} questions (Khaled's order)")
    print(f"LLM reader: at most {c['calls_max']} calls (question readings on the template route make none), "
          f"{c['calls_worst']} if every text needs its corrective round; estimated ${c['usd']} (worst ${c['usd_worst']}) "
          "at the standard rate; grammar reader 0 call")
    if a.dry_run:
        for k, t in SCRIPT:
            print(f"  {k:8s}{t or ''}")
        return c
    logging.disable(logging.CRITICAL)
    readers = ["grammar"] if a.grammar else ["grammar", "translator"]
    if "translator" in readers and client is None:
        from grandnexus.llm_interface.translator_v5 import _default_client
        client = _default_client()
    gns = {r: boot_reader(r, client) for r in readers}
    for k, t in SCRIPT:
        print(f"\n{k.upper()} {t or ''}")
        for r in readers:
            print(f"  {r:10s} {step(gns[r][0], k, t)}")
    out = dict(c)
    tr = gns.get("translator", (None, None))[1]
    if tr is not None:
        import living_world as LW
        out["calls"] = len(tr.receipts)
        out["cost"] = LW.cost_of(tr, tr.model)
        print(f"\nLLM reader: {out['calls']} calls, cost {out['cost']}")
    return out


if __name__ == "__main__":
    main()
