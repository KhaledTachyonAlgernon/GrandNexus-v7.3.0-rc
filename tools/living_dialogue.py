#!/usr/bin/env python
"""
Sandbox dialogue with the living profile (grammar reader, 0 API call): tell sentences, ask questions, see what
GrandNexus can justify (strict answers with their sources, open questions, logbook 135-138) and what it only proposes
(hypotheses and conjectures, kept apart, logbook 142-145; requests for a missing statement, logbook 139-141).
Sandbox only: nothing here is a measurement.

  python -W ignore tools/living_dialogue.py                       # empty memory
  python -W ignore tools/living_dialogue.py --file my_world.txt   # tell a file first (one sentence per line,
                                                                  # "session" alone on a line opens the next session)
Commands at the prompt:
  a sentence ending with "."      tell it (e.g. Ann is a swimmer.  /  Ann lives in Lyon.  /  Every swimmer is calm.)
  a question ending with "?"      ask it (Is Ann calm?  Where does Ann live?  Who lives in Lyon?  What is Ann?  Who is calm?)
  session                         open the next session (a later residence then replaces the earlier one)
  wrong SENTENCE                  declare a told sentence wrong (it stops counting; the journal keeps it and the correction)
  journal                         list every told sentence by session, retracted ones marked
  why SENTENCE                    show what the reader extracts (facts, rules, logical goal), without telling or asking
  hypotheses                      list the general statements the told cases suggest (never used as facts)
  save FILE / load FILE           save or reload the memory
  quit
"""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# logbook 151: why names the residence asked, current or former
OPEN_LABEL = {"where_now": ", current residence", "where_before": ", former residences (never the current one)",
              "who_lives": ", people whose current residence it is"}


def show_support(sup: list, indent: str = "      ") -> None:
    for u in sup:
        print(f"{indent}<- session {u['session']}: {u['sentence']}")


def handle(gn, line: str) -> bool:
    lm = gn.core_modules["living_memory"]
    low = line.lower()
    if not line:
        return True
    if low in ("quit", "exit", "q"):
        return False
    if low == "session":
        print(f"  session {gn.new_session()} opened")
        return True
    if low == "hypotheses":
        hs = lm.hypotheses()
        if not hs:
            print("  no hypothesis yet (a general statement needs at least 3 agreeing cases)")
        for h in hs:
            tag = "RULE ALREADY STATED" if h.get("stated") else "HYPOTHESIS"
            print(f"  {tag} {'Every' if h['polarity'] else 'No'} {h['kind'].replace('_', ' ')} is "
                  f"{h['quality'].replace('_', ' ')}  (support {h['support']}: {', '.join(h['people'])}; "
                  f"counter {h['counter']}{': ' + ', '.join(h['counter_people']) if h['counter'] else ''})")
            show_support(h.get("stated", []))     # logbook 147: where the user stated it
        return True
    if low.startswith("wrong "):                  # logbook 149: retroactive correction of a told statement
        text = line[6:].strip()
        n = lm.retract(text)
        print(f"  retracted ({n} telling{'s' if n != 1 else ''}; the journal keeps it with its correction)" if n
              else "  nothing told matches this sentence exactly (see 'journal')")
        return True
    if low == "journal":                          # logbook 149: every told sentence, retracted ones marked
        done, ses = lm.retracted(), -1
        for j, e in enumerate(lm.journal):
            if e[0] == "session":
                ses += 1
            elif e[0] in ("tell", "program", "failed"):
                mark = f"   [RETRACTED in session {done[j][0]}]" if j in done else ""
                print(f"  session {ses}: {e[1]}{mark}")
            elif e[0] == "retract":
                print(f"  session {ses}: WRONG: {e[1]}")
        return True
    if low.startswith("why "):                    # logbook 148: what the grammar reader extracts, nothing told or asked
        from grandnexus.cognition.living import open_kind
        text = line[4:].strip()
        e = lm.extractor.extract(text)
        ok = open_kind(text) if text.endswith("?") else None
        print(f"  READ facts {list(e.facts) or 'none'}; rules "
              f"{[('No ' if u['clause'].negated else 'Every ') + u['category'] + ' ' + u['clause'].kind + ' ' + u['clause'].obj for u in e.universals] or 'none'}")
        if ok:                                    # an open question: the memory's own query, not the extractor's atom
            print(f"  GOAL open question {ok[0]} about {ok[1]}{OPEN_LABEL.get(ok[0], '')}")
        else:
            print(f"  GOAL {list(e.goals) if e.goals else 'no goal recognised'}")
        return True
    if low.startswith("save "):
        print(f"  saved to {gn.save(line[5:].strip())}")
        return True
    if low.startswith("load "):
        print(f"  {gn.load(line[5:].strip())} journal entries reloaded")
        return True
    if line.endswith("?"):
        d = gn.ask(line, detail=True)
        if "open" in d:
            if not d["answers"]:
                print("  FACT: I don't know " + ("(this reader does not handle this kind of open question)"
                                                 if d.get("unhandled") else "(nothing told settles it)"))
            for e in d["answers"]:
                print(f"  FACT: {'' if e['polarity'] == 'yes' or d['open'] == 'where_before' else 'not '}{e['value']}"
                      f"{' (before)' if d['open'] == 'where_before' else ''}")
                show_support(e["support"])
            return True
        print(f"  FACT: {d['answer']}" + ("  (an open question in free wording: not handled, I abstain)"
                                          if d.get("open_unhandled") else ""))
        show_support(d.get("support", []))
        if d["answer"] == "unknown":
            c = d.get("conjecture")
            if c:
                print(f"  HYPOTHESIS ONLY (not a fact): probably {c['answer']}, because " + "; ".join(c["hypotheses"]))
            for r in d.get("missing", []):
                print(f"  TO DECIDE, TELL ME: {r['question']}")
        return True
    n = gn.tell(line)
    print(f"  told ({n} statement{'s' if n != 1 else ''} read)" if n else "  read nothing from this sentence "
          "(the grammar reader knows templated sentences only)")
    return True


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="sentences to tell first")
    a = ap.parse_args(argv)
    logging.disable(logging.INFO)
    from grandnexus.boot import boot
    gn = boot(log_level=logging.CRITICAL, llm="off", profile="living")
    gn.new_session()
    try:
        if a.file:
            for line in pathlib.Path(a.file).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    print(f"> {line}")
                    handle(gn, line)
        print("GrandNexus sandbox dialogue (type 'quit' to leave)")
        while True:
            try:
                line = input("> ").strip()
            except EOFError:
                break
            if not handle(gn, line):
                break
    finally:
        gn.shutdown()


if __name__ == "__main__":
    main()
