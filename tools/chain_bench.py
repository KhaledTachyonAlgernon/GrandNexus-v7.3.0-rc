"""Reader -> change memory -> engine chain vs the direct LLM witness (logbook 289).

The chain CH reads each sentence of a story ONCE with the operation classifier R2 of n°281 (tools/llm_h4_eval.py,
unchanged prompt, same model), turns each reading into a symbolic journal event with a fixed adapter (the effect table
of docs/h3_conventions.md), folds the journal with T1 (tools/change_memory_bench.py, the reference reading of n°288,
unchanged) and lets nexus_logic give the verdict on the folded state, citing sentence ids. A reading UNSURE / failed
writes NOTHING, and (guard) makes every later question on that person unknown; so does a reading that the adapter finds
incompatible with the memory (MOVE to the current city, KEEP of another city).

Witness W: the same model, one call per question, given every sentence of the story recorded up to the question's
known_at day (with ids and days), answers the city or UNKNOWN with the ids it relies on. No memory.
Dumb controls: T0 (last residence reading about the person decides, dates ignored), ABST (always unknown).
Descriptive arms: CH0 (CH without the guard), ORA (gold operations -> adapter -> T1: checks the set and the adapter).

  python -W ignore tools/chain_bench.py --dev --fake                    # offline, 0 call (stub readers)
  python -W ignore tools/chain_bench.py --dev --run --max-usd 0.20      # cell A: Claude's dev stories, paid
  python -W ignore tools/chain_bench.py --set <outside>/chain_v1.json --check      # counts, sha, ORA pre-flight
  python -W ignore tools/chain_bench.py --set <path> --run --expect-sha SHA --max-usd 0.60   # cell B, paid

The test set stays OUTSIDE the repository; only aggregates are written (chain_<sha>.json): per system counts, paired
sign tests, per-operation reader scores, cost. No sentence, no city, no per-item row. Claude never sees the set.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from math import comb

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import change_memory_bench as CM                                               # noqa: E402

OUT = ROOT / "tests_lab" / "resultats" / "chain"
DEV = ROOT / "docs" / "chain" / "dev_stories.json"
MODEL = "claude-sonnet-5-5"
OPS = ("SET", "MOVE", "KEEP", "FORMER", "CORRECT", "NONE")
UNKNOWN = "unknown"
GONE = "__no_current_residence__"      # value written when the current residence ends with no new one (FORMER on S1)

SYSTEM_W = """You answer questions about where people live, using ONLY the dated sentences given (one per line:
day, sentence id, sentence). Read them in order: later sentences may report a move, a continuity, a former residence
or a correction of an earlier sentence (a correction means the earlier statement was wrong from the start). Working,
studying, visiting, travelling, being born or growing up somewhere, an address, an office or having a flat somewhere
do not say where a person lives. If the sentences do not determine where the person lived on the asked day, answer
UNKNOWN. Reply on one line, exactly in one of these forms:
CITY: <city as written> | CITES: <ids of the sentences your answer relies on, comma-separated>
UNKNOWN"""


# ---------------------------------------------------------------- set: loading, sha, validation (no content printed)
def canonical_sha(data) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def norm(x: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (x or "").lower())


def validate(data, dev: bool = False) -> list:
    """Problems name story / sentence / question ids and fields, never a value."""
    p = []
    st = data.get("stories") if isinstance(data, dict) else None
    if not isinstance(st, list) or not st:
        return ["top level must be an object with a non-empty 'stories' list"]
    sids, qids, ids = set(), set(), set()
    n_sent, n_q, ops, unk, hist, early = 0, 0, {o: 0 for o in OPS}, 0, 0, 0
    for s in st:
        k = s.get("id")
        if not k or k in ids:
            p.append(f"story id missing or duplicated ({k})")
        ids.add(k)
        sents, last = s.get("sentences") or [], None
        local = {}
        for x in sents:
            i = x.get("id")
            if not i or i in sids:
                p.append(f"{k}: sentence id missing or duplicated ({i})")
            sids.add(i)
            for f in ("text", "person", "city"):
                if not isinstance(x.get(f), str) or not x.get(f).strip():
                    p.append(f"{k}/{i}: '{f}' required")
            if x.get("op") not in OPS:
                p.append(f"{k}/{i}: 'op' must be one of {list(OPS)}")
            else:
                ops[x["op"]] += 1
            if isinstance(x.get("text"), str):
                for f in ("person", "city"):
                    if isinstance(x.get(f), str) and x[f] not in x["text"]:
                        p.append(f"{k}/{i}: '{f}' must appear in the sentence exactly as written")
            d = x.get("day")
            if not isinstance(d, int) or d < 0:
                p.append(f"{k}/{i}: 'day' must be a non-negative integer")
            elif last is not None and d < last:
                p.append(f"{k}/{i}: sentences must be in day order")
            else:
                last = d
            local[i] = x
        n_sent += len(sents)
        people = {x.get("person") for x in sents}
        if not dev and not 8 <= len(sents) <= 25:
            p.append(f"{k}: 8..25 sentences per story")
        if not dev and len(people) < 2:
            p.append(f"{k}: at least two persons per story")
        end = max((x.get("day") or 0 for x in sents), default=0)
        for q in s.get("questions") or []:
            i = q.get("id")
            if not i or i in qids:
                p.append(f"{k}: question id missing or duplicated ({i})")
            qids.add(i)
            n_q += 1
            if q.get("person") not in people:
                p.append(f"{k}/{i}: 'person' must be a person of the story, written as in its sentences")
            for f in ("at", "known_at"):
                if not isinstance(q.get(f), int):
                    p.append(f"{k}/{i}: '{f}' must be an integer day")
            if isinstance(q.get("at"), int) and isinstance(q.get("known_at"), int):
                if q["at"] > q["known_at"]:
                    p.append(f"{k}/{i}: 'at' must not be after 'known_at' (no forecast)")
                hist += q["at"] < q["known_at"]
                early += q["known_at"] < end
            e, sup = q.get("expect"), q.get("support")
            if not isinstance(e, str) or not e:
                p.append(f"{k}/{i}: 'expect' required (a city as written, or unknown)")
            if not isinstance(sup, list) or any(y not in local for y in sup):
                p.append(f"{k}/{i}: 'support' must list sentence ids of this story")
            elif e == UNKNOWN and sup:
                p.append(f"{k}/{i}: an expected unknown has an empty support")
            elif e != UNKNOWN and not sup:
                p.append(f"{k}/{i}: a city answer needs its support")
            elif isinstance(q.get("known_at"), int) and any(local[y].get("day", 0) > q["known_at"] for y in sup):
                p.append(f"{k}/{i}: support after known_at")
            unk += e == UNKNOWN
    if not dev:
        if not 8 <= len(st) <= 12:
            p.append("8..12 stories")
        if not 36 <= n_q <= 48:
            p.append(f"36..48 questions in all; now {n_q}")
        if n_sent and ops["NONE"] * 4 < n_sent:
            p.append("at least 25 % NONE sentences (traps)")
        for o in OPS:
            if ops[o] < 5:
                p.append(f"at least 5 sentences of each operation; {o} has {ops[o]}")
        if n_q and not (0.15 * n_q <= unk <= 0.35 * n_q):
            p.append(f"expected unknown must be 15..35 % of the questions; now {unk}")
        if hist * 4 < n_q:
            p.append(f"at least 25 % questions with at < known_at; now {hist}")
        if early < 4:
            p.append(f"at least 4 questions with known_at before the story's last day; now {early}")
    return p


def summary(data) -> dict:
    sents = [x for s in data["stories"] for x in s["sentences"]]
    qs = [q for s in data["stories"] for q in s["questions"]]
    return {"stories": len(data["stories"]), "sentences": len(sents), "questions": len(qs),
            "ops": {o: sum(x["op"] == o for x in sents) for o in OPS},
            "expected_unknown": sum(q["expect"] == UNKNOWN for q in qs),
            "history_questions": sum(q["at"] < q["known_at"] for q in qs)}


# ---------------------------------------------------------------- adapter: readings -> T1 journal
def _obj(person: str) -> str:
    return "residence:" + norm(person)


def _state(events, obj, day):
    """Current claim of obj as known and valid on `day`: (value or None, a cited event id or None)."""
    q = {"object": obj, "at": day, "known_at": day, "ask": "value"}
    v, cites = CM.t1_value([e for e in events if e["recorded_at"] <= day], q, frozenset())
    return (None, None) if v == UNKNOWN else (v, cites[0])


def adapt(story, readings) -> tuple:
    """readings: sentence id -> op label or ABSTAIN. Returns (journal events, guard marks {person: [days]}).
    Effect table of docs/h3_conventions.md (S0 nothing known, S1 current = C, S2 current = another city D)."""
    ev, marks = [], {}
    for x in story["sentences"]:
        op, obj, c, d, i = readings.get(x["id"], "ABSTAIN"), _obj(x["person"]), norm(x["city"]), x["day"], x["id"]
        if op == "NONE":
            continue
        if op not in OPS:                                   # unread: nothing written, the person is marked
            marks.setdefault(norm(x["person"]), []).append(d)
            continue
        cur, tgt = _state(ev, obj, d)
        base = {"id": i, "object": obj, "source": i, "recorded_at": d}
        s0, s1 = cur is None, cur == c
        if op == "FORMER":
            if s1:
                ev.append({**base, "op": "CHANGE", "target": tgt, "value": GONE, "valid_from": d})
            continue                                         # S0 / S2: no effect on the current residence
        if (op == "MOVE" and s1) or (op == "KEEP" and not s0 and not s1):
            marks.setdefault(norm(x["person"]), []).append(d)   # incompatible with the memory: nothing written
            continue
        if s0:
            ev.append({**base, "op": "ASSERT", "value": c, "valid_from": d})
        elif s1:
            ev.append({**base, "op": "CONFIRM", "target": tgt})
        elif op == "CORRECT":
            ev.append({**base, "op": "CORRECT", "target": tgt, "value": c, "valid_from": None})
        else:                                                # SET / MOVE on S2: D becomes former
            ev.append({**base, "op": "CHANGE", "target": tgt, "value": c, "valid_from": d})
    return ev, marks


def engine_verdict(person: str, value: str, cites: list) -> str:
    """nexus_logic decides on the folded state: one statement per cited sentence."""
    from grandnexus.nexus_logic import run
    p, c = "p_" + norm(person), "c_" + norm(value)
    prog = "\n".join(f"lives_in({p}, {c})." for _ in cites) + f"\n? lives_in({p}, {c})."
    _, v = run(prog)
    return v.answer


def chain_answer(story, readings, q, guard=True):
    ev, marks = adapt(story, readings)
    if guard and any(d <= q["known_at"] for d in marks.get(norm(q["person"]), [])):
        return UNKNOWN, []                     # an unread or incompatible sentence about the person is already known
    tq = {"object": _obj(q["person"]), "at": q["at"], "known_at": q["known_at"], "ask": "value"}
    v, cites = CM.t1({"events": ev}, tq)
    if v in (UNKNOWN, GONE):
        return UNKNOWN, []
    return (v, cites) if engine_verdict(q["person"], v, cites) == "yes" else (UNKNOWN, [])


# ---------------------------------------------------------------- witnesses and controls
def t0_answer(story, readings, q):
    last = None
    for x in story["sentences"]:
        if x["day"] > q["known_at"] or norm(x["person"]) != norm(q["person"]):
            continue
        op = readings.get(x["id"])
        if op in ("SET", "MOVE", "KEEP", "CORRECT"):
            last = (norm(x["city"]), [x["id"]])
        elif op == "FORMER":
            last = None
    return last or (UNKNOWN, [])


def w_prompt(story, q) -> str:
    lines = [f"day {x['day']} [{x['id']}] {x['text']}" for x in story["sentences"] if x["day"] <= q["known_at"]]
    return ("Sentences:\n" + "\n".join(lines) + f"\n\nQuestion: where did {q['person']} live on day {q['at']}?")


def parse_w(reply: str, story) -> tuple:
    r = reply.strip().splitlines()[0] if reply.strip() else ""
    m = re.match(r"\s*CITY:\s*(.+?)\s*\|\s*CITES:\s*(.*)$", r, re.I)
    if not m:
        return UNKNOWN, []
    ids = {x["id"] for x in story["sentences"]}
    return norm(m.group(1)), [c for c in re.split(r"[,\s]+", m.group(2).strip()) if c in ids]


# ---------------------------------------------------------------- scoring
def verdict(q, ans, cites) -> str:
    exp = UNKNOWN if q["expect"] == UNKNOWN else norm(q["expect"])
    if ans != exp:
        return "abstained_wrong" if ans == UNKNOWN else "asserted_wrong"
    if exp == UNKNOWN:
        return "right"
    return "right" if cites and set(cites) <= set(q["support"]) else "right_bad_support"


def counts(vs) -> dict:
    c = {k: sum(v == k for v in vs) for k in ("right", "right_bad_support", "abstained_wrong", "asserted_wrong")}
    c["n"], c["answer_right"] = len(vs), c["right"] + c["right_bad_support"]
    return c


def sign(w: int, l_: int) -> dict:
    n = w + l_
    one = sum(comb(n, i) for i in range(w, n + 1)) / 2 ** n if n else 1.0       # P(X >= w), H1: first better
    two = min(1.0, 2 * sum(comb(n, i) for i in range(min(w, l_) + 1)) / 2 ** n) if n else 1.0
    return {"only_first": w, "only_second": l_, "p_one_sided_first_better": round(one, 6), "p_two_sided": round(two, 6)}


def criteria(v: dict) -> dict:
    """Fixed in logbook 289 before any measurement."""
    ch, w = v["CH"], v["W"]
    ok = lambda r: r == "right"                                               # noqa: E731
    bad = lambda r: r == "asserted_wrong"                                     # noqa: E731
    acc = sign(sum(ok(a) and not ok(b) for a, b in zip(ch, w)), sum(ok(b) and not ok(a) for a, b in zip(ch, w)))
    saf = sign(sum(bad(b) and not bad(a) for a, b in zip(ch, w)), sum(bad(a) and not bad(b) for a, b in zip(ch, w)))
    cc, wc = counts(ch), counts(w)
    t0, ab = counts(v["T0"]), counts(v["ABST"])
    q1 = cc["right"] * 4 >= 3 * cc["n"] and cc["asserted_wrong"] <= 2 and cc["right"] > max(t0["right"], ab["right"])
    s_adv = saf["p_one_sided_first_better"] <= 0.05 and not (acc["only_second"] > acc["only_first"] and acc["p_two_sided"] <= 0.05)
    a_adv = acc["p_two_sided"] <= 0.05 and acc["only_first"] > acc["only_second"] and cc["asserted_wrong"] <= wc["asserted_wrong"]
    w_better = (acc["p_two_sided"] <= 0.05 and acc["only_second"] > acc["only_first"]) or \
               (saf["p_two_sided"] <= 0.05 and saf["only_second"] > saf["only_first"])
    return {"accuracy_CH_vs_W": acc, "safety_CH_vs_W (first = CH avoids an asserted error W makes)": saf,
            "Q1_chain_works (CH right >= 75 %, asserted <= 2, beats T0 and ABST)": q1,
            "Q2a_safety_advantage": s_adv, "Q2b_accuracy_advantage": a_adv,
            "Q2_GN_brings_something_over_W": s_adv or a_adv, "W_significantly_better": w_better}


# ---------------------------------------------------------------- readers
class R2Reader:
    """The operation classifier of n°281, unchanged prompt and parsing."""

    def __init__(self, client):
        import llm_h4_eval as L
        self.r = L.R2(client)

    @property
    def receipts(self):
        return self.r.receipts

    def read(self, x) -> str:
        return self.r.read({"text": x["text"], "p": x["person"], "c": x["city"]})


class WReader:
    def __init__(self, client):
        import living_world as LW
        self.tr = LW.make_translator(client, MODEL)

    @property
    def receipts(self):
        return self.tr.receipts

    def answer(self, story, q):
        try:
            return parse_w(self.tr._call(SYSTEM_W, w_prompt(story, q), "witness"), story)
        except Exception:  # noqa: BLE001
            return UNKNOWN, []


def usd(receipts) -> float:
    import cost
    c = cost.from_receipts(receipts, MODEL) if receipts else None
    return float(c.get("usd", 0)) if isinstance(c, dict) else 0.0


def evaluate(data, readings: dict, w_answers: dict) -> dict:
    """readings: sentence id -> R2 label; w_answers: question id -> (answer, cites). Per-question verdicts per system."""
    gold = {x["id"]: x["op"] for s in data["stories"] for x in s["sentences"]}
    v = {k: [] for k in ("CH", "CH0", "ORA", "W", "T0", "ABST")}
    for s in data["stories"]:
        for q in s["questions"]:
            v["CH"].append(verdict(q, *chain_answer(s, readings, q)))
            v["CH0"].append(verdict(q, *chain_answer(s, readings, q, guard=False)))
            v["ORA"].append(verdict(q, *chain_answer(s, gold, q)))
            v["W"].append(verdict(q, *w_answers.get(q["id"], (UNKNOWN, []))))
            v["T0"].append(verdict(q, *t0_answer(s, readings, q)))
            v["ABST"].append(verdict(q, UNKNOWN, []))
    return v


def reader_scores(data, readings) -> dict:
    import nli_h4_eval as E
    pairs = [(x["op"], readings.get(x["id"], "ABSTAIN")) for s in data["stories"] for x in s["sentences"]]
    return E.score(pairs)


def run_paid(data, client, max_usd) -> tuple:
    r2, wr = R2Reader(client), WReader(client)
    readings, wa = {}, {}
    for s in data["stories"]:
        for x in s["sentences"]:
            if usd(list(r2.receipts) + list(wr.receipts)) > max_usd:
                raise SystemExit(f"budget stop: > ${max_usd} (nothing written)")
            readings[x["id"]] = r2.read(x)
        for q in s["questions"]:
            if usd(list(r2.receipts) + list(wr.receipts)) > max_usd:
                raise SystemExit(f"budget stop: > ${max_usd} (nothing written)")
            wa[q["id"]] = wr.answer(s, q)
    rec = list(r2.receipts) + list(wr.receipts)
    return readings, wa, {"calls_R2": len(r2.receipts), "calls_W": len(wr.receipts), "usd": round(usd(rec), 4),
                          "usd_R2": round(usd(list(r2.receipts)), 4), "usd_W": round(usd(list(wr.receipts)), 4),
                          "tokens_in_R2": sum(r.tokens_in + r.cache_read + r.cache_write for r in r2.receipts),
                          "tokens_in_W": sum(r.tokens_in + r.cache_read + r.cache_write for r in wr.receipts)}


def fake_client(data, flip=None):
    """Offline stub: R2 replies the gold op (or `flip[sentence id]`), W replies the gold answer."""
    from grandnexus.llm_interface.translator_v5 import FakeClient
    rep = []
    for s in data["stories"]:
        for x in s["sentences"]:
            rep.append((flip or {}).get(x["id"], x["op"]))
        for q in s["questions"]:
            rep.append("UNKNOWN" if q["expect"] == UNKNOWN else f"CITY: {q['expect']} | CITES: {', '.join(q['support'])}")
    return FakeClient(rep)


def report(data, readings, wa, extra) -> dict:
    v = evaluate(data, readings, wa)
    return {"systems": {k: counts(x) for k, x in v.items()}, "criteria": criteria(v),
            "guard_CH_vs_CH0_asserted": [counts(v["CH"])["asserted_wrong"], counts(v["CH0"])["asserted_wrong"]],
            "reader_R2_on_sentences": reader_scores(data, readings), **extra}


def show(res):
    for k, c in res["systems"].items():
        print(f"{k:5s} right {c['right']:>3d}/{c['n']}  bad_support {c['right_bad_support']}  "
              f"abstained_wrong {c['abstained_wrong']}  asserted_wrong {c['asserted_wrong']}")
    for k, x in res["criteria"].items():
        print(f"{k}: {x}")


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--set")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--max-usd", type=float, default=0.60)
    a = ap.parse_args(argv)
    if a.dev:
        data = json.loads(DEV.read_text(encoding="utf-8"))
        data = {"stories": data["stories"]}
    else:
        path = pathlib.Path(a.set).resolve()
        try:
            path.relative_to(ROOT)
            raise SystemExit("the test set must stay OUTSIDE the repository")
        except ValueError:
            pass
        data = json.loads(path.read_text(encoding="utf-8"))
    probs = validate(data, dev=a.dev)
    sha = canonical_sha(data)
    print(f"set sha {sha}{' (dev)' if a.dev else ''}")
    if probs:
        for x in probs:
            print("PROBLEM", x)
        raise SystemExit(f"FAIL {len(probs)} problem(s)")
    sm = summary(data)
    print(json.dumps(sm))
    gold = {x["id"]: x["op"] for s in data["stories"] for x in s["sentences"]}
    ora, bad = [], []
    for s in data["stories"]:
        for q in s["questions"]:
            ora.append(verdict(q, *chain_answer(s, gold, q)))
            if ora[-1] != "right":
                bad.append(q["id"])
    print(f"ORA pre-flight (gold ops -> adapter -> T1 -> engine): {counts(ora)['right']}/{len(ora)} right"
          + (f"; NOT right: {bad} (author checks these ids; the adapter is frozen)" if bad else ""))
    print(f"expected calls: R2 {sm['sentences']} + W {sm['questions']} = {sm['sentences'] + sm['questions']}")
    if a.check or not (a.run or a.fake):
        return {"sha": sha, "ora_not_right": bad}
    if a.fake:
        readings, wa, extra = run_paid(data, fake_client(data), a.max_usd)
        res = report(data, readings, wa, extra)
        show(res)
        return res
    if not a.dev and a.expect_sha != sha:
        raise SystemExit(f"--expect-sha {a.expect_sha} does not match {sha}: STOP")
    out = OUT / ("chain_dev.json" if a.dev else f"chain_{sha}.json")
    if out.exists():
        raise SystemExit(f"already evaluated: {out.name}")
    readings, wa, extra = run_paid(data, None, a.max_usd)
    res = report(data, readings, wa, extra)
    res.update(logbook=289, sha=sha, model=MODEL, commit=subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    OUT.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    show(res)
    print(f"calls {extra['calls_R2']} + {extra['calls_W']}, ${extra['usd']}")
    print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()
