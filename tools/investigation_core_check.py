"""Logbook 311. Diagnostic on seen inputs. No changes to the reference engine."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from investigation_01 import digest, rules

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grandnexus.nexus_logic import ENGINE_VERSION, run  # noqa: E402


OBS = (None, 1, -1, 2, -2)


def literal(i):
    return ("not " if i < 0 else "") + "xyt"[abs(i) - 1]


def truth(mask, obs):
    """The allowed valuations are exactly the set bits. No invocation of G."""
    allowed = {i & 1 for i in range(8) if mask & (1 << i)
               and (obs is None or bool(i & (4 if abs(obs) == 1 else 2)) == (obs > 0))}
    if not allowed:
        return "conflict"
    if len(allowed) == 2:
        return "unknown"
    return "yes" if 1 in allowed else "no"


def choose(states):
    if states[None] != "unknown":
        return None
    best, count = None, 0
    for obs in (1, 2):
        pair = states[obs], states[-obs]
        if "conflict" in pair:
            continue
        score = sum(s in ("yes", "no") for s in pair)
        if score > count:
            best, count = obs, score
    return best


def query(theory, obs, split):
    lines = []
    ids = {}
    for sid, (a, b, t) in theory.items():
        lines.append(f"{literal(-a)} & {literal(-b)} => {literal(t)}.")
        ids[f"s{len(lines)}"] = sid
    if obs is not None:
        lines.append(literal(obs) + ".")
    if split:
        lines.extend(["x | not x.", "y | not y."])
    lines.append("? t.")
    program, verdict = run("\n".join(lines), use_knowledge=False)
    if program.rejections or len(program.questions) != 1:
        raise RuntimeError("STOP: unexpected parse")
    if "limit" in verdict.note or "too many" in verdict.note:
        raise RuntimeError("STOP: resource limit")
    state = "conflict" if verdict.answer == "contradictory" else verdict.answer
    # Ignore all IDs except original rules. The observation is always given,
    # and disjunctions X or not X, Y or not Y impose no classical constraint.
    reduced = 255
    for item in verdict.used:
        if item in ids:
            reduced &= ~(1 << ids[item])
    return state, truth(reduced, obs) == state


def check(split):
    cells, counts = Counter(), Counter()
    for mask in range(256):
        oracle = {obs: truth(mask, obs) for obs in OBS}
        predicted = {}
        theory = rules(mask)
        for obs in OBS:
            state, sufficient = query(theory, obs, split)
            expected = oracle[obs]
            predicted[obs] = state
            cells[f"{expected}->{state}"] += 1
            counts["states"] += 1
            counts["correct"] += state == expected
            if state == expected and state in ("yes", "no"):
                counts["correct_decided"] += 1
                counts["sufficient"] += sufficient
            elif state in ("yes", "no"):
                counts["wrong_decided"] += 1
        counts["choices_correct"] += choose(predicted) == choose(oracle)
    passed = (counts["correct"] == counts["states"] == 1280
              and counts["choices_correct"] == 256
              and counts["correct_decided"] == counts["sufficient"])
    return dict(counts=counts, expected_to_observed=cells, passed=passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--expect-sha")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        print(ENGINE_VERSION, digest())
        sys.exit(0)
    if args.expect_sha != digest() or ENGINE_VERSION != "ref-2.3":
        raise SystemExit("STOP: input or engine mismatch")
    if not args.out or args.out.exists():
        raise SystemExit("STOP: supply a new --out file")
    result = dict(sha256=digest(), engine=ENGINE_VERSION, N0=check(False), N1=check(True))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")
    print(json.dumps(result, sort_keys=True))
    print("PASS" if result["N0"]["passed"] and result["N1"]["passed"]
          else "FAIL: see arm-specific diagnostic counts")
