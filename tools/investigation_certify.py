"""Investigation 02 / logbook 313. Offline certification, no runtime hooks.

For one object, an input clause (a,b,...,head) means -a & -b & ... => head.
Atoms 1..n are possible observation inputs. Atom n+1 is the target and is
never assigned as a case assumption. Clause IDs are opaque source IDs.
The harness supplies the old development theories. Only the harness sees masks.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from investigation_01 import digest, refutation, rules

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grandnexus.nexus_logic import ENGINE_VERSION, parse, parse_literal  # noqa: E402
from grandnexus.nexus_logic.core import Engine  # noqa: E402

SIGNS = {"base": None, "X0": -1, "X1": 1, "Y0": -2, "Y1": 2}
DECISIVE = {"yes", "no"}


class Uncertified(Exception):
    """Stop the entire decision. Never reinterpret a technical failure as unknown."""


@dataclass(frozen=True)
class Case:
    context: tuple[int, ...]
    state: str
    used: frozenset[int]


def literal(value):
    return ("not " if value < 0 else "") + f"p{abs(value)}"


def compile_rules(theory, n):
    """The fragment has ground inputs and one signed target as head."""
    lines, original = [], {}
    for sid, clause in theory.items():
        if (type(sid) is not int or not clause
                or any(type(v) is not int or not 1 <= abs(v) <= n + 1 for v in clause)
                or abs(clause[-1]) != n + 1
                or any(abs(v) > n for v in clause[:-1])
                or len({abs(v) for v in clause}) != len(clause)):
            raise Uncertified("unsupported source or clause")
        body = " & ".join(literal(-v) for v in clause[:-1])
        head = literal(clause[-1])
        lines.append(f"{body} => {head}." if body else f"{head}.")
        original[f"s{len(lines)}"] = sid
    lines.append(f"? {literal(n + 1)}.")
    prog = parse("\n".join(lines))
    if prog.rejections or len(prog.questions) != 1 or prog.n_statements != len(theory):
        raise Uncertified("incomplete parse")
    return prog, original


def split_cases(theory, n, *, max_cases=256, max_facts=50000):
    """One fresh engine per assignment. Keep a trace even for rejected cases."""
    if type(n) is not int or n < 1 or n > 8 or 2 ** n > max_cases:
        raise Uncertified("case budget or scope exceeded")
    prog, original = compile_rules(theory, n)
    traces = []
    for bits in product((False, True), repeat=n):
        ctx = tuple(i if bit else -i for i, bit in enumerate(bits, start=1))
        facts = [parse_literal(literal(v)) for v in ctx]
        engine = Engine(prog, use_knowledge=False, extra_facts=facts,
                        max_facts=max_facts, reductio=False)
        if engine.overflow or engine.pending:
            raise Uncertified("incomplete leaf")
        verdict = engine.answer()
        if verdict.answer not in ("yes", "no", "contradictory", "unknown"):
            raise Uncertified("unrecognized engine response")
        used = set(verdict.used) - {"hypothesis"}
        if not used.issubset(original):
            raise Uncertified("unmapped rule")
        state = "conflict" if verdict.answer == "contradictory" else verdict.answer
        traces.append(Case(ctx, state, frozenset(original[s] for s in used)))
    return traces


def checked_sources(theory, candidates, assumptions):
    """Discharge case hypotheses globally. No rule outside the trace may be added."""
    if not candidates.issubset(theory):
        raise Uncertified("unregistered support")
    support = {s: theory[s] for s in sorted(candidates)}
    if refutation(support, assumptions) is None:
        raise Uncertified("insufficient global support")
    # Entailment is monotone. A single deletion pass gives inclusion minimality.
    for sid in list(support):
        clause = support.pop(sid)
        if refutation(support, assumptions) is None:
            support[sid] = clause
    return sorted(support)


def model_id(theory, ctx, target):
    facts = set(ctx) | {target}
    if not all(facts.intersection(clause) for clause in theory.values()):
        raise Uncertified("inconsistent witness")
    code = 0
    for v in (*ctx, target):
        code = 2 * code + int(v > 0)
    return code


def certify(theory, cases, n, observation=None):
    """Use only the observed fact globally. None includes an explicit refusal."""
    if observation is not None and (type(observation) is not int or not 1 <= abs(observation) <= n):
        raise Uncertified("inadmissible observation")
    target = n + 1
    contexts, sources, witnesses = set(), set(), {}
    for case in cases:
        ctx = case.context
        if tuple(map(abs, ctx)) != tuple(range(1, n + 1)) or ctx in contexts:
            raise Uncertified("invalid or duplicate context")
        contexts.add(ctx)
        if observation is not None and observation not in ctx:
            continue
        sources.update(case.used)  # includes the reasons for eliminated contexts
        if case.state not in ("yes", "no", "unknown", "conflict"):
            raise Uncertified("invalid case state")
        for polarity, sign in (("no", -target), ("yes", target)):
            if case.state in ("unknown", polarity) and polarity not in witnesses:
                witnesses[polarity] = model_id(theory, ctx, sign)
    if len(contexts) != 2 ** n:
        raise Uncertified("missing context")
    if len(witnesses) == 2:
        return dict(state="unknown", sources=[], models=[witnesses["no"], witnesses["yes"]])
    state = next(iter(witnesses), "conflict")
    assumptions = () if observation is None else (observation,)
    if state in DECISIVE:
        assumptions += (-target if state == "yes" else target,)
    evidence = checked_sources(theory, sources, assumptions)
    return dict(state=state, sources=evidence, models=[])


def select(theory, **limits):
    """Frozen two-property policy. Reuse the same four traces across all checks."""
    cases = split_cases(theory, 2, **limits)
    checks = {name: certify(theory, cases, 2, obs) for name, obs in SIGNS.items()}
    choice, score = None, 0
    if checks["base"]["state"] == "unknown":
        for prop in ("X", "Y"):
            states = [checks[prop + b]["state"] for b in "01"]
            if "conflict" in states:
                continue
            gain = sum(s in DECISIVE for s in states)
            if gain > score:
                choice, score = prop, gain
    return dict(choice=choice, checks=checks)


def measure():
    runs, states, choices, failures = [], Counter(), Counter(), Counter()
    for mask in range(256):
        try:
            row = select(rules(mask))
        except Uncertified as err:
            failures[str(err)] += 1
            row = dict(choice=None, checks={}, error=str(err))
        runs.append(dict(mask=mask, **row))
        choices[row["choice"] or "none"] += 1
        states.update(c["state"] for c in row["checks"].values())
    summary = dict(bases=len(runs), states=states, choices=choices, uncertified=failures)
    return dict(engine=ENGINE_VERSION, sha256=digest(), summary=summary, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--expect-sha")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        print(ENGINE_VERSION, digest())
        return
    if args.expect_sha != digest() or ENGINE_VERSION != "ref-2.3":
        raise SystemExit("STOP: fingerprint or engine mismatch")
    if not args.out or args.out.exists():
        raise SystemExit("STOP: provide a new --out file")
    data = measure()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, sort_keys=True, separators=(",", ":"))
        out.write("\n")
    print(json.dumps(data["summary"], sort_keys=True))
    if data["summary"]["uncertified"]:
        raise SystemExit("FAIL: uncertified rows")
    print("Export complete. Independent audit required.")


if __name__ == "__main__":
    main()
