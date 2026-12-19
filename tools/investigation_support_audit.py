"""Logbook 316. Use clingo as a counterexample finder on fixed symbolic sources.

Choice atoms model free Boolean assignments, not inference by default negation.
Each rule is an optionally active integrity constraint. A proposed proof fails
if a model survives while the target has the opposite sign. Never print items.
"""
import argparse
import hashlib
import json
from collections import Counter
from itertools import product
from pathlib import Path

import clingo

from investigation_transfer import read_lot, save_new


def atom(name, i):
    return clingo.Function(name, [clingo.Number(i)])


class Counterexamples:
    def __init__(self, row):
        self.target = row["n"] + 1
        self.rules = {sid: clause for sid, *clause in row["rules"]}
        self.switches = {sid: atom("active", i) for i, sid in enumerate(self.rules)}
        self.atoms = {i: atom("p", i) for i in range(1, self.target + 1)}
        self.ctl = clingo.Control(["--models=1", "--warn=none"])
        code = [f"{{p(1..{self.target})}}."]
        for sid, lits in self.rules.items():
            switch = self.switches[sid]
            code.append(f"{{{switch}}}.")
            falsifiers = [("not " if v > 0 else "") + f"p({abs(v)})" for v in lits]
            code.append(f":- {switch}, {', '.join(falsifiers)}.")
        self.ctl.add("base", [], "\n".join(code))
        self.ctl.ground([("base", [])])
        # A separate, exhaustive check evaluates implications as implications.
        self.worlds = []
        for bits in product((False, True), repeat=self.target):
            facts = {i if b else -i for i, b in enumerate(bits, 1)}
            violated = {s for s, clause in self.rules.items()
                        if all(-v in facts for v in clause[:-1]) and clause[-1] not in facts}
            self.worlds.append((facts, violated))

    def exists(self, ids, given):
        if not ids.issubset(self.rules):
            raise ValueError("unregistered source")
        assumptions = [(sw, sid in ids) for sid, sw in self.switches.items()]
        assumptions.extend((self.atoms[abs(v)], v > 0) for v in given)
        witnesses = []

        def capture(model):
            witnesses.append({i if model.contains(a) else -i for i, a in self.atoms.items()})

        result = self.ctl.solve(assumptions=assumptions, on_model=capture)
        if result.unknown or result.interrupted:
            raise RuntimeError("inconclusive clingo search")
        permitted = [facts for facts, violated in self.worlds
                     if not (ids & violated) and given.issubset(facts)]
        if (bool(permitted) != result.satisfiable or bool(witnesses) != bool(permitted)
                or any(w not in permitted for w in witnesses)):
            raise ValueError("countermodel or classification disagrees with direct enumeration")
        return bool(witnesses)


def audit(cases, data):
    counts = Counter()
    by_id = {r["id"]: r for r in data["runs"]}
    if len(by_id) != len(data["runs"]) or set(by_id) != {r["id"] for r in cases}:
        raise ValueError("mismatched dossiers")
    for row in cases:
        verifier = Counterexamples(row)
        complete = set(verifier.rules)
        checks = by_id[row["id"]]["checks"]
        keys = {"base"} | {str(s * a) for s in (-1, 1) for a in range(1, verifier.target)}
        if set(checks) != keys:
            raise ValueError("unexpected set of observations")
        for key, check in checks.items():
            if check["state"] not in ("yes", "no"):
                continue
            counts["proofs"] += 1
            given = set() if key == "base" else {int(key)}
            opposite = -verifier.target if check["state"] == "yes" else verifier.target
            challenge = given | {opposite}
            cited = set(check["sources"])
            if not cited or len(cited) != len(check["sources"]):
                raise ValueError("invalid citation list")
            for ids in (complete, cited):
                if not verifier.exists(ids, given) or verifier.exists(ids, challenge):
                    raise ValueError("initial entailment or consistency failed")
            for sid in sorted(cited):
                counts["deletions"] += 1
                local = cited - {sid}
                counts["rejected_by_nonempty_id_check"] += int(not local)
                if not verifier.exists(local, challenge):
                    raise ValueError("deletion did not break proof")
                counts["countermodels_checked"] += 1
                if verifier.exists(complete - {sid}, challenge):
                    counts["conclusion_lost"] += 1
                else:
                    counts["conclusion_preserved"] += 1
    return dict(counts=counts, distinct_outcomes_observed=bool(
        counts["conclusion_lost"] and counts["conclusion_preserved"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-sha")
    parser.add_argument("--expect-export")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cases, sha = read_lot(args.input)
    raw = args.export.read_bytes()
    export_sha = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw)
    if data["sha256"] != sha:
        raise SystemExit("STOP: unrelated export")
    if args.dry_run:
        print(clingo.__version__, sha, export_sha)
        raise SystemExit
    if (sha != args.expect_sha or export_sha != args.expect_export
            or clingo.__version__ != "5.8.3" or not args.out or args.out.exists()):
        raise SystemExit("STOP: fingerprint, version or destination mismatch")
    result = audit(cases, data)
    result.update(input_sha256=sha, export_sha256=export_sha, clingo=clingo.__version__)
    save_new(args.out, result)
    print(json.dumps(result["counts"], sort_keys=True))
    print("PASS" if result["distinct_outcomes_observed"] else "INCOMPLETE: missing outcome")
