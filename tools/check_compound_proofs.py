"""Independent checks for compound NX questions and stable premise withdrawals.

    python check_compound_proofs.py path/to/tools/audit_proof.py
    python check_compound_proofs.py path/to/tools/audit_proof.py --cases requests.jsonl

The default is Dot's public two-proof example. Custom inputs are bare
propositions, one statement per line, question last. Standard library only.
Use the companion check_audit_proof.py in the same directory. With a custom
batch only totals and any exact public demo prefix are displayed. No reader or test inputs are modified.
"""
import argparse
import ast
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

from check_audit_proof import Table, batch, check, statement


def demo():
    for omit in ([], ["s1"], ["s1", "s2"]):
        yield {"program": "a.\nb.\na => q.\nb => q.\n? q.", "claim": "yes",
               "used": ["s1", "s3"], "omit": omit}


def formula(expr):
    """Parse only Boolean operators and names. Never execute input."""
    op = expr.strip().replace("&", " and ").replace("|", " or ")
    root = ast.parse(op, mode="eval").body
    names = set()

    def compile_node(node):
        if isinstance(node, ast.Name) and re.fullmatch("[a-z][a-z0-9_]*", node.id):
            names.add(node.id)
            return lambda row: row[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            child = compile_node(node.operand)
            return lambda row: not child(row)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            children = [compile_node(x) for x in node.values]
            combine = all if isinstance(node.op, ast.And) else any
            return lambda row: combine(child(row) for child in children)
        raise ValueError("outside Boolean fragment")

    fn = compile_node(root)
    return fn, names


class CompoundTable(Table):
    def __init__(self, request):
        lines = [x.strip() for x in request["program"].splitlines() if x.strip()]
        if not lines or not all(x.endswith(".") for x in lines) or not lines[-1].startswith("?"):
            raise ValueError("one NX statement per line, question last")
        self.omit = set(request.get("omit", []))
        goal, names = formula(lines[-1][1:-1])
        rules = {"s" + str(i): statement(s[:-1]) for i, s in enumerate(lines[:-1], 1)}
        if not self.omit <= rules.keys():
            raise ValueError("unknown withdrawal")
        self.ids = set(rules) - self.omit
        self.atoms = sorted(names | {a for rule in rules.values() for part in rule for a, _ in part})
        if len(self.atoms) > 12:
            raise ValueError("too many atoms")
        self.rows = []
        for bits in itertools.product((False, True), repeat=len(self.atoms)):
            row = dict(zip(self.atoms, bits))
            violated = {s for s, (body, head) in rules.items() if s in self.ids
                        and all(row[k] == v for k, v in body)
                        and not any(row[k] == v for k, v in head)}
            self.rows.append((violated, goal(row), row))

    def provenance(self, request, reply):
        issues = []
        for key, wanted in (("sources", self.ids), ("omitted", self.omit),
                            ("added", set(reply.get("support") or []) - set(request["used"]))):
            value = reply.get(key)
            if not isinstance(value, list) or set(value) != wanted or len(value) != len(wanted):
                issues.append(key)
        model = reply.get("countermodel")
        broken = next((bad for bad, _, row in self.rows if row == model), set())
        if set(reply.get("broken", [])) != broken:
            issues.append("broken")
        return issues


# Rebuild from retained text, then restore source IDs by position. This
# observes the default claim independently of the auditor's in-place filter.
DEFAULTS = """
import json, sys
from grandnexus.nexus_logic import run
for line in sys.stdin:
    obj = json.loads(line)
    lines = [x.strip() for x in obj["program"].splitlines() if x.strip()]
    refs = {"s"+str(i): text for i,text in enumerate(lines[:-1],1)}
    retained = [s for s in refs if s not in obj.get("omit", [])]
    remap = {"s"+str(i): s for i,s in enumerate(retained,1)}
    p, v = run(chr(10).join([refs[s] for s in retained] + lines[-1:]), use_knowledge=False)
    if p.rejections:
        raise ValueError("invalid input")
    print(json.dumps({"claim":v.answer, "used":[remap.get(s,s) for s in v.used if s != "hypothesis"]}))
"""


def evaluate(driver, raw, show_demo=False):
    cases = [json.loads(x) for x in raw.splitlines() if x.strip()]
    if not cases:
        raise ValueError("missing cases")
    auto = [i for i, c in enumerate(cases) if not {"claim", "used"} <= c.keys()]
    root = driver.parent.parent
    defaults = dict(zip(auto, batch(["-c", DEFAULTS], [cases[i] for i in auto], root))) if auto else {}
    replies = batch([str(driver)], cases, root)
    counts, issues, statuses, truth, automatic, shifts = (Counter() for _ in range(6))
    examples = []
    public = list(demo())
    include_demo = show_demo or cases[:len(public)] == public
    for i, (case, reply) in enumerate(zip(cases, replies)):
        req = {**defaults.get(i, {}), **case}
        table = CompoundTable(req)
        full, status, errors, needs = check(table, req["claim"], req["used"], reply)
        errors.extend(table.provenance(req, reply))
        truth[full] += 1
        statuses[status] += 1
        if i in defaults:
            automatic[full + "/" + status] += 1
        if table.omit:
            counts["with_withdrawal"] += 1
            if set(req["used"]) & table.omit:
                counts["citing_withdrawn"] += 1
        if full == "unknown":
            counts["opposite_model_pairs"] += 1
        else:
            counts["supports"] += 1
            if not errors and reply["support"] == []:
                counts["empty_support_" + full] += 1
        if needs:
            counts["countermodels"] += 1
        if status != "verified" and reply.get("status") == "verified":
            counts["false_verifications"] += 1
        if table.omit and "used" in case and "claim" in case:
            shifts[case["claim"] + "->" + full + "/" + status] += 1
        counts["failed" if errors else "passed"] += 1
        issues.update(errors)
        if include_demo and i < len(public):
            examples.append({k: reply.get(k) for k in ("omitted", "full", "status", "missing", "support")})
    result = {"n": len(cases), "distinct_programs": len({c["program"] for c in cases}),
              "passed": counts["passed"], "failed": counts["failed"], "errors": dict(issues),
              "false_verifications": counts["false_verifications"],
              "expected_full": dict(truth), "expected_status": dict(statuses),
              "automatic_expected": dict(automatic), "explicit_after_withdrawal": dict(shifts),
              "checks": {k: counts[k] for k in ("supports", "empty_support_yes", "empty_support_no",
                          "countermodels", "opposite_model_pairs", "with_withdrawal", "citing_withdrawn")},
              "cases_sha256": hashlib.sha256(raw).hexdigest(),
              "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest()}
    if include_demo:
        result["demo"] = examples
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path)
    parser.add_argument("--cases", type=Path, help="custom JSONL batch instead of public demo")
    parser.add_argument("--out", type=Path, help="new file for aggregate results")
    args = parser.parse_args()
    raw = args.cases.read_bytes() if args.cases else "".join(json.dumps(x) + "\n" for x in demo()).encode()
    if args.out and args.out.exists():
        raise FileExistsError
    result = evaluate(args.driver.resolve(), raw, args.cases is None)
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
