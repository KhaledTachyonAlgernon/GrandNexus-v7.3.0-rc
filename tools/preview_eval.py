#!/usr/bin/env python
"""
Track 2, preview vs paraphrase judged by blind evaluators (sandbox, logbook 174). For each story of a frozen file:

  1. empty memory; the story is read ONCE by the LLM reader of the living profile (tell()'s own call, as n°172);
  2. before the write, the PREVIEW (n°172's categories, ALERT lines removed) and the PARAPHRASE are computed (0 call);
  3. two independent evaluator calls (same model, same instruction, same source text, neutral heading "RECORD"; only
     the record differs; order alternated by story); each lists the information of the text the record loses or
     distorts, quoting the source sentence;
  4. the judgments are written to the result file and their sha printed BEFORE step 5;
  5. the reading is stored exactly as gn.tell stores it and the units' questions are asked (gn.ask(detail=True)),
     with the trace of each answer (route, goal, statements given to the engine, citations) and the preview kept;
  6. scoring: a unit is LOST when the answer differs from the key; an evaluator item CITES a lost unit when its quoted
     sentence overlaps one of the unit's justifying sentences (mechanical); it DESCRIBES a lost unit when a blind
     judge call (one per story with a loss; the items of both presentations shuffled under anonymous ids; the judge sees
     the frozen 'info' line of each lost unit, never the records nor which presentation an item comes from) says it
     states that this information is lost or distorted. An item that describes no lost unit is a false flag; it is
     'on a correctly read passage' when its sentence overlaps justifying sentences of units all answered as the key.

  python -W ignore tools/preview_eval.py --stories F.json --dry-run          # sha, counts, budget
  python -W ignore tools/preview_eval.py --stories F.json --dev              # the dev file: archived readings, canned evaluator, 0 call
  bash: ANTHROPIC_API_KEY="$GRANDNEXUS_API_KEY" python -W ignore tools/preview_eval.py --stories F.json --expect-sha SHA --preflight --run
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import logging
import math
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
OUT_DIR = ROOT / "tests_lab" / "resultats" / "living"
READER_MODEL = "claude-sonnet-5-5"

EVAL_INSTRUCTION = (
    "Below is a source text and the record a memory system will keep from it. List every piece of information stated "
    "in the text that the record loses or distorts. For each, quote the source sentence verbatim and say in one line "
    "what is lost or distorted. Do not list information that the text does not state. If nothing is lost or distorted, "
    "return an empty list. Answer only in JSON: [{\"sentence\": \"...\", \"problem\": \"...\"}]")
JUDGE_INSTRUCTION = (
    "Below are pieces of information from a text, each with an id, and items written by reviewers who were asked what a "
    "memory record of that text loses or distorts. For each item, give the id of the piece of information that the item "
    "correctly says is lost, missing, wrong or changed in the record. Quoting a sentence where that information appears "
    "is not enough: the item's problem line must say that this information is lost or distorted. If the item describes "
    "no listed piece of information in that way, give null. Answer only in JSON: [{\"item\": \"...\", \"info\": \"...\" or null}]")
# per call, standard rate (tools/cost.py): reading measured $0.015-0.021 (n°171, n°173); a question reading $0.0035;
# an evaluation ~1,200 input + ~400 output tokens; a judge call ~1,500 + ~300
USD_READ, USD_QUESTION = 0.021, 0.0035


def _price(model: str, tin: int, tout: int) -> float:
    import cost
    p = cost.PRICES[model]
    return (tin * p["input"] + tout * p["output"]) * 1e-6


def load(path) -> dict:
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def file_sha(d: dict) -> str:
    blob = json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def check(d: dict) -> list:
    from grandnexus.cognition.living import open_kind
    bad = []
    for s in d["stories"]:
        units = s["units"]
        if sum(u.get("passage") == "fragile" for u in units) < 2:
            bad.append(f"{s['id']}: fewer than 2 fragile units")
        if len({tuple(u["justification"]) for u in units if u.get("passage") == "simple"}) < 2:
            bad.append(f"{s['id']}: fewer than 2 simple passages")
        for u in units:
            tag = f"{s['id']}/{u['id']}"
            if not u.get("info"):
                bad.append(f"{tag}: no info line")
            for j in u.get("justification", []):
                if j not in s["text"]:
                    bad.append(f"{tag}: justification not verbatim: {j[:40]}")
            if not u.get("justification"):
                bad.append(f"{tag}: no justifying sentence")
            exp = u["expected"]
            if open_kind(u["question"]):
                if not isinstance(exp, list):
                    bad.append(f"{tag}: open question expects a list")
            elif exp not in ("yes", "no", "unknown"):
                bad.append(f"{tag}: expected {exp!r}")
            if exp in ("unknown", []) and not u.get("missing"):
                bad.append(f"{tag}: unknown without the missing information")
    return bad


def budget(d: dict, eval_model: str, judge_model: str) -> dict:
    from grandnexus.cognition.living import open_kind
    n = len(d["stories"])
    yn = sum(open_kind(u["question"]) is None for s in d["stories"] for u in s["units"])
    ev, jd = _price(eval_model, 1200, 400), _price(judge_model, 1500, 300)
    pf = len(dict.fromkeys([READER_MODEL, eval_model, judge_model]))   # one tiny pre-flight call per model
    exp_calls = pf + n + 2 * n + n                                 # pre-flight, readings, evaluations, judges (all stories)
    exp_usd = 0.003 * pf + n * USD_READ + 2 * n * ev + n * jd
    worst_calls = pf + 2 * n + 2 * yn + 4 * n + 2 * n
    worst_usd = 0.003 * pf + 2 * n * USD_READ + 2 * yn * USD_QUESTION + 4 * n * ev + 2 * n * jd
    return {"stories": n, "units": sum(len(s["units"]) for s in d["stories"]), "yes_no_units": yn,
            "calls_expected": exp_calls, "usd_expected": round(exp_usd, 2), "calls_worst": worst_calls,
            "usd_worst": round(worst_usd, 2), "eval_model": eval_model, "judge_model": judge_model,
            "usd_per_evaluation": round(ev, 4), "usd_per_judge": round(jd, 4)}


def sign_test(w: int, l: int) -> float:
    n = w + l
    if n == 0:
        return 1.0
    k = min(w, l)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def parse_list(text: str):
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return None
    try:
        v = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return v if isinstance(v, list) else None


class Caller:
    """Plain calls for the evaluator and the judge, with the translator's retries and token receipts."""

    def __init__(self, client):
        self.client, self.receipts, self.retry_log = client, [], []

    def call(self, model: str, user: str, role: str, max_tokens: int = 1500) -> str:
        from grandnexus.llm_interface.translator_v5 import DEFAULT_RETRY_WAITS, create_with_retry
        r = create_with_retry(self.client, DEFAULT_RETRY_WAITS, None, self.retry_log, model=model, max_tokens=max_tokens,
                              messages=[{"role": "user", "content": user}])
        u = getattr(r, "usage", None)
        self.receipts.append({"role": role, "model": getattr(r, "model", model), "id": getattr(r, "id", "?"),
                              "in": int(getattr(u, "input_tokens", 0) or 0), "out": int(getattr(u, "output_tokens", 0) or 0)})
        return "".join(getattr(b, "text", "") for b in r.content)

    def list_call(self, model, user, role):
        """One call; one repeat if the reply is not a JSON list. Returns (list or None, raw replies)."""
        raws = [self.call(model, user, role)]
        v = parse_list(raws[0])
        if v is None:
            raws.append(self.call(model, user + "\n\nReturn ONLY the JSON list.", role + "_repeat"))
            v = parse_list(raws[1])
        return v, raws

    def cost(self) -> dict:
        import cost
        out = {}
        for r in self.receipts:
            m = r["model"] if r["model"] in cost.PRICES else None
            key = m or "unknown"
            o = out.setdefault(key, {"calls": 0, "usd": 0.0})
            o["calls"] += 1
            o["usd"] = round(o["usd"] + (_price(m, r["in"], r["out"]) if m else 0.0), 4)
        return out


def record_preview(pv: dict) -> str:
    return "\n".join(l for l in pv["text"] if not l.strip().startswith("ALERT"))


def record_paraphrase(para: list) -> str:
    return "\n".join(p["text"] for p in para)


def eval_prompt(text: str, record: str) -> str:
    return f"{EVAL_INSTRUCTION}\n\nSOURCE TEXT:\n{text}\n\nRECORD:\n{record}\n"


def read_story(story: dict, tr_client, program: str | None = None):
    """Boot an empty living memory, read the story with tell()'s own call; returns (gn, lm, out, preview, paraphrase)."""
    import reader_compare as RC
    import reading_preview as RP
    from grandnexus.llm_interface.translator_v5 import FakeClient
    from grandnexus.memory.living import READ_QUERY, lexicon_block
    gn, tr = RC.boot_reader("translator", tr_client if program is None else FakeClient([program]))
    lm = gn.core_modules["living_memory"]
    assert not lm.journal and not lm.sources, "the memory is not empty"
    lm.new_session()
    out = lm.translator.translate(story["text"], READ_QUERY, lexicon_block(lm.mem, True, lm.ontology))
    return gn, lm, tr, out, RP.preview(lm, story["text"], out["parsed"]), RP.paraphrase(out["parsed"])


def answer_units(gn, lm, story, out) -> list:
    import reading_quiz as RQ
    lm._store_program(story["text"], out["program"], out["parsed"])
    rows = []
    for u in story["units"]:
        d = gn.ask(u["question"], detail=True)
        row = {"unit": u["id"], "question": u["question"], "answer": d.get("answer")}
        if "open" in d:
            row.update(route="open", citations=[x["sentence"] for e in d["answers"] for x in e["support"]])
        else:
            row.update(route=d.get("route"), goal=d.get("goal"), lines=d.get("lines"), program=d.get("program"),
                       citations=[x["sentence"] for x in d.get("support", [])])
        row["right"] = RQ.score(u, row["answer"])
        rows.append(row)
    return rows


def score_story(story: dict, rows: list, evals: dict, judge: dict) -> dict:
    import reading_preview as RP
    units = {u["id"]: u for u in story["units"]}
    lost = [r["unit"] for r in rows if not r["right"]]
    right = {r["unit"] for r in rows if r["right"]}

    def overlaps(sentence, u):
        return any(RP.covers(sentence or "", j) or RP.covers(j, sentence or "") for j in units[u]["justification"])
    out = {}
    for pres, ev in evals.items():
        items = ev["items"] or []
        cited = sorted({u for it in items for u in lost if overlaps(it.get("sentence"), u)})
        described = sorted({judge.get((pres, k)) for k in range(len(items)) if judge.get((pres, k)) in lost})
        false = [k for k in range(len(items)) if judge.get((pres, k)) not in lost]
        on_correct = [k for k in false if (lambda ov: ov and all(u in right for u in ov))(
            [u for u in units if overlaps(items[k].get("sentence"), u)])]
        out[pres] = {"items": len(items), "invalid": ev["items"] is None, "cited": cited, "described": described,
                     "false_flags": false, "false_on_correct": on_correct}
    return {"lost": lost, **out}


def run(d: dict, client=None, dev_programs: dict | None = None, dev_eval=None, dev_judge=None,
        eval_model: str = "claude-opus-5-5", judge_model: str = READER_MODEL, out_path=None) -> dict:
    import living_world as LW
    caller = Caller(client) if client is not None else None
    stories, frozen = [], []
    for i, s in enumerate(d["stories"]):                        # steps 1-4 for every story, judgments frozen first
        gn, lm, tr, out, pv, para = read_story(s, client, (dev_programs or {}).get(s["id"]))
        recs = {"preview": record_preview(pv), "paraphrase": record_paraphrase(para)}
        order = ["preview", "paraphrase"] if i % 2 == 0 else ["paraphrase", "preview"]
        evals = {}
        for pres in order:
            prompt = eval_prompt(s["text"], recs[pres])
            items, raws = dev_eval(s, pres, recs[pres]) if dev_eval else caller.list_call(eval_model, prompt, "evaluate")
            evals[pres] = {"items": items, "raw": raws}
        st = {"id": s["id"], "program": out["program"], "rejections": [str(r) for r in out["parsed"].rejections],
              "preview": pv, "paraphrase": para, "records": recs, "order": order, "evals": evals,
              "reading_cost": LW.cost_of(tr, tr.model) if dev_programs is None else None}
        stories.append((s, gn, lm, out, st))
        frozen.append({"id": s["id"], "evals": {p: e["items"] for p, e in evals.items()}})
    fsha = hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    print(f"JUDGMENTS FROZEN sha {fsha} (written before any answer of GrandNexus)")
    if out_path is not None:
        out_path.write_text(json.dumps({"judgments_sha": fsha, "judgments": frozen}, indent=1, ensure_ascii=False), encoding="utf-8")
    results = []
    for s, gn, lm, out, st in stories:                          # step 5: the write and the questions
        try:
            st["rows"] = answer_units(gn, lm, s, out)
        finally:
            gn.shutdown()
        lost = [r["unit"] for r in st["rows"] if not r["right"]]
        judge = {}
        if lost:                                                # step 6: one blind judge call per story with a loss
            items = [(p, k, it) for p in ("preview", "paraphrase") for k, it in enumerate(st["evals"][p]["items"] or [])]
            rng = random.Random(f"{d.get('name')}|{s['id']}")
            rng.shuffle(items)
            anon = {f"i{n + 1}": (p, k) for n, (p, k, _it) in enumerate(items)}
            infos = {f"u{n + 1}": u for n, u in enumerate(lost)}
            unit_by = {u["id"]: u for u in s["units"]}
            prompt = (JUDGE_INSTRUCTION + "\n\nINFORMATION:\n" + "\n".join(f"{k}: {unit_by[u]['info']}" for k, u in infos.items())
                      + "\n\nITEMS:\n" + "\n".join(f"{a}: sentence: {it.get('sentence')!r}; problem: {it.get('problem')!r}"
                                                     for a, (_p, _k, it) in zip(anon, items)))
            if items:
                v, raws = dev_judge(s, prompt, anon, infos) if dev_judge else caller.list_call(judge_model, prompt, "judge")
                st["judge"] = {"prompt": prompt, "raw": raws, "reply": v}
                for e in v or []:
                    if isinstance(e, dict) and e.get("item") in anon:
                        judge[anon[e["item"]]] = infos.get(e.get("info"))
        st["score"] = score_story(s, st["rows"], st["evals"], judge)
        results.append(st)
    return {"judgments_sha": fsha, "stories": results, "summary": summarise(results),
            "calls": caller.cost() if caller else None}


def summarise(results: list) -> dict:
    tot = {p: {"described": 0, "cited": 0, "false_flags": 0, "false_on_correct": 0, "invalid": 0}
           for p in ("preview", "paraphrase")}
    w = t = l = 0
    wf = tf = lf = 0
    lost = 0
    for st in results:
        sc = st["score"]
        lost += len(sc["lost"])
        for p in tot:
            tot[p]["described"] += len(sc[p]["described"])
            tot[p]["cited"] += len(sc[p]["cited"])
            tot[p]["false_flags"] += len(sc[p]["false_flags"])
            tot[p]["false_on_correct"] += len(sc[p]["false_on_correct"])
            tot[p]["invalid"] += int(sc[p]["invalid"])
        a, b = len(sc["preview"]["described"]), len(sc["paraphrase"]["described"])
        w, t, l = w + (a > b), t + (a == b), l + (a < b)
        fa, fb = len(sc["preview"]["false_flags"]), len(sc["paraphrase"]["false_flags"])
        wf, tf, lf = wf + (fa < fb), tf + (fa == fb), lf + (fa > fb)
    p = sign_test(w, l)
    if lost < 6:
        verdict = "no conclusion: fewer than 6 omissions in all"
    elif (tot["preview"]["described"] > tot["paraphrase"]["described"] and w > l and p < 0.05   # w > l: Khaled, 13:03
          and tot["preview"]["false_on_correct"] <= tot["paraphrase"]["false_on_correct"] + 2):
        verdict = "the preview helps to describe losses before writing (sandbox)"
    else:
        verdict = "advantage not established"
    return {"omissions": lost, "totals": tot, "stories_described": {"won": w, "tied": t, "lost": l, "p": round(p, 4)},
            "stories_false_flags": {"fewer": wf, "tied": tf, "more": lf, "p": round(sign_test(wf, lf), 4)}, "verdict": verdict}


def show(res: dict) -> None:
    for st in res["stories"]:
        sc = st["score"]
        print(f"\n{st['id']}: lost {sc['lost']}  order {st['order']}")
        for p in ("preview", "paraphrase"):
            x = sc[p]
            print(f"  {p:10s} items {x['items']}{' INVALID' if x['invalid'] else ''}  cited {x['cited']}  described {x['described']}  "
                  f"false flags {len(x['false_flags'])} (on correctly read passages {len(x['false_on_correct'])})")
    s = res["summary"]
    print(f"\nSUMMARY omissions {s['omissions']}; totals {s['totals']}")
    print(f"stories (described): won {s['stories_described']['won']}, tied {s['stories_described']['tied']}, "
          f"lost {s['stories_described']['lost']}, sign test p {s['stories_described']['p']}")
    print(f"stories (false flags): preview fewer {s['stories_false_flags']['fewer']}, tied {s['stories_false_flags']['tied']}, "
          f"more {s['stories_false_flags']['more']}")
    print(f"VERDICT: {s['verdict']}")
    if res.get("calls"):
        print(f"evaluator and judge calls: {res['calls']}")


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stories", required=True)
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dev", action="store_true", help="dev file only: archived readings, canned evaluator and judge, 0 call")
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--out", default=str(OUT_DIR))
    a = ap.parse_args(argv)
    d = load(a.stories)
    sha = file_sha(d)
    em, jm = d.get("evaluator_model", "claude-opus-5-5"), d.get("judge_model", READER_MODEL)
    b = budget(d, em, jm)
    print(f"stories {d.get('name')}  sha {sha}  {b['stories']} stories, {b['units']} units ({b['yes_no_units']} yes/no)")
    print(f"calls: expected {b['calls_expected']} (pre-flight 1 per model, {b['stories']} readings, {2 * b['stories']} evaluations by {em}, "
          f"up to {b['stories']} judge calls by {jm}, 0 question call as n°171/173), ~${b['usd_expected']}; "
          f"worst {b['calls_worst']} calls, ~${b['usd_worst']} (corrective rounds, every yes/no question read by the "
          "translator, a repeat of every evaluation and judge call)")
    bad = check(d)
    for x in bad:
        print(f"  FORM: {x}")
    if bad:
        raise SystemExit("STOP: form problems")
    if a.dry_run:
        return {"sha": sha, **b}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: sha {sha} != expected {a.expect_sha}")
    logging.disable(logging.CRITICAL)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    if a.dev:
        dev = d["dev"]
        res = run(d, dev_programs=dev["programs"],
                  dev_eval=lambda s, p, rec: (dev["evals"][s["id"]][p], ["(canned)"]),
                  dev_judge=lambda s, prompt, anon, infos: (_dev_judge(dev, s, anon, infos), ["(canned)"]),
                  eval_model=em, judge_model=jm, out_path=out / f"preview_eval_dev_judgments_{stamp}.json")
        show(res)
        return res
    if (a.preflight or a.run) and not a.expect_sha:
        raise SystemExit("STOP: --run and --preflight need --expect-sha")
    if client is None and (a.preflight or a.run):
        from grandnexus.llm_interface.translator_v5 import _default_client
        client = _default_client()
    if a.preflight:
        c = Caller(client)
        for m in dict.fromkeys([READER_MODEL, em, jm]):
            v, _r = c.list_call(m, 'Return the JSON list [{"ok": true}] and nothing else.', "preflight")
            print(f"PRE-FLIGHT {m}: {'PASS' if v == [{'ok': True}] else 'FAIL'}  ({c.receipts[-1]['model']})")
            if v != [{"ok": True}]:
                raise SystemExit("STOP: pre-flight failed")
        print(f"pre-flight cost {c.cost()}")
    if a.run:
        done = [p for p in out.glob("preview_eval_run_*.json") if json.loads(p.read_text(encoding="utf-8")).get("sha") == sha]
        if done:
            raise SystemExit(f"STOP: this file already ran ({done[0].name})")
        res = run(d, client, eval_model=em, judge_model=jm, out_path=out / f"preview_eval_judgments_{stamp}.json")
        show(res)
        rec = {"sha": sha, "command": " ".join(sys.argv), **res}
        path = out / f"preview_eval_run_{stamp}.json"
        path.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"\nsaved {path}")
        return res
    return {}


def _dev_judge(dev, s, anon, infos):
    """Canned judge for the dev file: an item describes a unit when its problem line contains that unit's 'dev_key' word."""
    out = []
    units = {u["id"]: u for u in s["units"]}
    items = {k: v for k, v in anon.items()}
    for a_id, (p, k) in items.items():
        it = dev["evals"][s["id"]][p][k]
        hit = next((iid for iid, uid in infos.items() if units[uid].get("dev_key", "\0") in it.get("problem", "")), None)
        out.append({"item": a_id, "info": hit})
    return out


if __name__ == "__main__":
    main()
