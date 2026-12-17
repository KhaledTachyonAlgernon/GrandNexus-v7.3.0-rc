"""
Logbook 281: the anchored LLM reader as a REFERENCE on H4 (Khaled's OK 2026-12-17 14:46 UTC, estimate ~$0.70, cap $1.50).
Paid API calls (GRANDNEXUS_API_KEY passed as ANTHROPIC_API_KEY to this process only). Two readers, frozen before any call:

- R1 'production reader': the living memory's anchored translator (reader_repair system after6 = ontology 6, repair 2,
  the interactive default of n°185) reads the sentence alone; its program is classified for (person, city):
  lives_in -> CURRENT, lived_in or 'not lives_in' -> PAST, both -> abstain, nothing about the pair -> NONE.
  The memory has no MOVE / KEEP / CORRECT operations, so R1 is scored at CLASS level only (gold SET / MOVE / KEEP /
  CORRECT -> CURRENT, FORMER -> PAST, NONE -> NONE).
- R2 'operation classifier': the same model, one call, the six operations of docs/h3_conventions.md as the system prompt
  (no example), answers one label or UNSURE (abstain). Scored like NH / NA (operation level).

    python -W ignore tools/llm_h4_eval.py --fake                           # offline check of the plumbing (0 call)
    python -W ignore tools/llm_h4_eval.py --dev --max-usd 0.40             # 24 dev sentences (4 per op), ~48 calls
    python -W ignore tools/llm_h4_eval.py --file <h4.jsonl> --check
    python -W ignore tools/llm_h4_eval.py --file <h4.jsonl> --run --expect-sha e47f3ba05109f649 --max-usd 1.10

The H4 file stays outside the repository; only aggregates are written (llm_h4_<sha>.json). Claude never sees H4.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_h3_eval as H3                                              # noqa: E402
import construction_lab as CL                                                  # noqa: E402

OUT = ROOT / "tests_lab" / "resultats" / "living"
MODEL = "claude-sonnet-5-5"
CLASS = {"SET": "CURRENT", "MOVE": "CURRENT", "KEEP": "CURRENT", "CORRECT": "CURRENT", "FORMER": "PAST", "NONE": "NONE"}

SYSTEM_OPS = """You classify one English sentence about one person P and one city C by what it does to a memory of where
people live. The memory holds, for each person, the current residence, the former residences, and residences retracted
as wrong. Answer with exactly one label:

SET: the sentence states that P lives in C (plain statement of the current residence).
MOVE: the sentence says P moved to C / now lives in C after living elsewhere (a change of residence).
KEEP: the sentence says P still lives in C / continues to live there (continuity).
FORMER: the sentence says P used to live in C / no longer lives in C (a past residence), even if it does not say where
P lives now.
CORRECT: the sentence corrects something said earlier: P actually lives in C (the earlier residence was wrong, not
a former one).
NONE: the sentence says nothing about where P lives: work, office, studies, a visit, travel, birth, childhood, a postal
or work address, having a flat in C, a wish or plan, someone else's residence.
UNSURE: you cannot decide between two labels.

Reply with the label only."""


def _norm(x: str) -> str:
    return re.sub(r"[^a-z]", "", x.lower())


def _same(arg: str, word: str) -> bool:
    a, w = _norm(arg), _norm(word)
    a = a[2:] if a.startswith("in") and not w.startswith("in") and len(a) > 4 else a
    return bool(a) and (a == w or (w.startswith(a) and len(w) - len(a) <= 2) or (a.startswith(w) and len(a) - len(w) <= 2))


LINE = re.compile(r"^\s*(not\s+)?(\w+)\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)")


def classify_program(program: str, person: str, city: str) -> str:
    cur = past = False
    for line in program.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        neg, pred, a, b = bool(m.group(1)), m.group(2), m.group(3), m.group(4)
        if not (_same(a, person) and _same(b, city)):
            continue
        if pred == "lives_in" and not neg:
            cur = True
        elif pred == "lived_in" or (pred == "lives_in" and neg):
            past = True
    if cur and past:
        return "ABSTAIN"
    return "CURRENT" if cur else ("PAST" if past else "NONE")


class R1:
    """The production anchored reader (system after6), a fresh memory per sentence."""

    def __init__(self, client) -> None:
        self.client, self.receipts, self.programs = client, [], 0

    def read(self, s: dict) -> str:
        import reader_repair as RR
        gn, tr = RR.boot_system("after6", self.client)
        try:
            lm = gn.core_modules["living_memory"]
            gn.tell(s["text"], session=0)
            last = lm.journal[-1]
            if tr is not None:
                self.receipts += tr.receipts
            if last[0] != "program":
                return "ABSTAIN"                                       # failed reading
            self.programs += 1
            return classify_program(last[2], s["p"], s["c"])
        finally:
            gn.shutdown()


class R2:
    """One call: the operation label from the conventions, or UNSURE."""

    def __init__(self, client) -> None:
        import living_world as LW
        self.tr = LW.make_translator(client, MODEL)

    @property
    def receipts(self):
        return self.tr.receipts

    def read(self, s: dict) -> str:
        user = f"Sentence: {s['text']}\nP = {s['p']}\nC = {s['c']}"
        try:
            reply = self.tr._call(SYSTEM_OPS, user, "classify").strip().upper()
        except Exception:  # noqa: BLE001
            return "ABSTAIN"
        lab = re.findall(r"\b(SET|MOVE|KEEP|FORMER|CORRECT|NONE|UNSURE)\b", reply)
        return lab[0] if lab and lab[0] != "UNSURE" else "ABSTAIN"


def score_class(rows: list, pred: list) -> dict:
    gold = [CLASS[r["op"]] for r in rows]
    right = sum(p == g for p, g in zip(pred, gold))
    abst = sum(p == "ABSTAIN" for p in pred)
    return {"n": len(rows), "right": right, "abstained": abst, "asserted": len(rows) - right - abst,
            "false_residence": sum(g in ("NONE", "PAST") and p == "CURRENT" for p, g in zip(pred, gold)),
            "per_class": {c: [sum(p == g == c for p, g in zip(pred, gold)), gold.count(c)] for c in ("CURRENT", "PAST", "NONE")}}


def score_ops(rows: list, pred: list) -> dict:
    import nli_h4_eval as E
    return E.score([(r["op"], p) for r, p in zip(rows, pred)])


def usd(receipts) -> float:
    import cost
    c = cost.from_receipts(receipts, MODEL) if receipts else None
    return float(c.get("usd", 0)) if isinstance(c, dict) else 0.0


def run(rows: list, client, max_usd: float) -> dict:
    r1, r2 = R1(client), R2(client)
    p1, p2 = [], []
    for i, s in enumerate(rows):
        spent = usd(list(r1.receipts) + list(r2.receipts))
        if spent > max_usd:
            raise SystemExit(f"budget stop after {i} sentences: ${spent:.4f} > ${max_usd} (nothing written)")
        p1.append(r1.read(s))
        p2.append(r2.read(s))
    rec = list(r1.receipts) + list(r2.receipts)
    return {"R1_class": score_class(rows, p1), "R2_ops": score_ops(rows, p2), "calls": len(rec),
            "usd": round(usd(rec), 4), "R1_failed_readings": len(rows) - r1.programs, "_p2": p2}


def dev_rows() -> list:
    import nli_reader as NR
    rows = NR.dev_free()
    out, per = [], {}
    for r in rows:                                     # the first 4 of each operation, in file order
        if per.get(r["op"], 0) < 4:
            per[r["op"]] = per.get(r["op"], 0) + 1
            out.append(r)
    return out


def fake_client(rows):
    from grandnexus.llm_interface.translator_v5 import FakeClient
    replies = []
    for r in rows:
        p, c = r["p"].lower(), r["c"].lower()
        prog = {"CURRENT": f"lives_in({p}, {c}).", "PAST": f"lived_in({p}, {c}).", "NONE": f"works_in({p}, {c})."}[CLASS[r["op"]]]
        replies.append(f'{prog} @ "{r["text"].rstrip(".")}"')
        replies.append(r["op"])
    return FakeClient(replies)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--max-usd", type=float, default=1.10)
    a = ap.parse_args(argv)
    if a.fake or a.dev:
        rows = dev_rows()
        print(f"dev: {len(rows)} sentences, {2 * len(rows)} calls expected")
        res = run(rows, fake_client(rows) if a.fake else None, a.max_usd)
        res.pop("_p2")
        print(json.dumps(res, indent=1))
        if a.dev:
            (OUT / "llm_h4_dev.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        return res
    path = pathlib.Path(a.file).resolve()
    try:
        path.relative_to(ROOT)
        raise SystemExit("the H4 file must stay OUTSIDE the repository")
    except ValueError:
        pass
    items, errors = H3.load(path)
    if errors:
        raise SystemExit("FORMAT ERRORS:\n  " + "\n  ".join(errors))
    sha = H3.content_sha(items)
    print(f"H4: {len(items)} sentences, content sha {sha}; {2 * len(items)} calls expected (~${0.006 * len(items):.2f})")
    if not a.run:
        return {"sha": sha}
    if a.expect_sha != sha:
        raise SystemExit(f"--expect-sha {a.expect_sha} does not match {sha}")
    out = OUT / f"llm_h4_{sha}.json"
    if out.exists():
        raise SystemExit(f"already evaluated: {out.name}")
    rows = [{"text": d["sentence"], "p": d["person"], "c": d["city"], "op": d["op"]} for d in items]
    res = run(rows, None, a.max_usd)
    # paired R2 vs the frozen NLI witness N and the candidates (needs the NLI model, scores in memory)
    paired = {}
    try:
        import tempfile
        import nli_axes as NAX
        import nli_reader as NR
        sc = NR.Scorer(NR.load_params()["model"])
        sc.cache, sc.path = {}, pathlib.Path(tempfile.mkdtemp()) / "scores.json"
        rs = NR.readers_from(NR.load_params(), sc)
        nap = NAX.load_params()
        rs["NA"] = NAX.NA(sc, nap["hi"], nap["lo"])
        for name in ("N", "NH", "NA"):
            pr = [rs[name].read(r) for r in rows]
            w = sum(p2 == r["op"] and p != r["op"] for p2, p, r in zip(res["_p2"], pr, rows))
            l_ = sum(p == r["op"] and p2 != r["op"] for p2, p, r in zip(res["_p2"], pr, rows))
            paired[f"R2_vs_{name}"] = {"only_R2": w, f"only_{name}": l_, "p_two_sided": CL.sign_test(w, l_)}
        sc.path.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        paired = {"skipped": type(e).__name__}
    res.pop("_p2")
    r1, r2 = res["R1_class"], res["R2_ops"]
    res.update(logbook=281, sha=sha, paired=paired, run_env={
        "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
        "model": MODEL})
    res["criteria"] = {
        "R1_reads_language (class >= 90 % right, 0 false residence)": r1["right"] * 10 >= 9 * r1["n"] and r1["false_residence"] == 0,
        "R2_reads_operations (>= 90 % right, 0 false residence)": r2["right"] * 10 >= 9 * r2["n"] and r2["false_residence"] == 0}
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("R1_class", "R2_ops", "paired", "criteria", "calls", "usd")}, indent=1))
    print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()
