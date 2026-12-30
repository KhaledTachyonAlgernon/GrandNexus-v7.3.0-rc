"""Fourth round of the rule reader: does a retained checklist of conditions prevent wrong assertions?

The third round showed that a small model asserts less wrongly when it sees which questions are still
open (P against D), and that a formula adds nothing to that. But P's list comes from the annotated
tree. Here the list is GrandNexus's own: the conditions read once from the text (rule_bridge.READ),
kept, and shown at every question. The control is one sentence asking for the same check.

    python -B tools/rule_checklist.py run --set S --expect-sha SHA --readings BRIDGE_RUN --out DIR
    python -B tools/rule_checklist.py score --set S --run DIR/run.json --retained RETAINED_RUN

Arms (three draws each, one for the strong model)
  D, P  draws archived by rule_retained.py
  W     D plus one sentence: go through every condition of the text before answering
  Q     W plus the retained checklist
  L     D asked to a stronger model

Rule fixed before the run. Measure on the held-out splits only if, on this set, Q makes fewer wrong
assertions than W (sign test on rules over the three draws, p < 0.05) and keeps at least 98 % of its
right answers. Otherwise stop: a sentence is enough, or nothing helps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule_bridge as rb  # noqa: E402
import rule_reader as rr  # noqa: E402
import rule_retained as rt  # noqa: E402

STRONG = "claude-sonnet-5-6"
SENTENCE = """Before answering, go through every condition of the rule text in turn: met, not met, or not said by
the facts. Never count a condition as met because it is likely.
"""
LIST = """"checklist" gives the conditions noted when this rule text was first read. It may be incomplete.
"""
WARNED = rr.DIRECT.replace("Return only", SENTENCE + "Return only")
LISTED = rr.DIRECT.replace("Return only", SENTENCE + LIST + "Return only")


def run(items, readings, call, strong):
    base = {t["id"]: dict(rule=t["rule"], question=t["question"]) for t in items}
    kept = {i: [c["ask"] for c in readings[i]["conditions"]] for i in base}
    states = [((t["id"], n), s["facts"]) for t in items for n, s in enumerate(t["states"])]
    plain = [(k, dict(base[k[0]], facts=rr.facts_text(f))) for k, f in states]
    listed = [(k, dict(p, checklist=kept[k[0]])) for k, p in plain]
    draws = {"L1": rt.ask(strong, "l1_", rr.DIRECT, plain)}
    for n in rt.DRAWS:
        draws[f"W{n}"] = rt.ask(call, f"w{n}_", WARNED, plain)
        draws[f"Q{n}"] = rt.ask(call, f"q{n}_", LISTED, listed)
    return {a: [[*k, v] for k, v in sorted(r.items())] for a, r in draws.items()}


def table(items, draws):
    said = {a: {(i, s): v for i, s, v in r} for a, r in draws.items()}
    rows = []
    for t in items:
        ids = {q: f for f, q in rb.questions(t).items()}
        for n, s in enumerate(t["states"]):
            rows.append(dict(tree=t["id"], gold=s["gold"], known={ids[q]: a for q, a in s["facts"]},
                             **{a: r[t["id"], n] for a, r in said.items()}))
    return rows


def score(rows, arms):
    out = {}
    for a, names in arms.items():
        k = len(names)
        wrong = [sum(rt.is_wrong(r, n) for r in rows) for n in names]
        moved = [rt.withdrawn(rows, n) for n in names]
        out[a] = dict(wrong=wrong, right=[sum(r[n] == r["gold"] for r in rows) for n in names],
                      asserted=[sum(r[n] != "unknown" for r in rows) for n in names],
                      wrong_when_unknown=[sum(rt.is_wrong(r, n) and r["gold"] == "unknown" for r in rows) for n in names],
                      withdrawn=moved, mean_wrong=round(sum(wrong) / k, 1))
    pairs = {f"{x}_vs_{y}": rt.tree_test(rows, arms[x], arms[y])
             for x, y in (("Q", "W"), ("Q", "D"), ("W", "D"), ("Q", "P")) if x in arms and y in arms}
    gate = None
    if {"Q", "W"} <= set(arms):
        fewer = pairs["Q_vs_W"]["fewer_wrong"]
        gate = bool(fewer["plus"] > fewer["minus"] and fewer["p"] < .05
                    and sum(out["Q"]["right"]) >= .98 * sum(out["W"]["right"]))
    return dict(states=len(rows), arms=out, paired=pairs, go_to_held_out=gate)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("run", "score"))
    for name in ("--set", "--expect-sha", "--readings", "--out", "--run", "--retained"):
        p.add_argument(name, required=name == "--set")
    args = p.parse_args()
    items = json.loads(Path(args.set).read_text(encoding="utf-8"))
    sha = rr.digest(items)
    if args.command == "run":
        if not (args.out and args.readings) or sha != args.expect_sha:
            p.error("--out, --readings and --expect-sha are required; set sha is " + sha)
        source = json.loads(Path(args.readings).read_text(encoding="utf-8"))
        if source["set_sha"] != sha:
            p.error("the readings belong to another set")
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            call, strong = rr.Cli(out), rr.Cli(out, model=STRONG)
            draws = run(items, source["readings"]["a"], call, strong)
        except rr.Stop as exc:
            sys.exit("STOP " + str(exc))
        code = "".join(hashlib.sha256(Path(m.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:8]
                       for m in (sys.modules[__name__], rt, rb, rr))
        args.run = str(out / "run.json")
        Path(args.run).write_text(json.dumps(dict(set_sha=sha, code_sha=code, models=[rr.MODEL, STRONG], draws=draws,
                                                  calls=call.log + strong.log), indent=1), encoding="utf-8", newline="\n")
    result = json.loads(Path(args.run).read_text(encoding="utf-8"))
    if result["set_sha"] != sha:
        p.error("this run used another set")
    draws = dict(result["draws"])
    if args.retained:
        old = json.loads(Path(args.retained).read_text(encoding="utf-8"))
        if old["set_sha"] != sha:
            p.error("the archived draws belong to another set")
        draws.update({a + n: d[a] for n, d in old["draws"].items() for a in "DP"})
    arms = {}
    for a in sorted(draws):
        arms.setdefault(a[0], []).append(a)
    rows = table(items, draws)
    sound = {t["id"] for t in items if not rb.degenerate(t)}
    stages = {}
    for c in result["calls"]:
        s = stages.setdefault(c["stage"][0], [0, 0])
        s[0], s[1] = s[0] + 1, s[1] + (c["tokens_out"] or 0)
    print(json.dumps(dict(set=sha, code=result["code_sha"], all=score(rows, arms),
                          coherent_gold=score([r for r in rows if r["tree"] in sound], arms),
                          calls_and_tokens_out=stages, unparsed_calls=sum(not c["parsed"] for c in result["calls"]))))


if __name__ == "__main__":
    main()
