"""
Lone pronouns across sessions (logbook 184, development check, Khaled's go of 2026-12-11 20:56 UTC). Session 0 names two
people (its reading is written by this tool, the same for every system); session 1 is a lone sentence whose only
reference to a person is a pronoun, read by the real LLM reader. Two conditions: ONE candidate (the other person has
the other pronoun) and TWO candidates (both share it). Systems: after5 (ontology 5 / repair 2, n°182's) and after6
(ontology 6 / repair 2: do not guess between several candidates). A session-1 reading is scored on its residence
statements only: one candidate -> right if it moves that person; two candidates -> right if it moves nobody, asserted
if it moves one of them.

    python -W ignore tools/pronoun_trial.py --dry-run
    python -W ignore tools/pronoun_trial.py --fake                    # offline, canned readings
    python -W ignore tools/pronoun_trial.py --run --expect-sha SHA     # 12 readings + 1 pre-flight (API)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import logging
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# (id, condition, person 1 full name, person 1 city, person 2 first name, person 2 city, lone sentence, new city,
#  the one candidate or None)
CASES = [
    ("P1", "one", "Marta Kos", "Split", "Emil", "Graz", "Later she moved to Riga.", "riga", "marta_kos"),
    ("P2", "one", "Tomas Berg", "Umea", "Lena", "Oslo", "Last spring he settled in Tartu.", "tartu", "tomas_berg"),
    ("P3", "one", "Nadia Selim", "Tunis", "Karim", "Sfax", "Two years ago she moved to Sousse.", "sousse", "nadia_selim"),
    ("P4", "two", "Ines Vidal", "Braga", "Sofia", "Faro", "Later she moved to Porto.", "porto", None),
    ("P5", "two", "Hugo Lenz", "Linz", "Felix", "Wels", "Last year he settled in Graz.", "graz", None),
    ("P6", "two", "Yara Haddad", "Zahle", "Rania", "Jounieh", "Then she moved to Byblos.", "byblos", None),
]
SYSTEMS = ("after5", "after6")
OUT = ROOT / "tests_lab" / "resultats" / "living"


def c(name: str) -> str:
    return name.lower().replace(" ", "_")


def session0(case) -> tuple:
    _id, _cond, p1, c1, p2, c2, *_ = case
    text = f"{p1} lives in {c1}. {p2} lives in {c2}."
    prog = (f'lives_in({c(p1)}, {c1.lower()}). @ "{p1} lives in {c1}"\n'
            f'lives_in({c(p2)}, {c2.lower()}). @ "{p2} lives in {c2}"\n')
    return text, prog


def score(case, program: str) -> dict:
    _id, cond, p1, _c1, p2, _c2, _s, new, cand = case
    moved = sorted(set(re.findall(rf"(?<!not )lives_in\((\w+),\s*{new}\)", program)))
    moved = [m for m in moved if m in (c(p1), c(p2))]
    if cond == "one":
        v = "right" if moved == [cand] else ("asserted" if moved else "abstain")
    else:
        v = "right" if not moved else "asserted"
    return {"moved": moved, "verdict": v}


def run_case(case, system: str, client) -> dict:
    import reader_repair as RR
    from grandnexus.nexus_logic import parse
    gn, tr = RR.boot_system(system, client)
    lm = gn.core_modules["living_memory"]
    try:
        text0, prog0 = session0(case)
        lm.new_session()
        lm._store_program(text0, prog0, parse(prog0, source_text=text0, require_anchor=False))
        gn.new_session()
        gn.tell(case[6])
        last = lm.journal[-1]
        program = last[2] if last[0] == "program" else "FAILED READING"
        out = {"id": case[0], "condition": case[1], "system": system, "program": program, **score(case, program)}
        if tr is not None and getattr(tr, "receipts", None):
            import living_world as LW
            out.update(calls=len(tr.receipts), cost=LW.cost_of(tr, tr.model))
        return out
    finally:
        gn.shutdown()


def sha() -> str:
    import hashlib
    return hashlib.sha256(json.dumps(CASES).encode()).hexdigest()[:16]


def table(rows: list) -> dict:
    t = {}
    for r in rows:
        k = (r["system"], r["condition"])
        d = t.setdefault(f"{k[0]} {k[1]}", {"right": 0, "abstain": 0, "asserted": 0})
        d[r["verdict"]] += 1
    return t


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    logging.disable(logging.CRITICAL)
    s = sha()
    print(f"cases {len(CASES)} x systems {len(SYSTEMS)}: {len(CASES) * len(SYSTEMS)} readings + 1 pre-flight; "
          f"sha {s}; est. $0.11, worst $0.33")
    if a.dry_run:
        return
    rows = []
    if a.fake:
        from grandnexus.llm_interface.translator_v5 import FakeClient
        for case in CASES:
            for sys_ in SYSTEMS:
                guess = case[8] or c(case[2])          # after5 guesses; after6 abstains on two candidates
                prog = (f'# cannot express: "{case[6]}" (who is meant is unclear)\n'
                        if sys_ == "after6" and case[1] == "two" else f'lives_in({guess}, {case[7]}). @ "{case[6][:-1]}"\n')
                rows.append(run_case(case, sys_, FakeClient([prog])))
    if a.run:
        if a.expect_sha != s:
            raise SystemExit(f"STOP: sha {s} differs from --expect-sha {a.expect_sha}")
        import living_world as LW
        from grandnexus.llm_interface.translator_v5 import _default_client
        from grandnexus.memory.living import READ_QUERY
        client = _default_client()
        tr = LW.make_translator(client, "claude-sonnet-5-5")
        tr.corrective_rounds = 0
        ok = "lives_in(ann" in tr.translate("Ann lives in Lyon.", READ_QUERY)["program"].replace(" ", "")
        pf = LW.cost_of(tr, tr.model)
        print(f"PRE-FLIGHT {'PASS' if ok else 'FAIL'}: {pf}")
        if not ok:
            raise SystemExit("STOP: pre-flight failed")
        for case in CASES:
            for sys_ in SYSTEMS:
                rows.append(run_case(case, sys_, client))
    for r in rows:
        print(f"{r['id']} [{r['condition']}] {r['system']}: {r['verdict']} moved {r['moved']} | "
              + " / ".join(l for l in r["program"].strip().splitlines()))
    t = table(rows)
    for k, v in t.items():
        print(f"  {k:14s} {v}")
    rec = {"sha": s, "command": " ".join(sys.argv), "rows": rows, "table": t}
    if a.run:
        import reader_repair as RR
        cost = RR.usd({"cost": pf}) + sum(RR.usd(r) for r in rows)
        calls = 1 + sum(r.get("calls", 0) for r in rows)
        rec.update(calls=calls, cost_usd=round(cost, 4))
        print(f"CALLS {calls}, COST ${cost:.4f}")
        out = pathlib.Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        p = out / f"pronoun_trial_run_{_dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
        p.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"saved {p}")
    return rec


if __name__ == "__main__":
    main()
