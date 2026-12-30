"""Who questions a person better about a real rule: the retained formula or the model alone?

Development only (ShARC TRAIN). In LOGBOOK 347-348 the possible facts were supplied by annotators.
Here nothing is supplied. A simulated person knows the facts of one annotated leaf and answers from
them alone, without seeing the rule or the expected answer. Each arm asks its own questions, one at a
time, then concludes. At most 8 questions.

    python -B tools/rule_own_questions.py run --set S --expect-sha SHA --out DIR
    python -B tools/rule_own_questions.py score --set S --run DIR/run.json

Arms, two draws each, same model
  M   the model alone: at every turn it sees rule and dialogue, asks or answers
  A   one reading with single-fact conditions, then rule_interview.Book asks and concludes locally
  N   the same with the shorter reading prompt of round 1, which allows compound conditions
Z   control: every own question of A must be answered yes (no logic read)

Rule fixed before the run. For A or N against M, on rules, both draws summed:
  ready for a fresh set   fewer wrong conclusions (sign test, p < 0.05) and at least 90 % of M's right ones
  to repair               fewer wrong (p < 0.05) but fewer right ones than that: find where answers are lost
  stop                    otherwise
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule_bridge as rb  # noqa: E402
import rule_interview as ri  # noqa: E402
import rule_reader as rr  # noqa: E402
import rule_retained as rt  # noqa: E402

LIMIT, DRAWS = 8, "12"
READERS = {"A": rb.READ, "N": rr.READ}

PERSON = """Each entry describes a person: "facts" is all that is known about them, as answered questions. Somebody
now asks them "asked". Answer it from the facts alone: "yes" or "no" if the facts settle it, even in other
words or by plain implication, and "unknown" if they do not. Do not guess what is likely.
Return only a JSON object {entry id: "yes" | "no" | "unknown"}.
"""

ALONE = """Each entry has a rule text, a question a person asks about their own case, and the dialogue so far. You
help the person: either ask them one more yes/no question about one single fact, or conclude.
Conventions: the rule text is the only source. If the text's requirements for a yes are met, conclude
"yes". If they cannot be met any more, conclude "no". Ask while something the text makes relevant is
still missing. Conclude "unknown" if the person does not know what would settle it. You may ask at most
""" + str(LIMIT) + """ questions; when "questions_left" is 0 you must conclude.
Return only a JSON object {entry id: {"ask": "..."} | {"answer": "yes" | "no" | "unknown"}}.
"""


def leaves(items):
    return [((t["id"], n), s) for t in items for n, s in enumerate(t["states"]) if s["gold"] != "unknown"]


def batch(call, stage, header, entries, size=8):
    groups, out = {}, {}
    for c in rr.spread(entries, size):
        groups.setdefault(len(c), []).extend(c)
    for width, group in sorted(groups.items()):
        out.update(call(f"{stage}{width}", header, group, width))
    return out


def run(items, call):
    by = {t["id"]: t for t in items}
    base = {i: dict(rule=t["rule"], question=t["question"]) for i, t in by.items()}
    people = dict(leaves(items))
    readings = {arm + d: call("read" + arm + d, header, list(base.items()), 4)
                for arm, header in READERS.items() for d in DRAWS}
    talks = {(*k, arm): dict(said=[], answer=None) for k in people for arm in [*readings, *("M" + d for d in DRAWS)]}
    books = {}
    for (i, n, arm), t in talks.items():
        if arm in readings:
            try:
                books[i, n, arm] = ri.Book(by[i]["rule"], by[i]["question"], readings[arm][i])
            except (ValueError, TypeError):
                t["answer"] = "unread"
    for turn in range(LIMIT + 1):
        asked = {}
        for key, t in talks.items():
            if t["answer"] is None and key in books:
                c = books[key].next_question()
                if c is None:
                    t["answer"] = books[key].conclude()
                else:
                    asked[key] = (c, books[key].conditions[c]["ask"])
        for arm in ("M" + d for d in DRAWS):
            entries = [(key, dict(base[key[0]], dialogue=t["said"], questions_left=LIMIT - turn))
                       for key, t in talks.items() if key[2] == arm and t["answer"] is None]
            for key, v in (batch(call, f"t{turn}{arm}_", ALONE, entries) if entries else {}).items():
                v = v if isinstance(v, dict) else {}
                if turn < LIMIT and isinstance(v.get("ask"), str) and v["ask"].strip():
                    asked[key] = (None, rr.norm(v["ask"]))
                else:
                    talks[key]["answer"] = rr.say(v.get("answer"))
        if not asked:
            break
        entries = [(key, dict(facts=rr.facts_text(people[key[:2]]["facts"]), asked=q)) for key, (_, q) in asked.items()]
        for key, v in batch(call, f"t{turn}person_", PERSON, entries).items():
            v, (c, q) = rr.say(v), asked[key]
            talks[key]["said"].append([q, {"unknown": "I don't know"}.get(v, v)])
            if c:
                books[key].tell(c, rr.VALUES.get(v))
    return dict(readings=readings, talks=[[*k, t["said"], t["answer"]] for k, t in talks.items()])


def table(items, result):
    rows = {k: dict(tree=k[0], state=k[1], gold=s["gold"]) for k, s in leaves(items)}
    for i, n, arm, said, answer in result["talks"]:
        r = rows[i, n]
        r[arm], r["q" + arm] = rr.say(answer), len(said)
        r["open" + arm] = sum(a == "I don't know" for _, a in said)
        r["unread" + arm] = answer == "unread"
        if arm[0] == "A":
            got = [a for _, a in said]
            r["Z" + arm[1]] = "no" if "no" in got else "yes" if got and set(got) == {"yes"} else "unknown"
    return list(rows.values())


def score(rows):
    arms, out = {a: [a + d for d in DRAWS] for a in "MANZ"}, {}
    for a, names in arms.items():
        wrong, right = ([sum(f(r, n) for r in rows) for n in names]
                        for f in (rt.is_wrong, lambda r, n: r[n] == r["gold"]))
        out[a] = dict(wrong=wrong, right=right, no_conclusion=[len(rows) - w - x for w, x in zip(wrong, right)])
        if a != "Z":
            out[a].update(questions=[sum(r["q" + n] for r in rows) for n in names],
                          person_did_not_know=[sum(r["open" + n] for r in rows) for n in names],
                          unread=[sum(r["unread" + n] for r in rows) for n in names])
    paired, decision = {}, {}
    for a in "ANZ":
        paired[a + "_vs_M"] = rt.tree_test(rows, arms[a], arms["M"])
    for a in "AN":
        f = paired[a + "_vs_M"]["fewer_wrong"]
        safer = f["plus"] > f["minus"] and f["p"] < .05
        kept = sum(out[a]["right"]) >= .9 * sum(out["M"]["right"])
        decision[a] = "ready for a fresh set" if safer and kept else "to repair" if safer else "stop"
    return dict(people=len(rows), rules=len({r["tree"] for r in rows}), arms=out, paired=paired, decision=decision)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("run", "score"))
    for name in ("--set", "--expect-sha", "--out", "--run"):
        p.add_argument(name, required=name == "--set")
    args = p.parse_args()
    items = json.loads(Path(args.set).read_text(encoding="utf-8"))
    sha = rr.digest(items)
    if args.command == "run":
        if not args.out or sha != args.expect_sha:
            p.error("--out and --expect-sha are required; set sha is " + sha)
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            call = rr.Cli(out)
            result = run(items, call)
        except rr.Stop as exc:
            sys.exit("STOP " + str(exc))
        code = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
        result.update(set_sha=sha, code_sha=code, model=rr.MODEL, calls=call.log)
        args.run = str(out / "run.json")
        Path(args.run).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    result = json.loads(Path(args.run).read_text(encoding="utf-8"))
    if result["set_sha"] != sha:
        p.error("this run used another set")
    rows = table(items, result)
    sound = {t["id"] for t in items if not rb.degenerate(t)}
    calls = {}
    for c in result["calls"]:
        k = "person" if "person" in c["stage"] else "read" if c["stage"].startswith("read") else "alone"
        calls.setdefault(k, [0, 0])
        calls[k] = [calls[k][0] + 1, calls[k][1] + (c["tokens_out"] or 0)]
    print(json.dumps(dict(set=sha, code=result["code_sha"], all=score(rows),
                          coherent_gold=score([r for r in rows if r["tree"] in sound]),
                          calls_and_tokens_out=calls, unparsed_calls=sum(not c["parsed"] for c in result["calls"]))))


if __name__ == "__main__":
    main()
