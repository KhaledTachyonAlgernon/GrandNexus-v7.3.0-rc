"""Logbook 320. Rebuild after one source withdrawal, retaining the observation."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from investigation_certify import ENGINE_VERSION, Uncertified, certify, split_cases
from investigation_transfer import read_lot, save_new


def rebuild(cases, data):
    originals = {row["id"]: row for row in cases}
    runs, transitions = [], Counter()
    stopped = stale = errors = 0
    for previous in data["runs"]:
        row = originals[previous["id"]]
        n = row["n"]
        theory = {sid: tuple(body) for sid, *body in row["rules"]}
        for key, proof in previous["checks"].items():
            obs = None if key == "base" else int(key)
            for withdrawn in proof["sources"]:
                remaining = theory.copy()
                remaining.pop(withdrawn)
                try:
                    result = certify(remaining, split_cases(remaining, n), n, obs)
                except Uncertified:
                    result = dict(state="uncertified", sources=[], models=[])
                errors += result["state"] == "uncertified" or withdrawn in result["sources"]
                runs.append(dict(id=row["id"], key=key, withdrawn=withdrawn, **result))
                transitions[proof["state"] + "->" + result["state"]] += 1
                stopped += result["state"] == "unknown"
                stale += result["state"] == proof["state"]
    summary = dict(n=len(runs), transitions=transitions, errors=errors,
                   unknown_control_state_agreement=stopped, stale_control_state_agreement=stale)
    return dict(summary=summary, runs=runs)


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
    if data["sha256"] != sha or ENGINE_VERSION != data["engine"]:
        raise SystemExit("STOP: unrelated export or engine")
    if args.dry_run:
        print(ENGINE_VERSION, sha, export_sha)
        raise SystemExit
    if (sha != args.expect_sha or export_sha != args.expect_export
            or not args.out or args.out.exists()):
        raise SystemExit("STOP: fingerprint or destination mismatch")
    result = rebuild(cases, data)
    if (hashlib.sha256(args.input.read_bytes()).hexdigest() != sha
            or args.export.read_bytes() != raw):
        raise SystemExit("STOP: input changed")
    result.update(input_sha256=sha, export_sha256=export_sha, engine=ENGINE_VERSION)
    save_new(args.out, result)
    print(json.dumps(result["summary"], sort_keys=True))
    if result["summary"]["errors"] or result["summary"]["n"] != 337:
        raise SystemExit("FAIL: invalid reconstruction")
    print("Export complete. Independent audit required.")
