"""Independent, paired English-to-NX omission checker. Python standard library.

python check_translation.py --cases items.jsonl --key key.jsonl --out totals.json \
    -- python -B tools/audit_translation.py

Items: source, program, claim, used. Keys kept separately in the same order:
group, style, kind, reference (the complete NX program), changed (Boolean
author cross-check). One ground signed Horn statement per line, question
last. Only the four public fields go to the child. No reference answer,
lexicon, grouping or file path is supplied to the reader. Aggregate-only.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import sys


class Invalid(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def lit(text):
    m = re.fullmatch(r"(not\s+)?([a-z][a-z0-9_]*)", text.strip())
    require(m, "bad literal")
    return m[2], not m[1]


def read_program(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    require(lines and lines[-1].startswith("?") and all(s.endswith(".") for s in lines),
            "expected one statement per line and a final question")
    clauses = {}
    for i, line in enumerate(lines[:-1], 1):
        left, op, right = line[:-1].rpartition("=>")
        body = tuple(lit(x) for x in left.split("&")) if op else ()
        clauses["s" + str(i)] = body, lit(right)
    return clauses, lit(lines[-1][1:-1])


def consequence(clauses, goal):
    # No proof search or closed-world assumption. Evaluate every assignment.
    atoms = sorted({a for body, head in clauses for a, _ in (*body, head)} | {goal[0]})
    require(len(atoms) <= 12, "outside the bounded fragment")
    signs = set()
    for bits in product((False, True), repeat=len(atoms)):
        row = dict(zip(atoms, bits))
        if any(all(row[k] == v for k, v in body) and row[h] != value
               for body, (h, value) in clauses):
            continue
        signs.add(row[goal[0]] == goal[1])
    if not signs:
        return "contradictory"
    if len(signs) == 2:
        return "unknown"
    return "yes" if True in signs else "no"


def load_lines(path):
    raw = path.read_bytes()
    return [json.loads(s) for s in raw.splitlines() if s.strip()], sha256(raw).hexdigest()


def prepare(items, keys):
    require(len(items) == len(keys) and items, "input/key length mismatch")
    gold = []
    groups = defaultdict(list)
    for i, (x, y) in enumerate(zip(items, keys)):
        require(set(x) == {"source", "program", "claim", "used"}, "unexpected reader field")
        original, goal = read_program(x["program"])
        reference, target = read_program(y["reference"])
        require(goal == target, "different questions")
        require(set(x["used"]) <= original.keys(), "dangling citation")
        before = consequence(list(original.values()), goal)
        proof = consequence([original[s] for s in x["used"]], goal)
        require(before == proof == x["claim"] and before in ("yes", "no"), "invalid initial proof")
        after = consequence(list(reference.values()), goal)
        require((before != after) is y["changed"], "reference/author disagreement")
        gold.append(after)
        groups[y["group"]].append(i)
    for ids in groups.values():
        signatures = {(items[i]["program"], items[i]["claim"], tuple(items[i]["used"])) for i in ids}
        require(len(signatures) == 1, "unmatched initial proof")
        require(len({items[i]["source"] for i in ids}) == len(ids), "duplicate source")
    return gold, groups


def lexical(item):
    # Deliberately crude baseline. Ignore the initial name and basic function
    # words. Flag any remaining token absent from the candidate program.
    words = re.findall(r"[a-z]+", item["source"].lower())
    known = set(re.findall(r"[a-z]+", item["program"].lower()))
    skip = set("a an the is are if then every everyone who and not".split())
    return "fragile" if set(words) - {words[0]} - known - skip else "stable"


def send(cmd, items):
    data = b"".join((json.dumps(x, ensure_ascii=True) + "\n").encode() for x in items)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    child = subprocess.run(cmd, input=data, capture_output=True, timeout=100, check=True, env=env)
    replies = [json.loads(s) for s in child.stdout.splitlines() if s.strip()]
    require(len(replies) == len(items), "missing or extra responses")
    for x, r in zip(items, replies):
        require(isinstance(r, dict) and r.get("status") in
                ("stable", "fragile", "review", "invalid_proof"), "bad response")
        require(r.get("after") in (None, "yes", "no", "unknown", "contradictory")
                and isinstance(r.get("gaps"), list), "bad after or gaps")
    return replies


def score(labels, idx, changed):
    hits = Counter(("changed" if changed[i] else "unchanged", labels[i]) for i in idx)
    return {
        "n": len(idx), "changed": sum(changed[i] for i in idx),
        "detected": hits["changed", "fragile"], "false_assurance": hits["changed", "stable"],
        "right_stable": hits["unchanged", "stable"], "false_alarm": hits["unchanged", "fragile"],
        "review_changed": hits["changed", "review"], "review_unchanged": hits["unchanged", "review"],
        "invalid_proof": sum(labels[i] == "invalid_proof" for i in idx),
        "right": hits["changed", "fragile"] + hits["unchanged", "stable"]
    }


def evaluate(items, keys, gold, groups, replies):
    idx = list(range(len(items)))
    labels = [r["status"] for r in replies]
    changed = [after != x["claim"] for x, after in zip(items, gold)]
    methods = {"reader": labels, "unseen_word": [lexical(x) for x in items],
               "trust_initial": ["stable"] * len(items)}
    def correct(ls, i):
        return ls[i] == ("fragile" if changed[i] else "stable")
    def breakdown(fields):
        return {key:score(labels, [i for i in idx if fields[i] == key], changed)
                for key in sorted(set(fields))}
    def compare(other):
        return dict(Counter("tie" if correct(labels,i) == correct(other,i)
                            else "reader_only" if correct(labels,i) else "baseline_only" for i in idx))
    evidence = Counter()
    for i, r in enumerate(replies):
        evidence["initial_mismatch"] += r.get("before") != items[i]["claim"]
        evidence["after_supplied"] += r.get("after") is not None
        evidence["after_exact"] += r.get("after") == gold[i]
        evidence["after_exact_on_changed"] += changed[i] and r.get("after") == gold[i]
        evidence["after_asserted_wrong"] += r.get("after") in ("yes", "no") and r["after"] != gold[i]
        if r["gaps"]:
            evidence["flagged_faithful" if keys[i]["kind"] == "faithful" else "flagged_omission"] += 1
    return {"n": len(items), "distinct_programs": len(groups),
            "exact_groups": {k:sum(all(correct(ls,i) for i in ids) for ids in groups.values())
                             for k,ls in methods.items()},
            "methods": {k:score(ls, idx, changed) for k,ls in methods.items()},
            "paired_vs_unseen_word": compare(methods["unseen_word"]),
            "by_style": breakdown([x["style"] for x in keys]),
            "by_omission": breakdown([x["kind"] for x in keys]),
            "by_reference_verdict": breakdown(gold), "reader_output": dict(evidence)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    items, a = load_lines(args.cases)
    keys, b = load_lines(args.key)
    gold, groups = prepare(items, keys)
    report = {"input_sha256": a, "key_sha256": b, "n": len(items),
              "changes": sum(v != x["claim"] for x,v in zip(items,gold)), "groups": len(groups)}
    if args.dry_run:
        print(json.dumps(report))
        return
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    require(cmd and args.out and not args.out.exists(), "missing reader or output path already used")
    if Path(cmd[-1]).is_file():
        report["reader_sha256"] = sha256(Path(cmd[-1]).read_bytes()).hexdigest()
    result = evaluate(items, keys, gold, groups, send(cmd, items))
    report.update(result)
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    print(json.dumps(result["methods"]))


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        sys.exit("STOP: " + str(exc))
    except Exception as exc:
        sys.exit("STOP: " + type(exc).__name__ + " (private details withheld)")
