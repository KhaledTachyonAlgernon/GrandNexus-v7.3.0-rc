#!/usr/bin/env python
"""
Reading quiz (sandbox, logbook 169-171): a short story in natural English prose is told ONCE to the living profile
through its usual interface (`boot(profile="living")`, `gn.tell(story)` in one session, then `gn.ask(question,
detail=True)` for each question, in the file's order), starting from an empty memory. The quiz file holds the story,
the questions and the answer key (with the sentences that justify each expected answer, and for "unknown" the missing
information); it is frozen by its content sha before any run, and the first answers are archived as obtained.

Readers:
  translator  the LLM reader (translator v5, the F' configuration of logbook 120-126: ontology 3, question note 2,
              repair 1), built exactly as tools/reader_compare.py builds it; the API key is read from ANTHROPIC_API_KEY,
              passed to this process only (CLAUDE.md)
  grammar     the grammar reader (premise extractor, 0 call): a dumb control on natural prose
  always_unknown  the trivial control ("I don't know" to everything)

  python -W ignore tools/reading_quiz.py --quiz Q.json --dry-run                 # sha, questions count, calls, cost
  python -W ignore tools/reading_quiz.py --quiz Q.json --expect-sha SHA --controls   # grammar + always_unknown, 0 call
  python -W ignore tools/reading_quiz.py --quiz Q.json --expect-sha SHA --fake PROGRAM.nx   # canned reading, 0 call
  bash:       ANTHROPIC_API_KEY="$GRANDNEXUS_API_KEY" python -W ignore tools/reading_quiz.py --quiz Q.json --expect-sha SHA --preflight
  bash:       ANTHROPIC_API_KEY="$GRANDNEXUS_API_KEY" python -W ignore tools/reading_quiz.py --quiz Q.json --expect-sha SHA --run
  PowerShell: $env:ANTHROPIC_API_KEY = $env:GRANDNEXUS_API_KEY; python -W ignore tools/reading_quiz.py --quiz Q.json --expect-sha SHA --run; Remove-Item Env:ANTHROPIC_API_KEY

--run is refused when a result for this quiz sha already exists in tests_lab/resultats/living/ (first answers only:
a second run would not be a first answer). Sandbox only: no claim is drawn from a quiz.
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
OUT_DIR = ROOT / "tests_lab" / "resultats" / "living"
KINDS = ("explicit", "deduction", "time", "undetermined")
# per call, standard rate, claude-sonnet-5-5 (as tools/reader_compare.py): a short reading $0.0076, a question $0.0035.
# The story is longer than one session's sentences: its reading is counted at 4 short readings (output grows with it).
USD_READ, USD_QUESTION, STORY_READS = 0.0076, 0.0035, 4


def load_quiz(path) -> dict:
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def quiz_sha(quiz: dict) -> str:
    """Content sha (16 hex) of the story, the questions and the key: key order and whitespace do not count."""
    blob = json.dumps(quiz, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def check_quiz(quiz: dict) -> list:
    """Problems of form (an empty list: the file is usable)."""
    from grandnexus.cognition.living import open_kind
    bad = []
    if not quiz.get("story", "").strip():
        bad.append("no story")
    for q in quiz.get("questions", []):
        if q.get("kind") not in KINDS:
            bad.append(f"{q.get('id')}: kind {q.get('kind')!r} not in {KINDS}")
        exp = q.get("expected")
        if open_kind(q["question"]):
            if not isinstance(exp, list):
                bad.append(f"{q['id']}: an open question expects a list ([] = I don't know)")
        elif exp not in ("yes", "no", "unknown"):
            bad.append(f"{q['id']}: expected {exp!r}")
        if (exp == "unknown" or exp == []) and not q.get("missing"):
            bad.append(f"{q['id']}: an unknown answer must name the missing information")
        if exp not in ("unknown", []) and not q.get("justification"):
            bad.append(f"{q['id']}: no justifying sentence")
        for s in q.get("justification", []):
            if s not in quiz.get("story", ""):
                bad.append(f"{q['id']}: justification not verbatim in the story: {s[:40]}...")
    if not {q.get("kind") for q in quiz.get("questions", [])} >= set(KINDS):
        bad.append("the four kinds are not all covered")
    return bad


def counts(quiz: dict) -> dict:
    from grandnexus.cognition.living import open_kind
    yn = sum(open_kind(q["question"]) is None for q in quiz["questions"])
    est = 1.15 * (STORY_READS * USD_READ + yn * USD_QUESTION)
    return {"questions": len(quiz["questions"]), "yes_no": yn, "open": len(quiz["questions"]) - yn,
            "calls_max": 1 + yn, "calls_worst": 2 * (1 + yn), "preflight_calls": 1,
            "usd": round(est, 3), "usd_worst": round(2 * est + USD_READ, 3)}


def score(q: dict, got) -> bool:
    exp = q["expected"]
    if isinstance(exp, list):
        return isinstance(got, list) and sorted(x.lower() for x in got) == sorted(x.lower() for x in exp)
    return got == exp


def boot_reader(reader: str, client=None):
    if reader == "translator":
        import reader_compare as RC                       # the same F' configuration as logbook 149-155
        return RC.boot_reader("translator", client)
    from grandnexus.boot import boot
    return boot(log_level=logging.CRITICAL, llm="off", profile="living"), None


def run(quiz: dict, reader: str, client=None) -> dict:
    """Empty memory, the story told once (one session), then each question; returns everything as obtained."""
    if reader == "always_unknown":
        rows = [{"id": q["id"], "answer": [] if isinstance(q["expected"], list) else "unknown"} for q in quiz["questions"]]
        for q, r in zip(quiz["questions"], rows):
            r["right"] = score(q, r["answer"])
        return {"reader": reader, "rows": rows, "right": sum(r["right"] for r in rows)}
    gn, tr = boot_reader(reader, client)
    lm = gn.core_modules["living_memory"]
    try:
        assert not lm.journal and not lm.sources, "the memory is not empty"
        n = gn.tell(quiz["story"])
        last = lm.journal[-1]
        reading = {"statements": n, "failed": last[0] == "failed"}
        if last[0] == "program":
            reading["program"] = last[2]
        elif reader == "grammar":
            e = lm.extractor.extract(quiz["story"])
            reading["facts"] = list(e.facts)
            reading["rules"] = [("No " if u["clause"].negated else "Every ") + u["category"] + " " + u["clause"].kind
                                + " " + u["clause"].obj for u in e.universals]
        reading_calls = len(tr.receipts) if tr is not None else 0
        rows = []
        for q in quiz["questions"]:
            d = gn.ask(q["question"], detail=True)
            row = {"id": q["id"], "question": q["question"], "answer": d.get("answer")}
            if "open" in d:
                row.update(open=d["open"], unhandled=bool(d.get("unhandled")),
                           elements=[{"value": e["value"], "polarity": e["polarity"],
                                      "citations": [u["sentence"] for u in e["support"]]} for e in d["answers"]])
            else:
                row.update({k: d.get(k) for k in ("route", "goal", "program", "lines", "support_complete",
                                                  "open_unhandled", "failed") if d.get(k) is not None})
                row["citations"] = [u["sentence"] for u in d.get("support", [])]
                if d.get("conjecture"):
                    row["conjecture"] = d["conjecture"]
            row["right"] = score(q, row["answer"])
            rows.append(row)
        out = {"reader": reader, "reading": reading, "rows": rows, "right": sum(r["right"] for r in rows)}
        if tr is not None:
            import living_world as LW
            out.update(calls=len(tr.receipts), reading_calls=reading_calls, cost=LW.cost_of(tr, tr.model), model=tr.model,
                       retries=len(tr.retry_log))
        return out
    finally:
        gn.shutdown()


def show(quiz: dict, res: dict) -> None:
    print(f"\nREADER {res['reader']}: {res['right']}/{len(res['rows'])} as the key")
    rd = res.get("reading")
    if rd:
        print(f"  reading: {rd['statements']} statements" + ("  FAILED READING" if rd["failed"] else ""))
        for line in (rd.get("program") or "").strip().splitlines():
            print(f"    | {line}")
        for f in rd.get("facts", []) + rd.get("rules", []):
            print(f"    | {f}")
    for q, r in zip(quiz["questions"], res["rows"]):
        got = r["answer"]
        got = ("I don't know" if got == [] else ", ".join(got)) if isinstance(got, list) else got
        exp = q["expected"]
        exp = ("I don't know" if exp == [] else ", ".join(exp)) if isinstance(exp, list) else exp
        print(f"  {q['id']:4s} [{q['kind']}] {q['question']}  expected {exp}  got {got}  {'OK' if r['right'] else 'DIFF'}"
              + ("  (unhandled kind)" if r.get("unhandled") else "") + ("  (open wording, abstains)" if r.get("open_unhandled") else ""))
        if r.get("goal"):
            print(f"       goal {r['goal']}  [{r.get('route')}]")
        for e in r.get("elements", []):
            print(f"       {e['value']} ({e['polarity']}) <- " + " | ".join(e["citations"]))
        for c in r.get("citations", []):
            print(f"       <- {c}")
    if "calls" in res:
        print(f"  calls {res['calls']} (reading {res['reading_calls']}), retries {res['retries']}, cost {res['cost']}")


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quiz", required=True)
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--controls", action="store_true", help="grammar reader and always_unknown, 0 call")
    ap.add_argument("--fake", metavar="PROGRAM", help="a canned nx program as the story's reading, 0 call (wiring check)")
    ap.add_argument("--preflight", action="store_true", help="one short real reading, outside the quiz memory")
    ap.add_argument("--run", action="store_true", help="the LLM reader, real calls; refused if this sha already ran")
    ap.add_argument("--out", default=str(OUT_DIR))
    a = ap.parse_args(argv)
    quiz = load_quiz(a.quiz)
    sha = quiz_sha(quiz)
    c = counts(quiz)
    print(f"quiz {quiz.get('name', a.quiz)}  sha {sha}  {c['questions']} questions ({c['yes_no']} yes/no, {c['open']} open)")
    print(f"LLM reader: 1 story reading + at most {c['yes_no']} question readings = {c['calls_max']} calls "
          f"({c['calls_worst']} if every one needs its corrective round), + {c['preflight_calls']} pre-flight call; "
          f"estimated ${c['usd']} (worst ${c['usd_worst']}) at the standard rate")
    bad = check_quiz(quiz)
    for b in bad:
        print(f"  FORM: {b}")
    if bad:
        raise SystemExit("STOP: the quiz file has form problems")
    if a.dry_run:
        return {"sha": sha, **c}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: sha {sha} != expected {a.expect_sha}")
    if (a.run or a.preflight) and not a.expect_sha:
        raise SystemExit("STOP: --run and --preflight need --expect-sha")
    logging.disable(logging.CRITICAL)
    results = {}
    if a.controls:
        for r in ("grammar", "always_unknown"):
            results[r] = run(quiz, r)
            show(quiz, results[r])
    if a.fake:
        from grandnexus.llm_interface.translator_v5 import FakeClient
        results["fake"] = run(quiz, "translator", FakeClient([pathlib.Path(a.fake).read_text(encoding="utf-8")]))
        show(quiz, results["fake"])
    if a.preflight or a.run:
        if client is None:
            from grandnexus.llm_interface.translator_v5 import _default_client
            client = _default_client()
    if a.preflight:
        import living_world as LW
        from grandnexus.memory.living import READ_QUERY
        tr = LW.make_translator(client, "claude-sonnet-5-5")
        tr.corrective_rounds = 0
        p = tr.translate("Ann lives in Lyon.", READ_QUERY)["program"]
        ok = "lives_in(ann" in p.replace(" ", "")
        print(f"PRE-FLIGHT {'PASS' if ok else 'FAIL'}: 1 call, model {tr.receipts[-1].model}, cost {LW.cost_of(tr, tr.model)}")
        results["preflight"] = {"pass": ok, "model": tr.receipts[-1].model}
        if not ok:
            raise SystemExit("STOP: pre-flight failed")
    if a.run:
        out = pathlib.Path(a.out)
        done = [p for p in out.glob("reading_quiz_*.json") if json.loads(p.read_text(encoding="utf-8")).get("sha") == sha]
        if done:
            raise SystemExit(f"STOP: this quiz already ran ({done[0].name}): its first answers are the ones that count")
        results["translator"] = run(quiz, "translator", client)
        show(quiz, results["translator"])
    if a.run or a.controls:
        out = pathlib.Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        name = f"reading_quiz_{'run' if a.run else 'controls'}_{stamp}.json"
        rec = {"sha": sha if a.run else None, "quiz_sha": sha, "quiz": a.quiz, "command": " ".join(sys.argv), "results": results}
        (out / name).write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"\nsaved {out / name}")
    return results


if __name__ == "__main__":
    main()
