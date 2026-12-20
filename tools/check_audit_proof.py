"""Black-box proof checker for signed, propositional NX. Standard library.

    python check_audit_proof.py tools/audit_proof.py --cases batch.jsonl

One request per line, as for audit_proof.py. Bare atoms, one statement per
line, question last. Optional checker-only field "outside": true marks a
boundary case. Only the aggregate is printed. No file is written by default.
The truth table never calls the engine. For requests with omitted fields we
ask the stock engine separately what it would submit, not what is true.
"""
import argparse
from collections import Counter
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def literal(s):
    m = re.fullmatch(r"(not\s+)?([a-z][a-z0-9_]*)", s.strip())
    if not m:
        raise ValueError("expected a signed proposition")
    return m[2], not m[1]


def statement(s):
    body, sep, head = s.rpartition("=>")
    conditions = [literal(x) for x in body.split("&")] if sep else []
    return conditions, [literal(x) for x in head.split("|")]


class Table:
    def __init__(self, program):
        lines = [x.strip() for x in program.splitlines() if x.strip()]
        if not lines or not all(x.endswith(".") for x in lines) or not lines[-1].startswith("?"):
            raise ValueError("one NX statement per line, question last")
        question, sign = literal(lines[-1][1:-1])
        rules = [statement(s[:-1]) for s in lines[:-1]]
        atoms = {name for rule in rules for part in rule for name, _ in part} | {question}
        if len(atoms) > 12:
            raise ValueError("maximum 12 propositions")
        self.ids = {"s" + str(i + 1) for i in range(len(rules))}
        self.atoms = sorted(atoms)
        self.rows = []
        for bits in itertools.product((False, True), repeat=len(atoms)):
            row = dict(zip(self.atoms, bits))
            violated = set()
            for i, (body, head) in enumerate(rules, 1):
                if all(row[k] == v for k, v in body) and not any(row[k] == v for k, v in head):
                    violated.add("s" + str(i))
            self.rows.append((violated, row[question] == sign, row))

    def value(self, ids):
        signs = {sign for bad, sign, _ in self.rows if bad.isdisjoint(ids)}
        if not signs:
            return "contradictory"
        if len(signs) == 2:
            return "unknown"
        return "yes" if True in signs else "no"

    def witness(self, obj, ids, desired=None):
        if not isinstance(obj, dict) or set(obj) != set(self.atoms):
            return False
        if any(type(x) is not bool for x in obj.values()):
            return False
        return any(bad.isdisjoint(ids) and (desired is None or desired == sign) and row == obj
                   for bad, sign, row in self.rows)


def check(table, claim, used, reply):
    full = table.value(table.ids)
    cited = set(used)
    known = cited <= table.ids
    sufficient = known and table.value(cited) == full
    if claim != full:
        expected = "wrong"
    elif known and (full == "unknown" or sufficient):
        expected = "verified"
    else:
        expected = "insufficient"
    errors = []
    if reply.get("claim") != claim or set(reply.get("used", [])) != cited:
        errors.append("claim_or_citations_changed")
    if set(reply.get("missing", [])) != cited - table.ids:
        errors.append("missing_sources")
    if reply.get("full") != full:
        errors.append("full")
    if reply.get("status") != expected:
        errors.append("status")
    support = reply.get("support")
    if full == "unknown":
        if support is not None:
            errors.append("support_not_null")
        pair = reply.get("models")
        pair = list(pair.values()) if isinstance(pair, dict) else pair
        if not (isinstance(pair, list) and len(pair) == 2 and
                all(any(table.witness(m, table.ids, s) for m in pair) for s in (True, False))):
            errors.append("opposite_models")
    else:
        scope = cited if expected == "verified" else table.ids
        if not (isinstance(support, list) and all(isinstance(s, str) for s in support)
                and len(set(support)) == len(support) and set(support) <= scope):
            errors.append("support_ids")
        elif table.value(set(support)) != full:
            errors.append("support_does_not_prove")
        elif any(table.value(set(support) - {s}) == full for s in support):
            errors.append("redundant_support")
    scope = cited & table.ids if expected == "insufficient" else table.ids
    need_counter = (expected in ("wrong", "insufficient") and claim != "unknown"
                    and table.value(scope) not in (claim, "contradictory"))
    if need_counter:
        desired = None if claim == "contradictory" else claim == "no"
        if not table.witness(reply.get("countermodel"), scope, desired):
            errors.append("countermodel")
    elif reply.get("countermodel") is not None:
        errors.append("spurious_countermodel")
    return full, expected, errors, need_counter


REFERENCE = """
import json, sys
from grandnexus.nexus_logic import run
for line in sys.stdin:
    p, v = run(json.loads(line)["program"])
    if p.rejections:
        raise ValueError("invalid test input")
    print(json.dumps({"claim":v.answer, "used":[i for i in v.used if i != "hypothesis"]}))
"""


def batch(cmd, requests, root):
    data = "".join(json.dumps(x) + "\n" for x in requests)
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-B", *cmd], cwd=root, env=env, input=data.encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=True)
    answers = [json.loads(x) for x in p.stdout.splitlines()]
    if len(answers) != len(requests) or not all(isinstance(r, dict) for r in answers):
        raise ValueError("wrong response count or type")
    return answers


def evaluate(driver, raw):
    cases = [json.loads(s) for s in raw.splitlines() if s.strip()]
    if not cases:
        raise ValueError("missing cases")
    outside = [c.pop("outside", False) for c in cases]
    auto = [i for i, c in enumerate(cases) if not outside[i] and not {"claim", "used"} <= c.keys()]
    root = driver.parent.parent
    defaults = dict(zip(auto, batch(["-c", REFERENCE], [cases[i] for i in auto], root))) if auto else {}
    replies = batch([str(driver)], cases, root)
    totals, failures, fulls, outcomes, automatic = (Counter() for _ in range(5))
    automatic_by_syntax = {"with_disjunction": Counter(), "without_disjunction": Counter()}
    for i, (case, reply) in enumerate(zip(cases, replies)):
        if outside[i]:
            expected = "unsupported"
            errors = [] if reply.get("status") == expected and reply.get("support") is None else ["boundary"]
        else:
            req = {**defaults.get(i, {}), **case}
            table = Table(req["program"])
            full, expected, errors, need_counter = check(table, req["claim"], req["used"], reply)
            fulls[full] += 1
            if i in defaults:
                automatic[expected] += 1
                group = "with_disjunction" if "|" in req["program"] else "without_disjunction"
                automatic_by_syntax[group][full + "/" + expected] += 1
            if full != "unknown":
                totals["supports"] += 1
            if need_counter:
                totals["countermodels"] += 1
            if full == "unknown":
                totals["opposite_model_pairs"] += 1
        outcomes[expected] += 1
        if reply.get("status") == "verified" and expected != "verified":
            totals["false_verifications"] += 1
        failures.update(errors)
        totals["passed" if not errors else "failed"] += 1
    return {"cases_sha256": hashlib.sha256(raw).hexdigest(),
            "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest(),
            "n": len(cases), "passed": totals["passed"], "failed": totals["failed"],
            "false_verifications": totals["false_verifications"], "errors": dict(failures),
            "expected_full": dict(fulls), "expected_status": dict(outcomes),
            "automatic_status_expected": dict(automatic), "automatic_by_syntax": automatic_by_syntax,
            "checks": {k: totals[k] for k in ("supports", "countermodels", "opposite_model_pairs")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path)
    parser.add_argument("--cases", type=Path, help="JSONL input, defaults to stdin")
    parser.add_argument("--out", type=Path, help="new path for aggregate JSON")
    args = parser.parse_args()
    if args.out and args.out.exists():
        raise FileExistsError
    raw = args.cases.read_bytes() if args.cases else sys.stdin.buffer.read()
    result = evaluate(args.driver.resolve(), raw)
    report = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as out:
            print(report, file=out)
    print(report)
    return int(bool(result["failed"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit("STOP: " + type(exc).__name__ + " (private inputs suppressed)")
