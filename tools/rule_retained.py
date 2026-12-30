"""Third round of the rule reader: one retained formula against repeated direct answers.

The bridge round left the simplest formal arm ahead: read the rule once as a formula over the facts
a user can give, keep it, and compute every later answer. Two controls were missing. The formula
sees which facts may be given, the direct arm did not. A single draw of the direct arm moved from 15
to 31 wrong assertions on identical prompts. Here every arm is drawn three times.

    python -B tools/rule_retained.py run --set set.json --expect-sha SHA --out DIR
    python -B tools/rule_retained.py score --set set.json --run DIR/run.json
    python -B tools/rule_retained.py verdict --set set.json --run DIR/run.json   (criteria of LOGBOOK 347)

Arms, each drawn three times with the same model
  D   direct answer from the rule and the facts given
  P   the same, also shown the questions not answered yet (the information the formula has)
  F   one formula over the possible facts, then a truth table for every state
  T   one formula for yes and one for no, each only as far as the text supports it, decided by NX
  L   one draw of D with a stronger model (only in the confirmation run)
  AND, OR   no reading at all: every possible fact must be yes, or any one of them
Dmaj, Pmaj, Fmaj, Tmaj: majority of the three draws, unknown without a majority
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

DRAWS = (1, 2, 3)
ARMS = ("D", "P", "F", "T")

INFORMED = rr.DIRECT.replace("Return only", """"not_answered" lists questions the person has not answered yet: they may or may not matter.
Return only""")

TWO_SIDED = """Each entry has a rule text, a question about somebody's own case and a list of facts, each one a
yes/no question that person may have answered. Write two formulas over the fact ids with & (and),
| (or), ! (not) and parentheses:
- "yes_if": when it is true, the text supports the answer yes
- "no_if": when it is true, the text supports the answer no
Judge each side from the text alone. One side is the exact opposite of the other only if the text
settles both. Use the word other for a requirement of the text that no fact settles, and null for a
side the text never supports.
Return only a JSON object {entry id: {"yes_if": "...", "no_if": "..."}}.
"""


def run(items, call, arms="DPFT", strong=None, size=8, draws=DRAWS):
    by = {t["id"]: t for t in items}
    base = {i: dict(rule=t["rule"], question=t["question"]) for i, t in by.items()}
    asked = {i: rb.questions(t) for i, t in by.items()}
    states = [((i, n), s["facts"]) for i, t in by.items() for n, s in enumerate(t["states"])]
    plain = [(k, dict(base[k[0]], facts=rr.facts_text(f))) for k, f in states]
    informed = [(k, dict(base[k[0]], facts=rr.facts_text(f),
                         not_answered=[q for q in asked[k[0]].values() if q not in dict(map(tuple, f))]))
                for k, f in states]
    entries = [(i, dict(base[i], facts=asked[i])) for i in by]
    out = {}
    for n in draws:
        said = {}
        if "D" in arms:
            said["D"] = rr.ask_direct(call, f"d{n}_", plain, size)
        if "P" in arms:
            said["P"] = ask(call, f"p{n}_", INFORMED, informed, size)
        if n == 1 and strong:
            said["L"] = rr.ask_direct(strong, "l1_", plain)
        row = {a: [[*k, v] for k, v in sorted(r.items())] for a, r in said.items()}
        for a, header in (("F", rb.DIRECT_FORMULA), ("T", TWO_SIDED)):
            if a in arms:
                row[a] = call(f"{a.lower()}{n}", header, entries, 4)
        out[str(n)] = row
    return dict(draws=out)


def ask(call, stage, header, entries, size=8, pick=lambda v: v):
    """rule_reader.ask_direct with another header."""
    groups, replies = {}, {}
    for c in rr.spread(entries, size):
        groups.setdefault(len(c), []).extend(c)
    for width, group in sorted(groups.items()):
        replies.update(call(f"{stage}{width}", header, group, width))
    return {k: rr.say(pick(v)) for k, v in replies.items()}


def one_formula(raw, facts):
    f = rb.definition(raw.get("yes_if") if isinstance(raw, dict) else None, facts)
    return lambda known: rr.table(f, {k: v for k, v in known.items() if k in rr.atoms(f)})


def two_formulas(raw, facts):
    """Positive and negative rules without any converse. Both sides at once is a conflict: unknown."""
    rules = []
    for key, head in (("yes_if", "granted"), ("no_if", "not granted")):
        text = raw.get(key) if isinstance(raw, dict) else None
        if text:
            f = rb.rename(rb.definition(text, facts), {"other": "other_" + key})
            rules += [" & ".join(rr.literal(k, v) for k, v in p.items()) + f" => {head}." for p in rr.primes(f, "yes")]

    def decide(known):
        lines = rules + [rr.literal(k, v) + "." for k, v in sorted(known.items())] + ["? granted."]
        answer = rr.decide(rr.parse("\n".join(lines))).answer
        return answer if answer in rr.VALUES else "unknown"
    return decide


def answers(items, result):
    rows = []
    said = {(n, a): {(i, s): v for i, s, v in d[a]} for n, d in result["draws"].items() for a in "DPL" if a in d}
    for t in items:
        i, asked = t["id"], rb.questions(t)
        ids = {q: f for f, q in asked.items()}
        ready = {(n, a): make(d[a].get(i), asked) for n, d in result["draws"].items()
                 for a, make in (("F", one_formula), ("T", two_formulas)) if a in d}
        for s, state in enumerate(t["states"]):
            known = {ids[q]: rr.VALUES[a] for q, a in state["facts"]}
            row = dict(tree=i, state=s, gold=state["gold"], known=known)
            row.update({a + n: v[i, s] for (n, a), v in said.items()})
            row.update({a + n: f(known) for (n, a), f in ready.items()})
            for name, text in (("AND", " & ".join(asked)), ("OR", " | ".join(asked))):
                row[name] = one_formula(dict(yes_if=text), asked)(known)
            for a in ARMS:
                votes = [row[a + n] for n in result["draws"] if a + n in row]
                if votes:
                    row[a + "maj"] = max(set(votes), key=votes.count) if len(set(votes)) < 3 else "unknown"
            rows.append(row)
    return rows


def is_wrong(row, arm):
    return row[arm] != "unknown" and row[arm] != row["gold"]


def withdrawn(rows, arm):
    """Gold-free: asserted answers that change once one more fact is added, over all such pairs."""
    trees, pairs, bad = {}, 0, 0
    for r in rows:
        trees.setdefault(r["tree"], []).append(r)
    for group in trees.values():
        for a in group:
            for b in group:
                if len(b["known"]) == len(a["known"]) + 1 and a["known"].items() <= b["known"].items() \
                        and a[arm] != "unknown":
                    pairs += 1
                    bad += b[arm] != a[arm]
    return [bad, pairs]


def tree_test(rows, ones, twos):
    """Per tree, summed over draws: fewer wrong assertions, more right answers. Exact sign tests."""
    out = {}
    for name, f in (("fewer_wrong", lambda r, a: -is_wrong(r, a)), ("more_right", lambda r, a: r[a] == r["gold"])):
        per = {}
        for r in rows:
            per[r["tree"]] = per.get(r["tree"], 0) + sum(f(r, a) for a in ones) - sum(f(r, a) for a in twos)
        plus, minus = sum(v > 0 for v in per.values()), sum(v < 0 for v in per.values())
        out[name] = dict(plus=plus, minus=minus, p=round(rr.sign_test(plus, minus), 5))
    return out


def score(rows, draws=("1", "2", "3")):
    draws = [n for n in draws if any(a + n in rows[0] for a in ARMS)]
    def line(arm):
        said = sum(r[arm] != "unknown" for r in rows)
        wrong = sum(is_wrong(r, arm) for r in rows)
        return dict(right=sum(r[arm] == r["gold"] for r in rows), decided_right=said - wrong, wrong=wrong,
                    wrong_when_unknown=sum(is_wrong(r, arm) and r["gold"] == "unknown" for r in rows),
                    wrong_rate=round(wrong / max(1, said), 4), withdrawn=withdrawn(rows, arm))
    present = [a for a in ARMS if a + "1" in rows[0]]
    arms = {a + n: line(a + n) for a in present for n in (*draws, "maj")}
    arms.update({a: line(a) for a in ("L1", "AND", "OR") if a in rows[0]})
    moved = {a: sum(len({r[a + n] for n in draws}) > 1 for r in rows) for a in present}
    all_of = {a: [a + n for n in draws] for a in ARMS}
    tests = {f"{x}_vs_{y}": tree_test(rows, all_of[x], all_of[y]) for x, y in
             (("F", "D"), ("F", "P"), ("P", "D"), ("T", "F"), ("T", "P")) if {x, y} <= set(present)}
    tests.update({f"{x}maj_vs_{y}maj": tree_test(rows, [x + "maj"], [y + "maj"]) for x, y in
                  (("F", "D"), ("F", "P"), ("T", "F"), ("T", "P")) if {x, y} <= set(present)})
    return dict(states=len(rows), trees=len({r["tree"] for r in rows}),
                decidable=sum(r["gold"] != "unknown" for r in rows), arms=arms, states_that_moved=moved, paired=tests)


MARGIN = .03


def margin(rows, one, two, f, samples=10000, seed=347):
    """Difference per state, 95 % bootstrap interval over rules."""
    import random
    per = {}
    for r in rows:
        d = per.setdefault(r["tree"], [0, 0])
        d[0] += sum(f(r, a) for a in one) / len(one) - sum(f(r, a) for a in two) / len(two)
        d[1] += 1
    trees, rng, draws = list(per.values()), random.Random(seed), []
    for _ in range(samples):
        pick = rng.choices(trees, k=len(trees))
        draws.append(sum(d for d, _ in pick) / sum(n for _, n in pick))
    draws.sort()
    return [round(v, 4) for v in (sum(d for d, _ in trees) / sum(n for _, n in trees),
                                  draws[int(.025 * samples)], draws[int(.975 * samples) - 1])]


def verdict(items, result):
    """Criteria of LOGBOOK 347, written before the held-out run."""
    rows, d = answers(items, result), {a: [a + n for n in result["draws"]] for a in "DPF"}
    def right(r, a):
        return r[a] == r["gold"]
    formulas = [(r.get(t["id"]), rb.questions(t)) for x in result["draws"].values() for r in [x["F"]] for t in items]
    read = sum(isinstance(v, dict) and rb.definition(v.get("yes_if"), q) != ("atom", "other") for v, q in formulas)
    tokens = {a: sum(c["tokens_out"] or 0 for c in result["calls"] if c["stage"][0] == a.lower()) for a in "DPF"}
    wrong_p, right_p = margin(rows, d["F"], d["P"], is_wrong), margin(rows, d["F"], d["P"], right)
    fewer = tree_test(rows, d["F"], d["D"])["fewer_wrong"]
    naive = max(("AND", "OR"), key=lambda a: sum(right(r, a) for r in rows))
    beats = tree_test(rows, d["F"], [naive] * len(d["F"]))["more_right"]
    checks = dict(
        A_fewer_wrong_than_direct=fewer["plus"] > fewer["minus"] and fewer["p"] < .05,
        B_not_worse_than_informed=wrong_p[2] <= MARGIN and right_p[1] >= -MARGIN,
        C_half_the_output=tokens["F"] <= .5 * tokens["P"],
        D_more_right_than_no_reading=beats["plus"] > beats["minus"] and beats["p"] < .05,
        E_formulas_read=read >= .95 * len(formulas))
    return dict(PASS=all(checks.values()), checks=checks, F_vs_D=fewer, F_minus_P_wrong=wrong_p,
                F_minus_P_right=right_p, naive=naive, F_vs_naive=beats, tokens_out=tokens,
                formulas=[read, len(formulas)],
                always_unknown_right=sum(r["gold"] == "unknown" for r in rows))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("run", "score", "verdict"))
    p.add_argument("--set", required=True)
    p.add_argument("--expect-sha")
    p.add_argument("--out")
    p.add_argument("--run")
    p.add_argument("--arms", default="DPFT")
    p.add_argument("--size", type=int, default=8, help="direct questions per call, never two of one rule")
    p.add_argument("--draws", type=int, default=3)
    p.add_argument("--strong", help="also draw D once with this model")
    args = p.parse_args()
    items = json.loads(Path(args.set).read_text(encoding="utf-8"))
    if args.command == "run":
        if not args.out or rr.digest(items) != args.expect_sha:
            p.error("--out and --expect-sha are required; set sha is " + rr.digest(items))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            call = rr.Cli(out)
            strong = rr.Cli(out, model=args.strong) if args.strong else None
            result = run(items, call, args.arms, strong, args.size, DRAWS[:args.draws])
        except rr.Stop as exc:
            sys.exit("STOP " + str(exc))
        code = "".join(hashlib.sha256(Path(f).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:8]
                       for f in (__file__, rb.__file__, rr.__file__))
        result.update(set_sha=rr.digest(items), code_sha=code, model=rr.MODEL, strong=args.strong, size=args.size,
                      calls=call.log + (strong.log if strong else []))
        args.run = str(out / "run.json")
        Path(args.run).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    result = json.loads(Path(args.run).read_text(encoding="utf-8"))
    if result["set_sha"] != rr.digest(items):
        p.error("this run used another set")
    if args.command == "verdict":
        print(json.dumps(verdict(items, result), indent=1))
        return
    rows = answers(items, result)
    sound = {t["id"] for t in items if not rb.degenerate(t)}
    calls = result["calls"]
    print(json.dumps({"set": result["set_sha"], "code": result["code_sha"], "all": score(rows),
                      "coherent_gold": score([r for r in rows if r["tree"] in sound]),
                      "calls": {a: sum(c["stage"][0] == a for c in calls) for a in "dpftl"},
                      "tokens_out": {a: sum(c["tokens_out"] or 0 for c in calls if c["stage"][0] == a) for a in "dpftl"},
                      "questions_per_call": result.get("size", 8),
                      "unparsed_calls": sum(not c["parsed"] for c in calls)}))


if __name__ == "__main__":
    main()
