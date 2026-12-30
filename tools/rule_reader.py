"""Read real natural-language rules once, test the reading with counterexamples, then decide.

Sandbox. The production readers and nexus_logic are unchanged. Data: ShARC (Saeidi et al. 2018,
CC BY-SA 3.0), real regulatory texts with crowd-annotated decision trees. The same model serves
every arm through the local Claude Code CLI on a subscription (no API key, none is accepted).

    python -B tools/rule_reader.py freeze --data sharc1_train.json --trees 40 --seed 1 --out set.json
    python -B tools/rule_reader.py run --set set.json --expect-sha SHA --out DIR
    python -B tools/rule_reader.py score --set set.json --run DIR/run.json

Arms, all on the same facts
  D   the model answers each question directly, with the conventions of the set
  S   one formal reading, facts aligned to it, plain truth table (LLM + classic solver)
  SS  two independent readings, unknown when their conclusions differ
  DS  unknown when D and S differ (needs a model call for every new fact state)
  G   S's reading, probed on states chosen from its own formula, repaired at most once,
      withheld ("review") while a probe still disagrees; decided by NX with the premises used
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from grandnexus.nexus_logic import decide, parse  # noqa: E402

MODEL = "claude-haiku-5-5"
SYSTEM = "You are a careful text-processing assistant. Reply with raw JSON only."
MAX_CONDITIONS = 8
VALUES = {"yes": True, "no": False}


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(dump(x).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- frozen set

def norm(s):
    return " ".join(s.split())


def trees(records):
    """One entry per tree: every scenario-free history with its annotated answer."""
    out = {}
    for r in records:
        if r["scenario"].strip() or r["evidence"]:
            continue
        answer = norm(r["answer"]).lower()
        if answer == "irrelevant":
            continue
        t = out.setdefault(r["tree_id"], dict(id=r["tree_id"], rule=r["snippet"].strip(),
                                              question=norm(r["question"]), states={}))
        if norm(r["question"]) != t["question"] or r["snippet"].strip() != t["rule"]:
            continue    # one wording per tree: the first one met in file order
        facts = tuple((norm(h["follow_up_question"]), h["follow_up_answer"].strip().lower())
                      for h in r["history"])
        if any(v not in VALUES for _, v in facts) or len({q for q, _ in facts}) != len(facts):
            continue
        t["states"].setdefault(facts, set()).add(answer if answer in VALUES else "unknown")
    good = []
    for t in out.values():
        states = [dict(facts=[list(f) for f in k], gold=min(v))
                  for k, v in t["states"].items() if len(v) == 1]
        golds = {s["gold"] for s in states}
        # A usable rule has at least two conditions and both outcomes.
        if {"yes", "no"} <= golds and len({q for s in states for q, _ in s["facts"]}) >= 2:
            good.append(dict(t, states=sorted(states, key=dump)))
    return sorted(good, key=lambda t: t["id"])


def freeze(data, count, seed, skip=()):
    """skip: items of earlier sets. Their trees and any tree with the same rule text are left out."""
    ids, texts = {t["source"] for t in skip}, {squash(t["rule"]) for t in skip}
    records = [r for path in data for r in json.loads(Path(path).read_text(encoding="utf-8"))]
    pool = [t for t in trees(records) if t["id"] not in ids and squash(t["rule"]) not in texts]
    random.Random(seed).shuffle(pool)
    chosen = pool[:count] if count else pool
    return [dict(t, id=f"T{i:03d}", source=t["id"]) for i, t in enumerate(chosen, 1)]


# ---------------------------------------------------------------- formulas

def parse_formula(text, names):
    tokens = re.findall(r"[A-Za-z_]\w*|[&|!()]|\S", text)
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else None

    def take(expected=None):
        nonlocal pos
        tok = peek()
        if tok is None or (expected and tok != expected):
            raise ValueError("formula")
        pos += 1
        return tok

    def factor():
        tok = take()
        if tok == "!":
            return ("not", factor())
        if tok == "(":
            inner = level("|")
            take(")")
            return inner
        if tok not in names:
            raise ValueError("unknown condition " + tok)
        return ("atom", tok)

    def level(op):
        items = [level("&") if op == "|" else factor()]
        while peek() == op:
            take()
            items.append(level("&") if op == "|" else factor())
        return items[0] if len(items) == 1 else (("or" if op == "|" else "and"), *items)

    tree = level("|")
    if pos != len(tokens):
        raise ValueError("formula")
    return tree


def truth(f, state):
    if f[0] == "atom":
        return state[f[1]]
    if f[0] == "not":
        return not truth(f[1], state)
    return (all if f[0] == "and" else any)(truth(x, state) for x in f[1:])


def atoms(f):
    return {f[1]} if f[0] == "atom" else set().union(*(atoms(x) for x in f[1:]))


def table(f, known):
    """Plain solver: the answer holds only if every completion of the unknown facts gives it."""
    names = sorted(atoms(f))
    free = [n for n in names if n not in known]
    seen = {truth(f, {**known, **dict(zip(free, v))})
            for v in itertools.product((False, True), repeat=len(free))}
    return "unknown" if len(seen) == 2 else ("yes" if seen.pop() else "no")


def primes(f, value):
    """Minimal partial states forcing the formula to value: these become the NX rules."""
    names, found = sorted(atoms(f)), []
    for size in range(1, len(names) + 1):
        for chosen in itertools.combinations(names, size):
            for v in itertools.product((True, False), repeat=size):
                state = dict(zip(chosen, v))
                if any(p.items() <= state.items() for p in found):
                    continue
                if table(f, state) == value:
                    found.append(state)
    return found


def literal(name, value):
    return ("" if value else "not ") + name


def nx_rules(f):
    return [" & ".join(literal(k, v) for k, v in p.items()) + (" => " if value == "yes" else " => not ")
            + "granted." for value in ("yes", "no") for p in primes(f, value)]


def nx_decide(rules, known):
    lines = rules + [literal(k, v) + "." for k, v in sorted(known.items())] + ["? granted."]
    verdict = decide(parse("\n".join(lines)))
    return verdict.answer, "\n".join(lines)


def probes(f):
    """Complete states that separate this formula from its neighbours: a satisfying state,
    each single change of it, and the opposite state."""
    names = sorted(atoms(f))
    models = [dict(zip(names, v)) for v in itertools.product((True, False), repeat=len(names))]
    good = [m for m in models if truth(f, m)]
    if not good or len(good) == len(models):
        raise ValueError("constant formula")
    positive = {n for p in primes(f, "yes") for n, v in p.items() if v}
    base = max(good, key=lambda m: sum(m[n] == (n in positive) for n in names))
    states = [base] + [{**base, n: not base[n]} for n in names] + [{n: not v for n, v in base.items()}]
    unique = list({dump(s): s for s in states}.values())
    return [dict(state=s, expected="yes" if truth(f, s) else "no") for s in unique]


# ---------------------------------------------------------------- readings

def squash(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def check_reading(raw, rule):
    """Refuse a reading whose conditions are not quoted from the text or whose formula is invalid."""
    try:
        conditions = [dict(id=c["id"], quote=c["quote"], ask=norm(c["ask"])) for c in raw["conditions"]]
        ids = [c["id"] for c in conditions]
        if not 1 <= len(ids) <= MAX_CONDITIONS or len(set(ids)) != len(ids) or \
                not all(re.fullmatch(r"c\d+", i) for i in ids):
            raise ValueError("conditions")
        for c in conditions:
            if not squash(c["quote"]) or squash(c["quote"]) not in squash(rule):
                raise ValueError("quote not in the text")
        f = parse_formula(raw["yes_if"], ids)
        probes(f)
        return dict(conditions=conditions, yes_if=raw["yes_if"], error=None)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return dict(conditions=[], yes_if=None, error=str(exc) or type(exc).__name__)


READ = """Turn each rule text into a formal reading.
For each entry you get a rule text and a question about the reader's own case.
Return for each entry:
- "conditions": the elementary conditions the text makes relevant to the question. Each has an
  "id" (c1, c2, ...), a "quote" copied word for word from the rule text, and "ask", a yes/no
  question to the person ("Are you ...?") that settles exactly this condition.
- "yes_if": a formula over the ids with & (and), | (or), ! (not) and parentheses. The answer to the
  question is yes when the formula is true, and no when it is false.
Follow the logic of the text: whether a list needs all its items or any one of them, exceptions,
negations. At most 8 conditions. Do not add conditions from outside the text.
Return only a JSON object {entry id: {"conditions": [...], "yes_if": "..."}}.
"""

DIRECT = """Answer each question from its rule text and the facts given.
Conventions: the rule text is the only source. If the text's requirements for a yes are met, answer
"yes". If they cannot be met any more given the facts, answer "no". If the answer still depends on
something the text makes relevant and the facts do not say, answer "unknown".
Return only a JSON object {entry id: "yes" | "no" | "unknown"}.
"""

ALIGN = """Each entry has a rule text, a list of conditions (id and question) and a list of facts, each
one a yes/no question somebody answered. For each fact, say which condition it settles.
Return for each entry an object {fact id: {"id": condition id, "same": true or false}}. "same" is
true when answering yes to the fact means yes to the condition, false when yes to the fact means no
to the condition. Use {"id": null, "same": true} when no condition is settled by that fact.
Return only a JSON object {entry id: {...}}.
"""

REPAIR = """Each entry has a rule text, a question, a formal reading of the text (conditions and a formula
"yes_if" over their ids, with & | ! and parentheses) and disagreements: complete cases where a second
reader of the same text gave another answer than the formula. The second reader may be wrong.
Go back to the text for each disagreement and return the reading that the text supports: corrected, or
unchanged if it was right. Same format: conditions with "id" (c1, c2, ...), "quote" copied word for
word from the rule text, "ask"; and "yes_if". At most 8 conditions.
Return only a JSON object {entry id: {"conditions": [...], "yes_if": "..."}}.
"""


# ---------------------------------------------------------------- model calls

class Stop(RuntimeError):
    pass


class Cli:
    """One isolated call per prompt. A technical failure is retried once and counted; a refused
    or limited account stops the run. The content of a reply is never a reason to retry."""

    def __init__(self, out, model=MODEL, workers=3):
        self.exe = shutil.which("claude") or shutil.which("claude", path=str(Path.home() / ".local" / "bin"))
        if not self.exe:
            raise Stop("claude CLI missing")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.upper().startswith(("ANTHROPIC", "GRANDNEXUS", "CLAUDE"))}
        self.out, self.model, self.workers = Path(out), model, workers
        self.log = []

    def one(self, job):
        name, prompt = job
        cache = self.out / (name + ".json")
        if cache.exists():
            row = json.loads(cache.read_text(encoding="utf-8"))
            if row["prompt_sha"] == digest(prompt):
                return row
            raise Stop("a different prompt already ran as " + name)
        for attempt in (1, 2):
            with tempfile.TemporaryDirectory() as d:
                r = subprocess.run(
                    [self.exe, "-p", "--model", self.model, "--safe-mode", "--tools=", "--strict-mcp-config",
                     "--no-session-persistence", "--system-prompt=" + SYSTEM, "--output-format",
                     "stream-json", "--verbose"],
                    input=prompt, capture_output=True, encoding="utf-8", env=self.env, cwd=d, timeout=600)
            events = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
            init = next((e for e in events if e.get("subtype") == "init"), {})
            res = next((e for e in events if e.get("type") == "result"), {})
            if init and (init.get("tools") or init.get("mcp_servers")
                         or init.get("apiKeySource") not in (None, "none")):
                raise Stop("isolation or billing check failed")
            limits = [e.get("rate_limit_info") or {} for e in events if e.get("type") == "rate_limit_event"]
            if any(x.get("isUsingOverage") for x in limits):
                raise Stop("paid extra usage detected")
            text = str(res.get("result") or r.stderr)
            if res and not res.get("is_error"):
                break
            if re.search(r"limit|log ?in|auth|credit|billing", text, re.I) or attempt == 2:
                raise Stop(f"{name}: {text[:200]}")
        usage = res.get("usage") or {}
        row = dict(name=name, prompt_sha=digest(prompt), reply=res["result"], attempts=attempt,
                   models=sorted(res.get("modelUsage") or {}), seconds=round(res.get("duration_ms", 0) / 1000, 1),
                   tokens_in=sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                             "cache_read_input_tokens")),
                   tokens_out=usage.get("output_tokens"))
        cache.write_text(dump(row), encoding="utf-8")
        return row

    def __call__(self, stage, header, entries, size):
        """entries: list of (key, payload). Returns {key: parsed reply or None}."""
        jobs, chunks = [], [entries[i:i + size] for i in range(0, len(entries), size)]
        for n, chunk in enumerate(chunks, 1):
            body = {f"E{i}": p for i, (_, p) in enumerate(chunk, 1)}
            jobs.append((f"{stage}_{n:03d}", header + "\n" + json.dumps(body, ensure_ascii=False, indent=1)))
        with ThreadPoolExecutor(self.workers) as pool:
            rows = list(pool.map(self.one, jobs))
        result = {}
        for row, chunk in zip(rows, chunks):
            m = re.search(r"\{.*\}", row["reply"], re.S)
            try:
                reply = json.loads(m[0]) if m else {}
            except ValueError:
                reply = {}
            for i, (key, _) in enumerate(chunk, 1):
                result[key] = reply.get(f"E{i}") if isinstance(reply, dict) else None
            self.log.append({k: v for k, v in row.items() if k != "reply"} | dict(stage=stage, parsed=bool(reply)))
        print(stage, len(jobs), "calls", len(entries), "entries", flush=True)
        return result


def spread(entries, size):
    """Never put two states of one tree in the same call: the list of states would show the tree."""
    entries = sorted(entries, key=lambda e: e[0])
    largest = max(sum(k[0] == tree for k, _ in entries) for tree in {k[0] for k, _ in entries})
    width = max(-(-len(entries) // size), largest)
    return [entries[i::width] for i in range(width)]


def say(value):
    return value if value in ("yes", "no", "unknown") else "unknown"


def ask_direct(call, stage, entries, size=8):
    replies = {}
    chunks = spread(entries, size)
    # Call sizes differ by at most one: pass each chunk under its own stage name.
    flat = {}
    for n, c in enumerate(chunks, 1):
        flat.setdefault(len(c), []).append(c)
    for width, group in sorted(flat.items()):
        replies.update(call(f"{stage}{width}", DIRECT, [e for c in group for e in c], width))
    return {k: say(v) for k, v in replies.items()}


def facts_text(pairs):
    return [f"{q} {a.capitalize()}." for q, a in pairs]


def run(items, call):
    by = {t["id"]: t for t in items}
    base = {i: dict(rule=t["rule"], question=t["question"]) for i, t in by.items()}
    states = {(i, n): s for i, t in by.items() for n, s in enumerate(t["states"])}

    direct = ask_direct(call, "direct", [(k, dict(base[k[0]], facts=facts_text(s["facts"])))
                                         for k, s in states.items()])
    readings = {}
    for arm in ("a", "b"):
        raw = call("read_" + arm, READ, list(base.items()), 4)
        readings[arm] = {i: check_reading(raw[i], by[i]["rule"]) for i in by}

    def probe(stage, group):
        found, entries = {i: [] for i in group}, []
        for i, r in group.items():
            ask = {c["id"]: c["ask"] for c in r["conditions"]}
            for n, p in enumerate(probes(parse_formula(r["yes_if"], ask))):
                facts = [(ask[k], "yes" if v else "no") for k, v in p["state"].items()]
                entries.append(((i, n), dict(base[i], facts=facts_text(facts))))
                found[i].append(p)
        replies = ask_direct(call, stage, entries) if entries else {}
        return {i: [dict(p, second=replies[i, n]) for n, p in enumerate(ps)] for i, ps in found.items()}

    def failed(ps):
        return [p for p in ps if p["second"] != p["expected"]]

    first = probe("probe1_", {i: r for i, r in readings["a"].items() if not r["error"]})
    todo = {i: failed(ps) for i, ps in first.items() if failed(ps)}
    # An invalid reading has no probes: it is simply read once more.
    entries = [(i, dict(base[i], reading={k: readings["a"][i][k] for k in ("conditions", "yes_if")},
                        disagreements=[dict(case=facts_text([(c["ask"], "yes" if d["state"][c["id"]] else "no")
                                                              for c in readings["a"][i]["conditions"]
                                                              if c["id"] in d["state"]]),
                                            formula=d["expected"], second_reader=d["second"]) for d in ds]))
               for i, ds in todo.items()]
    fixed = call("repair", REPAIR, entries, 3) if entries else {}
    redo = {i: base[i] for i, r in readings["a"].items() if r["error"]}
    if redo:
        fixed.update(call("reread", READ, list(redo.items()), 4))
    fixed = {i: check_reading(v, by[i]["rule"]) for i, v in fixed.items()}
    second = probe("probe2_", {i: r for i, r in fixed.items() if not r["error"]})

    readings["g"], trusted = {}, {}
    for i in by:
        if i in fixed:
            readings["g"][i] = fixed[i]
            trusted[i] = not fixed[i]["error"] and not failed(second[i])
        else:
            readings["g"][i], trusted[i] = readings["a"][i], True

    # Facts reach the readings only now, after every reading is final.
    questions = {i: sorted({q for s in t["states"] for q, _ in s["facts"]}) for i, t in by.items()}
    maps = {}
    for arm, group in readings.items():
        entries = [(i, dict(rule=by[i]["rule"], conditions={c["id"]: c["ask"] for c in r["conditions"]},
                            facts={f"f{n}": q for n, q in enumerate(questions[i], 1)}))
                   for i, r in group.items() if not r["error"]
                   and not (arm == "g" and i not in fixed)]
        raw = call("align_" + arm, ALIGN, entries, 4) if entries else {}
        maps[arm] = {i: {q: clean_link((v or {}).get(f"f{n}") if isinstance(v, dict) else None, group[i])
                         for n, q in enumerate(questions[i], 1)} for i, v in raw.items()}
        if arm == "g":
            maps[arm] = {i: maps["g"].get(i, maps["a"].get(i, {})) for i in by}
    return dict(direct=[dict(tree=k[0], state=k[1], answer=v) for k, v in sorted(direct.items())],
                readings=readings, maps=maps, trusted=trusted, probes=dict(first=first, second=second))


def clean_link(link, reading):
    ids = {c["id"] for c in reading["conditions"]}
    if isinstance(link, dict) and link.get("id") in ids and isinstance(link.get("same"), bool):
        return [link["id"], link["same"]]
    return None


# ---------------------------------------------------------------- decisions and score

def known_facts(facts, links):
    """Aligned facts. Two facts that set one condition differently leave it open."""
    known, clash = {}, set()
    for q, a in facts:
        link = links.get(q)
        if link:
            value = VALUES[a] == link[1]
            if known.setdefault(link[0], value) != value:
                clash.add(link[0])
    return {k: v for k, v in known.items() if k not in clash}


def conclude(reading, links, facts, nx=False):
    if reading["error"]:
        return "unknown"
    f = parse_formula(reading["yes_if"], [c["id"] for c in reading["conditions"]])
    known = {k: v for k, v in known_facts(facts, links).items() if k in atoms(f)}
    answer = table(f, known)
    if nx:
        label, _ = nx_decide(nx_rules(f), known)
        if label != answer:
            raise RuntimeError("NX and the truth table disagree")
    return answer


def answers(items, result):
    direct = {(r["tree"], r["state"]): r["answer"] for r in result["direct"]}
    rows = []
    for t in items:
        i = t["id"]
        for n, s in enumerate(t["states"]):
            a = {arm: conclude(result["readings"][arm][i], result["maps"][arm].get(i, {}), s["facts"], arm == "g")
                 for arm in ("a", "b", "g")}
            d = direct[i, n]
            rows.append(dict(tree=i, state=n, gold=s["gold"], D=d, S=a["a"],
                             SS=a["a"] if a["a"] == a["b"] else "unknown",
                             DS=d if d == a["a"] else "unknown",
                             R=a["g"], G=a["g"] if result["trusted"][i] else "unknown"))
    return rows


ARMS = ("D", "S", "SS", "DS", "R", "G")


def sign_test(plus, minus):
    from math import comb
    n = plus + minus
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(plus, minus) + 1)) / 2 ** n) if n else 1.0


def score(rows):
    decidable = sum(r["gold"] != "unknown" for r in rows)
    out = dict(states=len(rows), trees=len({r["tree"] for r in rows}), decidable=decidable, arms={}, paired={})

    def wrong(r, arm):
        return r[arm] != "unknown" and r[arm] != r["gold"]

    for arm in ARMS:
        asserted = [r for r in rows if r[arm] != "unknown"]
        out["arms"][arm] = dict(right=sum(r[arm] == r["gold"] for r in rows),
                                decided_right=sum(r[arm] == r["gold"] != "unknown" for r in rows),
                                asserted=len(asserted), wrong=sum(wrong(r, arm) for r in rows),
                                wrong_rate=round(sum(wrong(r, arm) for r in rows) / max(1, len(asserted)), 4),
                                trees_with_error=len({r["tree"] for r in rows if wrong(r, arm)}))
    for other in ("D", "S", "SS", "DS"):
        per = {}
        for r in rows:
            per[r["tree"]] = per.get(r["tree"], 0) + wrong(r, other) - wrong(r, "G")
        plus, minus = sum(v > 0 for v in per.values()), sum(v < 0 for v in per.values())
        out["paired"]["G_vs_" + other] = dict(trees_fewer_errors=plus, trees_more_errors=minus,
                                              p=round(sign_test(plus, minus), 5))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--data", nargs="+", required=True)
    f.add_argument("--trees", type=int, default=0, help="0 = all usable trees")
    f.add_argument("--seed", type=int, default=1)
    f.add_argument("--exclude", nargs="*", default=[], help="frozen sets whose trees are left out")
    f.add_argument("--out", required=True)
    r = sub.add_parser("run")
    r.add_argument("--set", required=True)
    r.add_argument("--expect-sha", required=True)
    r.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--set", required=True)
    s.add_argument("--run", required=True)
    args = p.parse_args()
    if args.command == "freeze":
        skip = [t for e in args.exclude for t in json.loads(Path(e).read_text(encoding="utf-8"))]
        items = freeze(args.data, args.trees, args.seed, skip)
        with open(args.out, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(dump(items) + "\n")
        golds = [s["gold"] for t in items for s in t["states"]]
        print(dict(sha=digest(items), trees=len(items), states=len(golds),
                   gold={g: golds.count(g) for g in ("yes", "no", "unknown")}))
        return
    items = json.loads(Path(args.set).read_text(encoding="utf-8"))
    if args.command == "run":
        if digest(items) != args.expect_sha:
            p.error("set sha is " + digest(items))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        call = Cli(out)
        try:
            result = run(items, call)
        except Stop as exc:
            sys.exit("STOP " + str(exc))
        code = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
        result.update(set_sha=digest(items), code_sha=code, model=MODEL, calls=call.log)
        (out / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        args.run = str(out / "run.json")
    result = json.loads(Path(args.run).read_text(encoding="utf-8"))
    if result["set_sha"] != digest(items):
        p.error("this run used another set")
    rows = answers(items, result)
    calls = result["calls"]
    print(json.dumps(dict(set=result["set_sha"], code=result["code_sha"], **score(rows),
                          withheld=sum(not v for v in result["trusted"].values()), calls=len(calls),
                          tokens_in=sum(c["tokens_in"] for c in calls),
                          tokens_out=sum(c["tokens_out"] or 0 for c in calls)), indent=1))


if __name__ == "__main__":
    main()
