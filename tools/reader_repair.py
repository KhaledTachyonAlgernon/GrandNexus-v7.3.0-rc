"""
Reader repair sandbox (logbook 176): former residences and the same person named differently, on new development
stories (docs/sandbox/reader_repair_dev.json). Two systems on the same LLM reader (translator v5, claude-sonnet-5-5,
F' configuration of tools/reader_compare.py):
  before  ontology 3, repair 1: the living memory of n°120-175, unchanged
  after   ontology 4, repair 2: told former residences (lived_in) and person names resolved across their variants
Each story: an empty memory per system, its tellings told at their sessions, then its questions (gn.ask). A unit is
right when the answer equals the key (an open question: the same list). Reported per family: fixed (not right before,
right after), regressions (right before, not right after), and asserted errors (a wrong yes/no, or a wrong element).

    python -W ignore tools/reader_repair.py --dry-run                 # stories, sha, budget (0 call)
    python -W ignore tools/reader_repair.py --canned F.json           # offline, programs written by hand per system
    python -W ignore tools/reader_repair.py --replay175               # n°175's archived readings, memory before/after
    python -W ignore tools/reader_repair.py --run --expect-sha SHA    # real readings (API; needs Khaled's go)
    python -W ignore tools/reader_repair.py --run --rerun175 --expect-sha SHA   # + the n°175 stories read again (after)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

STORIES = ROOT / "docs" / "sandbox" / "reader_repair_dev.json"
N175_SET = ROOT / "docs" / "sandbox" / "preview_eval_v1.json"
N175_RUN = ROOT / "tests_lab" / "resultats" / "living" / "preview_eval_run_2026-12-11_140803.json"
OUT = ROOT / "tests_lab" / "resultats" / "living"
SYSTEMS = {"before": (3, 1), "after": (4, 2)}           # (ontology, repair)
SYSTEM_DEFS = dict(SYSTEMS, after5=(5, 2))               # logbook 178: ontology 5 (childhood is not a former residence)
PER_READING_USD = 0.009                                 # n°175: 10 readings $0.0903


def sha_of(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def boot_system(system: str, client):
    """The F' reader (reader_compare.boot_reader) with the system's ontology and repair, memory still empty."""
    import reader_compare as RC
    gn, tr = RC.boot_reader("translator", client)
    lm = gn.core_modules["living_memory"]
    lm.ontology, lm.repair = SYSTEM_DEFS[system]
    lm._mem = None                                      # built on first use with this repair
    return gn, tr


def usd(r: dict) -> float:
    """The dollars of one story result: living_world.cost_of gives a dict ({"usd": ...}) or None (logbook 177: the
    n°176 run summed the dicts and crashed after the development stories)."""
    c = r.get("cost")
    return float(c.get("usd", 0)) if isinstance(c, dict) else float(c or 0)


def save(rec: dict, out: str, kind: str) -> pathlib.Path:
    o = pathlib.Path(out)
    o.mkdir(parents=True, exist_ok=True)
    p = o / f"reader_repair_{kind}_{_dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
    p.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"saved {p}")
    return p


def norm(ans):
    return sorted(ans) if isinstance(ans, list) else ans


def judge(expected, answer) -> str:
    """right / abstain (unknown, or a list missing elements but with no wrong one) / asserted (wrong)."""
    if norm(expected) == norm(answer):
        return "right"
    if isinstance(expected, list):
        if not isinstance(answer, list):
            return "asserted"
        return "asserted" if set(answer) - set(expected) else "abstain"
    return "abstain" if answer in ("unknown", None) else "asserted"


def template_route(question: str) -> bool:
    """A question answered without a call: open canonical wording, or the template with a name of one word (a several-
    word name not yet in memory goes to the translator's question line, template_fits)."""
    import re
    from grandnexus.cognition.living import open_kind
    from grandnexus.memory.living import goal_of
    if open_kind(question) is not None:
        return True
    g = goal_of(question)
    m = re.match(r"Is (\w+) (?:an? )?(.+)\?$", question)
    return g is not None and (g[2] == "lives_in" or (m is not None and len(m.group(2).split()) <= 1))


def run_story(story: dict, system: str, client=None, programs=None) -> dict:
    """One story on one system: tellings at their sessions, then the questions. programs: canned readings (offline)."""
    from grandnexus.llm_interface.translator_v5 import FakeClient
    gn, tr = boot_system(system, FakeClient(list(programs)) if programs is not None else client)
    lm = gn.core_modules["living_memory"]
    try:
        reads = []
        for t in story["tellings"]:
            n = gn.tell(t["text"], session=t["session"])
            last = lm.journal[-1]
            reads.append({"session": t["session"], "statements": n,
                          "program": last[2] if last[0] == "program" else "FAILED READING"})
        rows = []
        for u in story["units"]:
            d = gn.ask(u["question"], detail=True)
            row = {"id": u["id"], "family": u["family"], "question": u["question"], "expected": u["expected"],
                   "answer": d.get("answer"), "route": d.get("route", "open" if "open" in d else None),
                   "goal": d.get("goal")}
            if d.get("ambiguous"):
                row["ambiguous"] = d["ambiguous"]
            row["verdict"] = judge(u["expected"], row["answer"])
            rows.append(row)
        out = {"id": story["id"], "system": system, "readings": reads, "rows": rows,
               "persons": sorted(lm.mem.persons) if lm.reader == "translator" else []}
        if programs is None and tr is not None:
            import living_world as LW
            out.update(calls=len(tr.receipts), cost=LW.cost_of(tr, tr.model), retries=len(tr.retry_log))
        return out
    finally:
        gn.shutdown()


def compare(results: dict) -> dict:
    """results[system] = [story results] -> per family: right before/after, fixed, regressions, asserted."""
    fam, fixed, regr = {}, [], []
    for b, a in zip(results["before"], results["after"]):
        for rb, ra in zip(b["rows"], a["rows"]):
            f = fam.setdefault(rb["family"], {"units": 0, "right_before": 0, "right_after": 0,
                                              "asserted_before": 0, "asserted_after": 0})
            f["units"] += 1
            f["right_before"] += rb["verdict"] == "right"
            f["right_after"] += ra["verdict"] == "right"
            f["asserted_before"] += rb["verdict"] == "asserted"
            f["asserted_after"] += ra["verdict"] == "asserted"
            key = f"{b['id']}{rb['id']}"
            if rb["verdict"] != "right" and ra["verdict"] == "right":
                fixed.append(key)
            if rb["verdict"] == "right" and ra["verdict"] != "right":
                regr.append(key)
    tot = {k: sum(f[k] for f in fam.values()) for k in ("units", "right_before", "right_after", "asserted_before", "asserted_after")}
    return {"families": fam, "total": tot, "fixed": fixed, "regressions": regr}


def show(results: dict, cmp: dict) -> None:
    for b, a in zip(results["before"], results["after"]):
        print(f"\n== {b['id']}")
        for sys_, r in (("before", b), ("after", a)):
            for k, rd in enumerate(r["readings"]):
                print(f"  [{sys_} reading {k}, session {rd['session']}]")
                for line in rd["program"].strip().splitlines():
                    print("     " + line)
        for rb, ra in zip(b["rows"], a["rows"]):
            mark = "FIXED" if rb["verdict"] != "right" and ra["verdict"] == "right" else \
                   "REGRESSION" if rb["verdict"] == "right" and ra["verdict"] != "right" else ""
            print(f"  {rb['id']} [{rb['family']}] {rb['question']}  key {rb['expected']} | before {rb['answer']} "
                  f"({rb['verdict']}) | after {ra['answer']} ({ra['verdict']}) {mark}")
    print("\nper family (right before -> after; asserted before -> after):")
    for k, f in cmp["families"].items():
        print(f"  {k:9s} {f['right_before']}/{f['units']} -> {f['right_after']}/{f['units']}; "
              f"asserted {f['asserted_before']} -> {f['asserted_after']}")
    t = cmp["total"]
    print(f"  TOTAL     {t['right_before']}/{t['units']} -> {t['right_after']}/{t['units']}; asserted "
          f"{t['asserted_before']} -> {t['asserted_after']}")
    print(f"fixed {len(cmp['fixed'])}: {' '.join(cmp['fixed']) or '-'}")
    print(f"regressions {len(cmp['regressions'])}: {' '.join(cmp['regressions']) or '-'}")


def n175_stories() -> list:
    """The n°175 stories as this tool's stories (one telling at session 0; units with their keys; family = the n°175
    passage kind). Development only: these stories are seen."""
    d = json.loads(N175_SET.read_text(encoding="utf-8"))
    return [{"id": s["id"], "tellings": [{"session": 0, "text": s["text"]}],
             "units": [{"id": u["id"], "family": u.get("passage", "other"), "question": u["question"], "expected": u["expected"]}
                       for u in s["units"]]} for s in d["stories"]]


def n175_programs() -> dict:
    d = json.loads(N175_RUN.read_text(encoding="utf-8"))
    return {s["id"]: s["program"] for s in d["stories"]}


def budget(stories: list, rerun175: bool) -> dict:
    tellings = sum(len(s["tellings"]) for s in stories)
    qcalls = sum(1 for s in stories for u in s["units"] if not template_route(u["question"]))
    n = 1 + 2 * (tellings + qcalls) + (10 if rerun175 else 0)
    return {"preflight": 1, "readings": 2 * tellings, "question_readings": 2 * qcalls,
            "rerun175_readings": 10 if rerun175 else 0, "calls": n, "estimate_usd": round(n * PER_READING_USD, 2),
            "worst_usd": round(n * PER_READING_USD * 3, 2)}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--canned")
    ap.add_argument("--replay175", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--rerun175", action="store_true")
    ap.add_argument("--rerun175-only", action="store_true",
                    help="logbook 177: only the n°175 stories read again under 'after' (pre-flight + 10 readings)")
    ap.add_argument("--expect-sha")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    logging.disable(logging.CRITICAL)
    data = json.loads(STORIES.read_text(encoding="utf-8"))
    stories = data["stories"]
    sha = sha_of(stories)
    print(f"stories {len(stories)}, units {sum(len(s['units']) for s in stories)}, sha {sha}")
    b = budget(stories, a.rerun175 or a.dry_run)
    print(f"budget (--run --rerun175): {b}")
    rec = {"sha": sha, "command": " ".join(sys.argv)}
    if a.dry_run:
        return rec
    if a.replay175:
        progs, st = n175_programs(), n175_stories()
        res = {s: [run_story(x, s, programs=[progs[x["id"]]]) for x in st] for s in SYSTEMS}
        cmp = compare(res)
        show(res, cmp)
        rec.update(replay175=res, replay175_compare=cmp)
    if a.canned:
        canned = json.loads(pathlib.Path(a.canned).read_text(encoding="utf-8"))
        res = {s: [run_story(x, s, programs=canned[x["id"]][s]) for x in stories] for s in SYSTEMS}
        cmp = compare(res)
        show(res, cmp)
        rec.update(canned=res, canned_compare=cmp)
    if a.run or a.rerun175_only:
        if a.expect_sha != sha:
            raise SystemExit(f"STOP: sha {sha} differs from --expect-sha {a.expect_sha}")
        import living_world as LW
        from grandnexus.llm_interface.translator_v5 import _default_client
        from grandnexus.memory.living import READ_QUERY
        client = _default_client()
        tr = LW.make_translator(client, "claude-sonnet-5-5")
        tr.corrective_rounds = 0
        ok = "lives_in(ann" in tr.translate("Ann lives in Lyon.", READ_QUERY)["program"].replace(" ", "")
        pf = LW.cost_of(tr, tr.model)
        print(f"PRE-FLIGHT {'PASS' if ok else 'FAIL'}: 1 call, cost {pf}")
        if not ok:
            raise SystemExit("STOP: pre-flight failed")
        cost, calls = usd({"cost": pf}), 1
        if a.run:
            res = {s: [run_story(x, s, client) for x in stories] for s in SYSTEMS}
            rec.update(run=res)                              # kept before any summary (logbook 177)
            cost += sum(usd(r) for s in res.values() for r in s)
            calls += sum(r.get("calls", 0) for s in res.values() for r in s)
            cmp = compare(res)
            rec.update(run_compare=cmp)
            show(res, cmp)
        if a.rerun175 or a.rerun175_only:
            progs, st = n175_programs(), n175_stories()
            before = [run_story(x, "before", programs=[progs[x["id"]]]) for x in st]
            after = [run_story(x, "after", client) for x in st]
            r175 = {"before": before, "after": after}
            rec.update(rerun175=r175)
            cost += sum(usd(r) for r in after)
            calls += sum(r.get("calls", 0) for r in after)
            c175 = compare(r175)
            rec.update(rerun175_compare=c175)
            print("\n#### n°175 stories: archived reading (before) vs a new reading (after)")
            show(r175, c175)
        rec.update(calls=calls, cost_usd=round(cost, 4))
        print(f"\nCALLS {calls}, COST ${cost:.4f}")
        save(rec, a.out, "run" if a.run else "rerun175")
    elif a.canned or a.replay175:
        save(rec, a.out, "offline")
    return rec


if __name__ == "__main__":
    main()
