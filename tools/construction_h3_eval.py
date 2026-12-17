"""
Blind evaluation of H3 (logbook 264, 270): run by Dot or Khaled, NEVER by Claude. The H3 file stays outside the
repository; the output holds aggregates only (no sentence, no id, no per-item row). Conventions: docs/h3_conventions.md.

    python -W ignore tools/construction_h3_eval.py --file <path>/h3.jsonl --check
    python -W ignore tools/construction_h3_eval.py --file <path>/h3.jsonl --run --expect-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402

FIELDS = ("id", "origin", "sentence", "person", "city", "op")
ORIGINS = ("dot", "khaled")


def load(path: pathlib.Path) -> tuple:
    """(items, errors): errors name a line and a field, never a content."""
    items, errors, ids = [], [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"line {n}: not valid JSON")
            continue
        for f in FIELDS:
            if not isinstance(d.get(f), str) or not d.get(f):
                errors.append(f"line {n}: field '{f}' missing or empty")
        if errors and errors[-1].startswith(f"line {n}:"):
            continue
        if d["op"] not in CL.OPS:
            errors.append(f"line {n}: field 'op' is not one of {', '.join(CL.OPS)}")
        if d["origin"] not in ORIGINS:
            errors.append(f"line {n}: field 'origin' is not dot or khaled")
        if d["person"] not in d["sentence"]:
            errors.append(f"line {n}: field 'person' does not occur in the sentence as written")
        if d["city"] not in d["sentence"]:
            errors.append(f"line {n}: field 'city' does not occur in the sentence as written")
        if d["id"] in ids:
            errors.append(f"line {n}: field 'id' repeated")
        ids.add(d["id"])
        items.append(d)
    return items, errors


def content_sha(items: list) -> str:
    canon = sorted(json.dumps({f: d[f] for f in FIELDS}, sort_keys=True, ensure_ascii=False) for d in items)
    return hashlib.sha256("\n".join(canon).encode()).hexdigest()[:16]


def readers() -> dict:
    train = CL.build(97)["train"]                       # the readers exactly as measured in logbook 268
    return {k: cls(train) for k, cls in CL.READERS.items()}


def aggregate(rs: dict, items: list) -> dict:
    out = {}
    for name, r in rs.items():
        per_origin = {}
        for origin in ORIGINS:
            sub = [d for d in items if d["origin"] == origin]
            if not sub:
                continue
            preds = [(d["op"], r.read({"text": d["sentence"], "p": d["person"], "c": d["city"]})) for d in sub]
            right = sum(p == o for o, p in preds)
            abst = sum(p == "ABSTAIN" for _o, p in preds)
            per_origin[origin] = {
                "n": len(preds), "right": right, "abstained": abst, "asserted": len(preds) - right - abst,
                "c1_violations": sum(o == "NONE" and p not in ("NONE", "ABSTAIN") for o, p in preds),
                "per_op": {op: {"n": sum(o == op for o, _p in preds), "right": sum(o == op and p == o for o, p in preds),
                                "abstained": sum(o == op and p == "ABSTAIN" for o, p in preds)}
                           for op in CL.OPS if any(o == op for o, _p in preds)}}
        out[name] = per_origin
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    a = ap.parse_args(argv)
    path = pathlib.Path(a.file).resolve()
    try:
        path.relative_to(ROOT)
        raise SystemExit("the H3 file must stay OUTSIDE the repository (docs/h3_conventions.md)")
    except ValueError:
        pass
    items, errors = load(path)
    if errors:
        print("FORMAT ERRORS:\n  " + "\n  ".join(errors))
        raise SystemExit(1)
    sha = content_sha(items)
    counts = {o: dict(Counter(d["op"] for d in items if d["origin"] == o)) for o in ORIGINS}
    print(f"H3: {len(items)} sentences; per origin and operation {counts}; content sha {sha}")
    for o in ORIGINS:
        sub = [d for d in items if d["origin"] == o]
        if sub and sum(d["op"] == "NONE" for d in sub) * 3 < len(sub):
            print(f"WARNING: origin {o}: fewer than one third NONE traps")
    if not a.run:
        return {"sha": sha, "counts": counts}
    if a.expect_sha != sha:
        raise SystemExit(f"--expect-sha {a.expect_sha} does not match the content sha {sha}")
    out = ROOT / "tests_lab" / "resultats" / "living" / f"construction_h3_{sha}.json"
    if out.exists():
        raise SystemExit(f"already evaluated: {out.name}")
    res = {"logbook": 270, "sha": sha, "counts": counts, "readers": aggregate(readers(), items)}
    l_viol = sum(v["c1_violations"] for v in res["readers"]["L"].values())
    res["C1_blocking"] = {"L_violations": l_viol, "pass": l_viol == 0}
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    for name, per in res["readers"].items():
        for o, v in per.items():
            print(f"  {name} {o}: right {v['right']}/{v['n']}, abstained {v['abstained']}, asserted {v['asserted']}, "
                  f"C1 violations {v['c1_violations']}")
    print(f"C1 (blocking, L): {'PASS' if l_viol == 0 else 'FAIL'}; written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()
