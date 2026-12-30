"""Second round of the rule reader: link facts to conditions by definitions, not by equivalence.

Development finding (dev1): with a capable reader the formula is rarely wrong. What fails is the
link between a user's fact and a condition of the text when one covers only part of the other
("they died before April 2016" against "died before April 2016 and would have reached pension
age later"). An equivalence link then asserts too much. Here each condition is defined over the
facts, with an explicit `other` for whatever the facts do not settle.

    python -B tools/rule_bridge.py run --set set.json --expect-sha SHA --out DIR
    python -B tools/rule_bridge.py score --set set.json --run DIR/run.json

Arms, all with the same model and facts
  D   direct answer, one model question per fact state
  F   formula written directly over the user's facts (no reading kept independently of them)
  E   reading of the text alone + equivalence link + truth table (LLM + classic solver)
  B   the same reading + definitions with `other` + NX
  EE, BB   two independent readings, unknown when they differ
  DB  unknown when D and B differ
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule_reader as rr  # noqa: E402

READ = """Turn each rule text into a formal reading.
For each entry you get a rule text and a question about the reader's own case.
Return for each entry:
- "conditions": the elementary conditions the text makes relevant to the question. Each has an
  "id" (c1, c2, ...), a "quote" copied word for word from the rule text, and "ask", a yes/no
  question to the person that settles exactly this condition. One single fact per condition: split
  "A and B" or "A or B" into separate conditions. Word "ask" positively and put any negation in the
  formula.
- "yes_if": a formula over the ids with & (and), | (or), ! (not) and parentheses. The answer to the
  question is yes when the formula is true, and no when it is false.
Follow the logic of the text: whether a list needs all its items or any one of them, exceptions,
negations. At most 8 conditions. Do not add conditions from outside the text.
Return only a JSON object {entry id: {"conditions": [...], "yes_if": "..."}}.
"""

BRIDGE = """Each entry has a rule text, a list of conditions (id and question) and a list of facts, each one
a yes/no question that somebody may have answered. Define every condition from the facts.
For each condition write a formula over the fact ids with & (and), | (or), ! (not) and parentheses.
The formula must be true exactly when the answer to the condition is yes. Use the word other for
whatever the facts do not settle:
- the fact says the same thing as the condition: "f1"; the opposite: "!f1"
- the fact is only one part of what the condition requires: "f1 & other"
- the fact is only one of several ways to meet the condition: "f1 | other"
- several facts together make up the condition: "f1 & f2" or "f1 | f2"
- no fact says anything about the condition: "other"
Return for each entry an object {condition id: formula}.
Return only a JSON object {entry id: {...}}.
"""

DIRECT_FORMULA = """Each entry has a rule text, a question about somebody's own case and a list of facts, each
one a yes/no question that person may have answered. Write "yes_if", a formula over the fact ids with
& (and), | (or), ! (not) and parentheses: the answer to the question is yes when the formula is true
and no when it is false, according to the rule text alone. Use the word other for a requirement of
the text that no fact settles.
Return only a JSON object {entry id: {"yes_if": "..."}}.
"""


def questions(tree):
    return {f"f{n}": q for n, q in enumerate(sorted({q for s in tree["states"] for q, _ in s["facts"]}), 1)}


def definition(text, facts):
    """A definition that cannot be parsed settles nothing: the condition stays open."""
    try:
        return rr.parse_formula(text, [*facts, "other"])
    except (ValueError, TypeError):
        return ("atom", "other")


def rename(f, mapping):
    if f[0] == "atom":
        return ("atom", mapping.get(f[1], f[1]))
    return (f[0], *(rename(x, mapping) for x in f[1:]))


def substitute(f, parts):
    if f[0] == "atom":
        return parts[f[1]]
    return (f[0], *(substitute(x, parts) for x in f[1:]))


def iff(f, head):
    """Rules forcing the head either way. A constant definition gives no rule."""
    return [" & ".join(rr.literal(k, v) for k, v in p.items()) + " => " + rr.literal(head, value == "yes") + "."
            for value in ("yes", "no") for p in rr.primes(f, value)]


def prepare(reading, links, facts):
    """NX program of one reading: reusable for every state of the facts."""
    f = rr.parse_formula(reading["yes_if"], [c["id"] for c in reading["conditions"]])
    links = links if isinstance(links, dict) else {}
    parts = {c: rename(definition(links.get(c, "other"), facts), {"other": "other_" + c}) for c in rr.atoms(f)}
    rules = iff(f, "granted")
    for c, g in sorted(parts.items()):
        rules += iff(g, c)
    return rules, substitute(f, parts)


def by_definition(prepared, known):
    rules, whole = prepared
    lines = rules + [rr.literal(k, v) + "." for k, v in sorted(known.items())] + ["? granted."]
    verdict = rr.decide(rr.parse("\n".join(lines))).answer
    return verdict, rr.table(whole, {k: v for k, v in known.items() if k in rr.atoms(whole)})


def run(items, call):
    by = {t["id"]: t for t in items}
    base = {i: dict(rule=t["rule"], question=t["question"]) for i, t in by.items()}
    direct = rr.ask_direct(call, "direct", [((i, n), dict(base[i], facts=rr.facts_text(s["facts"])))
                                            for i, t in by.items() for n, s in enumerate(t["states"])])
    raw = {arm: call("read_" + arm, READ, list(base.items()), 4) for arm in "ab"}
    readings = {arm: {i: rr.check_reading(v, by[i]["rule"]) for i, v in r.items()} for arm, r in raw.items()}
    # The readings are final before any wording of the facts is shown.
    asked = {i: questions(t) for i, t in by.items()}
    formula = call("formula", DIRECT_FORMULA, [(i, dict(base[i], facts=asked[i])) for i in by], 4)
    equal, bridge = {}, {}
    for arm in "ab":
        entries = [(i, dict(rule=by[i]["rule"], conditions={c["id"]: c["ask"] for c in r["conditions"]},
                            facts=asked[i])) for i, r in readings[arm].items() if not r["error"]]
        equal[arm] = {i: {f: rr.clean_link(v.get(f), readings[arm][i]) if isinstance(v, dict) else None
                          for f in asked[i]} for i, v in call("equal_" + arm, rr.ALIGN, entries, 4).items()}
        bridge[arm] = call("bridge_" + arm, BRIDGE, entries, 4)
    return dict(direct=[dict(tree=k[0], state=k[1], answer=v) for k, v in sorted(direct.items())],
                readings=readings, formula=formula, equal=equal, bridge=bridge)


def answers(items, result):
    direct = {(r["tree"], r["state"]): r["answer"] for r in result["direct"]}
    rows, gaps = [], 0
    for t in items:
        i, asked = t["id"], questions(t)
        ids = {q: f for f, q in asked.items()}
        ready = {}
        for arm in "ab":
            r = result["readings"][arm][i]
            ready[arm] = None if r["error"] else prepare(r, result["bridge"][arm].get(i), asked)
        raw = result["formula"].get(i)
        free = definition(raw.get("yes_if") if isinstance(raw, dict) else None, asked)
        for n, s in enumerate(t["states"]):
            facts = [(ids[q], a) for q, a in s["facts"]]
            known = {f: rr.VALUES[a] for f, a in facts}
            row = dict(tree=i, state=n, gold=s["gold"], D=direct[i, n],
                       F=rr.table(free, {k: v for k, v in known.items() if k in rr.atoms(free)}))
            for arm, e, b in (("a", "E", "B"), ("b", "E2", "B2")):
                r = result["readings"][arm][i]
                row[e] = rr.conclude(r, result["equal"][arm].get(i, {}), facts)
                row[b] = "unknown"
                if ready[arm]:
                    row[b], plain = by_definition(ready[arm], known)
                    if row[b] != plain:
                        if row[b] != "unknown":
                            raise RuntimeError("NX asserts what the truth table does not")
                        gaps += 1
            row["EE"] = row["E"] if row["E"] == row["E2"] else "unknown"
            row["BB"] = row["B"] if row["B"] == row["B2"] else "unknown"
            row["DB"] = row["D"] if row["D"] == row["B"] else "unknown"
            rows.append(row)
    return rows, gaps


ARMS = ("D", "F", "E", "B", "EE", "BB", "DB")


def similar(a, b):
    a, b = set(rr.squash(a).split()), set(rr.squash(b).split())
    return len(a & b) / max(1, len(a | b)) >= .6


def degenerate(tree):
    """Annotation check on the gold alone: some question was asked although both answers lead to
    the same continuation. Such a tree contradicts itself about what matters."""
    states = {tuple(map(tuple, s["facts"])): s["gold"] for s in tree["states"]}

    def shape(prefix):
        kids = {k[len(prefix)]: k[:len(prefix) + 1] for k in states
                if len(k) > len(prefix) and k[:len(prefix)] == prefix}
        return states.get(prefix), {step: shape(p) for step, p in sorted(kids.items())}

    def same(x, y):
        if x[0] != y[0] or len(x[1]) != len(y[1]):
            return False
        return all(a[1] == b[1] and similar(a[0], b[0]) and same(x[1][a], y[1][b])
                   for a, b in zip(sorted(x[1], key=lambda s: s[1]), sorted(y[1], key=lambda s: s[1])))

    def walk(node):
        kids = node[1]
        for (q, a), sub in kids.items():
            if a == "yes" and any(b == "no" and similar(q, p) and same(sub, other)
                                  for (p, b), other in kids.items()):
                return True
        return any(walk(sub) for sub in kids.values())
    return walk(shape(()))


def compare(rows, one, two):
    """Trees where arm one makes fewer or more wrong assertions than arm two, and right answers."""
    wrong, right = {}, {}
    for r in rows:
        w = [r[a] != "unknown" and r[a] != r["gold"] for a in (one, two)]
        wrong[r["tree"]] = wrong.get(r["tree"], 0) + w[1] - w[0]
        right[r["tree"]] = right.get(r["tree"], 0) + (r[one] == r["gold"]) - (r[two] == r["gold"])
    out = {}
    for name, per in (("fewer_wrong", wrong), ("more_right", right)):
        plus, minus = sum(v > 0 for v in per.values()), sum(v < 0 for v in per.values())
        out[name] = dict(plus=plus, minus=minus, p=round(rr.sign_test(plus, minus), 5))
    return out


def score(rows):
    arms = {}
    for a in ARMS:
        said = [r for r in rows if r[a] != "unknown"]
        bad = [r for r in said if r[a] != r["gold"]]
        arms[a] = dict(right=sum(r[a] == r["gold"] for r in rows), asserted=len(said),
                       decided_right=len(said) - len(bad), wrong=len(bad),
                       wrong_when_unknown=sum(r["gold"] == "unknown" for r in bad),
                       wrong_rate=round(len(bad) / max(1, len(said)), 4), trees_with_error=len({r["tree"] for r in bad}))
    return dict(states=len(rows), trees=len({r["tree"] for r in rows}),
                decidable=sum(r["gold"] != "unknown" for r in rows), arms=arms,
                paired={f"{x}_vs_{y}": compare(rows, x, y) for x, y in
                        (("B", "E"), ("B", "D"), ("B", "F"), ("BB", "EE"), ("BB", "D"), ("DB", "D"))})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--set", required=True)
    r.add_argument("--expect-sha", required=True)
    r.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--set", required=True)
    s.add_argument("--run", required=True)
    args = p.parse_args()
    items = json.loads(Path(args.set).read_text(encoding="utf-8"))
    if args.command == "run":
        if rr.digest(items) != args.expect_sha:
            p.error("set sha is " + rr.digest(items))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            call = rr.Cli(out)
            result = run(items, call)
        except rr.Stop as exc:
            sys.exit("STOP " + str(exc))
        code = "".join(hashlib.sha256(Path(f).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:8]
                       for f in (__file__, rr.__file__))
        result.update(set_sha=rr.digest(items), code_sha=code, model=rr.MODEL, calls=call.log)
        (out / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        args.run = str(out / "run.json")
    result = json.loads(Path(args.run).read_text(encoding="utf-8"))
    if result["set_sha"] != rr.digest(items):
        p.error("this run used another set")
    rows, gaps = answers(items, result)
    sound = {t["id"] for t in items if not degenerate(t)}
    calls = result["calls"]
    print(json.dumps(dict(set=result["set_sha"], code=result["code_sha"], all=score(rows),
                          coherent_gold=score([r for r in rows if r["tree"] in sound]),
                          nx_abstains_where_table_decides=gaps,
                          refused_readings={a: sum(bool(r["error"]) for r in v.values())
                                            for a, v in result["readings"].items()},
                          calls=len(calls), unparsed_calls=sum(not c["parsed"] for c in calls),
                          tokens_in=sum(c["tokens_in"] for c in calls),
                          tokens_out=sum(c["tokens_out"] or 0 for c in calls)), indent=1))


if __name__ == "__main__":
    main()
