"""Logbook 315. Aggregate-only CLI for the independent sparse-rule transfer."""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from investigation_certify import (DECISIVE, ENGINE_VERSION, Uncertified,
                                   certify, split_cases)
from investigation_01 import Observable, backward


def read_lot(path):
    raw = path.read_bytes()
    try:
        cases = json.loads(raw)["cases"]
        valid = (len(cases) == len({row["id"] for row in cases}) == 36 and
                 Counter(row["n"] for row in cases) == {3: 12, 4: 12, 5: 12})
        for row in cases:
            n, rules = row["n"], row["rules"]
            valid &= (type(row["id"]) is int and type(n) is int and
                      len(rules) == len({r[0] for r in rules}))
            for r in rules:
                valid &= (all(type(v) is int for v in r) and abs(r[-1]) == n + 1 and
                          len(r) >= 2 and all(1 <= abs(v) <= n for v in r[1:-1]) and
                          len(set(map(abs, r[1:-1]))) == len(r) - 2)
    except (ValueError, KeyError, TypeError, IndexError):
        valid = False
    if not valid:
        raise SystemExit("STOP: unexpected lot format")
    return cases, hashlib.sha256(raw).hexdigest()


def signs(checks, i):
    if i is None:
        return 0
    pair = [checks[str(v)]["state"] for v in (i, -i)]
    if "conflict" in pair:
        return 0
    return sum(s in DECISIVE for s in pair)


def one(row):
    n = row["n"]
    theory = {sid: tuple(lits) for sid, *lits in row["rules"]}
    traces = split_cases(theory, n)
    checks = {"base": certify(theory, traces, n)}
    schema = [Observable(i, str(i), i) for i in range(1, n + 1)]
    for p in schema:
        for v in (p.atom, -p.atom):
            checks[str(v)] = certify(theory, traces, n, v)
    choice, baseline = None, None
    if checks["base"]["state"] == "unknown":
        for p in schema:
            if signs(checks, p.atom) > signs(checks, choice):
                choice = p.atom
        other = backward(theory, schema, n + 1)
        if other:
            baseline = other.atom
    return dict(id=row["id"], choice=choice, checks=checks), baseline


def paired(rows):
    wins = rows.count((True, False))
    losses = rows.count((False, True))
    n = wins + losses
    p = sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / (2 ** n)
    return dict(wins=wins, losses=losses, ties=len(rows) - n, p_two_sided=min(1., 2 * p))


def measure(cases, sha):
    runs, states, stops, comparisons = [], Counter(), Counter(), []
    for row in cases:
        try:
            result, baseline = one(row)
        except Uncertified:
            runs.append(dict(id=row["id"], choice=None, checks={}, error="uncertified"))
            stops["uncertified"] += 1
            continue
        runs.append(result)
        checks = result["checks"]
        states.update(c["state"] for c in checks.values())
        score = signs(checks, result["choice"])
        initial = checks["base"]["state"]
        stops[f"signs_{score}" if initial == "unknown" else f"stop_{initial}"] += 1
        comparisons.append((bool(score), bool(signs(checks, baseline))))
    summary = dict(bases=len(runs), states=states, outcomes=stops, vs_backward=paired(comparisons),
                   vs_no_query=paired([(q, False) for q, _ in comparisons]))
    return dict(sha256=sha, engine=ENGINE_VERSION, summary=summary, runs=runs)


def save_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, sort_keys=True, separators=(",", ":"))
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--expect-sha")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cases, sha = read_lot(args.input)
    if args.dry_run:
        print(ENGINE_VERSION, len(cases), sha)
        raise SystemExit
    if args.expect_sha != sha or ENGINE_VERSION != "ref-2.3":
        raise SystemExit("STOP: fingerprint or engine mismatch")
    if not args.out or args.out.exists():
        raise SystemExit("STOP: supply a new --out file")
    data = measure(cases, sha)
    save_new(args.out, data)
    print(json.dumps(data["summary"], sort_keys=True))
    if data["summary"]["outcomes"]["uncertified"]:
        raise SystemExit("FAIL: uncertified rows")
    print("Export complete. Independent audit required.")
