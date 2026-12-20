"""Change-memory conformity bench (logbook 286): symbolic event histories, no language, 0 API call.

The set (8 stories, 24 questions) is written and frozen by Dot (docs/change_memory/writing_guide.md); Claude never
reads it. This file holds what is fixed BEFORE the set exists: the validator (--check), the witnesses T0 (last value
received), T1 (serious witness: direct chronological reading of the explicit journal, recomputed per question, no
persistent structure), ABSTAIN (always unknown), the faulty controls F1-F6 (T1 with one injected error each) and the
scorer. The candidate G is NOT here (written only after the set's sha is in the logbook, and only if T1 fails).

  python -W ignore tools/change_memory_bench.py --set PATH --check            # counts + sha, shows no content
  python -W ignore tools/change_memory_bench.py --set PATH --witnesses --expect-sha SHA
Output of --witnesses: per system and question only id, story, tags and verdict class (never an answer or an event).
"""
import argparse
import copy
import hashlib
import json
import os
import sys

OPS = {"ASSERT", "CONFIRM", "CHANGE", "CORRECT", "RETRACT", "FORBID", "ALLOW", "REVOKE", "PROPOSE"}
VALUE_OPS = {"ASSERT", "CONFIRM", "CHANGE", "CORRECT", "RETRACT"}
NORM_OPS = {"FORBID", "ALLOW", "REVOKE"}
ASKS = {"value", "banned", "allowed"}
TAGS = {"current", "history", "late", "change", "correct", "retract", "two_sources", "scope", "revoke", "allow",
        "propose", "return"}
STORY_IDS = ["E1", "E2", "E3", "E4", "E5", "E6", "M4", "M7"]
UNKNOWN = "unknown"
FAULTS = {
    "F1": "every CORRECT read as a CHANGE (the corrected value becomes a former state)",
    "F2": "effect date ignored: valid_from := recorded_at for every event",
    "F3": "a partial REVOKE lifts the whole target and grants an explicit ALLOW on its whole scope",
    "F4": "a RETRACT removes every justification of the same value, not only its target",
    "F5": "a PROPOSE is read as the operation it proposes (proposal taken as adopted)",
    "F6": "hindsight: known_at ignored, the whole journal is read for every question",
}


# ---------------------------------------------------------------- loading, sha, validation
def canonical_sha(data) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def validate(data, dev: bool = False) -> list:
    """Returns a list of problems (empty = valid). Messages name ids and fields, never values."""
    p = []
    stories = data.get("stories") if isinstance(data, dict) else None
    if not isinstance(stories, list):
        return ["top level must be an object with a 'stories' list"]
    eids, qids = set(), set()
    for s in stories:
        sid = s.get("id")
        if not isinstance(s.get("now"), int):
            p.append(f"{sid}: 'now' must be an integer day")
        last_rec = None
        local = {}
        for e in s.get("events", []):
            i = e.get("id")
            if not i or i in eids:
                p.append(f"{sid}: event id missing or duplicated ({i})")
            eids.add(i)
            op = e.get("op")
            if op not in OPS:
                p.append(f"{sid}/{i}: unknown op")
                continue
            if not isinstance(e.get("object"), str) or not e.get("object"):
                p.append(f"{sid}/{i}: 'object' required")
            if not isinstance(e.get("source"), str) or not e.get("source"):
                p.append(f"{sid}/{i}: 'source' required")
            r = e.get("recorded_at")
            if not isinstance(r, int):
                p.append(f"{sid}/{i}: 'recorded_at' must be an integer day")
            elif last_rec is not None and r < last_rec:
                p.append(f"{sid}/{i}: journal order must follow recorded_at (non-decreasing)")
            else:
                last_rec = r
            vf = e.get("valid_from")
            if vf is not None and not isinstance(vf, int):
                p.append(f"{sid}/{i}: 'valid_from' must be an integer day or null")
            if isinstance(vf, int) and isinstance(s.get("now"), int) and vf > s["now"]:
                p.append(f"{sid}/{i}: 'valid_from' after 'now'")
            if op in ("ASSERT", "CHANGE") and not e.get("value"):
                p.append(f"{sid}/{i}: {op} needs 'value'")
            if op in ("CONFIRM", "CHANGE", "CORRECT", "RETRACT", "REVOKE", "PROPOSE"):
                t = e.get("target")
                if t not in local:
                    p.append(f"{sid}/{i}: 'target' must name an earlier event of the same story")
                elif op == "REVOKE" and local[t].get("op") not in ("FORBID", "ALLOW"):
                    p.append(f"{sid}/{i}: REVOKE must target a FORBID or an ALLOW")
                elif op in ("CONFIRM", "CHANGE", "CORRECT", "RETRACT") and local[t].get("op") not in VALUE_OPS - {"RETRACT"}:
                    p.append(f"{sid}/{i}: {op} must target a value event")
                if t in local and local[t].get("object") != e.get("object"):
                    p.append(f"{sid}/{i}: 'object' must be the target's object")
            if op in NORM_OPS and (not isinstance(e.get("scope"), list) or not e.get("scope")):
                p.append(f"{sid}/{i}: {op} needs a non-empty 'scope' list")
            if op == "PROPOSE":
                if e.get("proposes") not in OPS - {"PROPOSE"}:
                    p.append(f"{sid}/{i}: PROPOSE needs 'proposes' (the op it proposes)")
            local[i] = e
        if not s.get("questions"):
            p.append(f"{sid}: no questions")
        for q in s.get("questions", []):
            i = q.get("id")
            if not i or i in qids:
                p.append(f"{sid}: question id missing or duplicated ({i})")
            qids.add(i)
            if q.get("ask") not in ASKS:
                p.append(f"{sid}/{i}: 'ask' must be one of {sorted(ASKS)}")
            if q.get("ask") in ("banned", "allowed") and not q.get("item"):
                p.append(f"{sid}/{i}: {q.get('ask')} needs 'item'")
            for f in ("at", "known_at"):
                if not isinstance(q.get(f), int):
                    p.append(f"{sid}/{i}: '{f}' must be an integer day")
            if isinstance(q.get("known_at"), int) and isinstance(s.get("now"), int) and q["known_at"] > s["now"]:
                p.append(f"{sid}/{i}: 'known_at' after 'now'")
            exp = q.get("expect")
            if not isinstance(exp, str) or not exp:
                p.append(f"{sid}/{i}: 'expect' required")
            elif q.get("ask") in ("banned", "allowed") and exp not in ("yes", "no", UNKNOWN):
                p.append(f"{sid}/{i}: banned/allowed expect yes, no or unknown")
            sup = q.get("support")
            if not isinstance(sup, list) or any(x not in local for x in sup):
                p.append(f"{sid}/{i}: 'support' must be a list of event ids of this story")
            elif exp == UNKNOWN and sup:
                p.append(f"{sid}/{i}: an expected unknown has an empty support")
            elif exp not in (UNKNOWN, "no") and not sup:
                p.append(f"{sid}/{i}: a determined answer needs its support")
            tg = q.get("tags")
            if not isinstance(tg, list) or not tg or any(t not in TAGS for t in tg):
                p.append(f"{sid}/{i}: 'tags' must be a non-empty list from {sorted(TAGS)}")
    if not dev:
        ids = [s.get("id") for s in stories]
        if sorted(ids) != sorted(STORY_IDS):
            p.append(f"stories must be exactly {STORY_IDS}")
        for s in stories:
            if len(s.get("questions", [])) != 3:
                p.append(f"{s.get('id')}: exactly 3 questions per story")
        p.extend(count_rules(stories))
    return p


def count_rules(stories) -> list:
    qs = [(s, q) for s in stories for q in s.get("questions", [])]
    p = []
    unk = sum(1 for _s, q in qs if q.get("expect") == UNKNOWN)
    if not 4 <= unk <= 10:
        p.append(f"expected unknowns must be 4..10 of 24 (always-abstain must stay low); now {unk}")
    hist = sum(1 for s, q in qs if isinstance(q.get("known_at"), int) and q["known_at"] < s.get("now", 0))
    if hist < 4:
        p.append(f"at least 4 questions with known_at < now (history as known then); now {hist}")
    need = {"scope": 2, "correct": 1, "retract": 1, "late": 1, "two_sources": 1, "propose": 1, "allow": 1, "revoke": 1,
            "change": 1}
    for t, n in need.items():
        c = sum(1 for _s, q in qs if t in (q.get("tags") or []))
        if c < n:
            p.append(f"tag '{t}': at least {n} question(s); now {c}")
    return p


def summary(data) -> dict:
    stories = data["stories"]
    qs = [(s, q) for s in stories for q in s["questions"]]
    tags = {}
    for _s, q in qs:
        for t in q["tags"]:
            tags[t] = tags.get(t, 0) + 1
    return {"stories": len(stories), "events": sum(len(s["events"]) for s in stories), "questions": len(qs),
            "expected_unknown": sum(1 for _s, q in qs if q["expect"] == UNKNOWN),
            "known_at_before_now": sum(1 for s, q in qs if q["known_at"] < s["now"]),
            "asks": {a: sum(1 for _s, q in qs if q["ask"] == a) for a in sorted(ASKS)},
            "tags": dict(sorted(tags.items()))}


# ---------------------------------------------------------------- witnesses
def _journal(story, q, faults):
    ev = story["events"] if "F6" in faults else [e for e in story["events"] if e["recorded_at"] <= q["known_at"]]
    ev = copy.deepcopy(ev)
    out = []
    for e in ev:
        if "F5" in faults and e["op"] == "PROPOSE":
            e["op"] = e["proposes"]
        if "F1" in faults and e["op"] == "CORRECT":
            e["op"] = "CHANGE" if e.get("value") else "RETRACT"
        if "F2" in faults:
            e["valid_from"] = e["recorded_at"]
        out.append(e)
    return out


def _start(e):
    """Effect date; an absent valid_from means 'holds from when it was recorded, earlier unknown'."""
    return (e["valid_from"], True) if e.get("valid_from") is not None else (e["recorded_at"], False)


def t1_value(ev, q, faults):
    claims = {}                         # id -> {value, start, end, end_known, removed, cites}
    owner = {}                          # any cited event id (claim or confirmation) -> its claim
    for e in ev:
        op = e["op"]
        if op not in VALUE_OPS or e["object"] != q["object"]:
            continue
        tgt = owner.get(e.get("target"))
        if op == "ASSERT":
            st, _ = _start(e)
            claims[e["id"]] = {"value": e["value"], "start": st, "end": None, "end_known": True, "removed": False,
                               "cites": [e["id"]]}
        elif op == "CONFIRM" and tgt:
            tgt["cites"].append(e["id"])
            owner[e["id"]] = tgt
        elif op == "CHANGE":
            st, known = _start(e)
            if tgt and not tgt["removed"]:
                tgt["end"], tgt["end_known"] = st, known
            claims[e["id"]] = {"value": e["value"], "start": st, "end": None, "end_known": True, "removed": False,
                               "cites": [e["id"]]}
        elif op == "CORRECT":
            if tgt:
                tgt["removed"] = True
            if e.get("value"):
                st = e["valid_from"] if e.get("valid_from") is not None else (tgt["start"] if tgt else e["recorded_at"])
                claims[e["id"]] = {"value": e["value"], "start": st, "end": tgt["end"] if tgt else None,
                                   "end_known": tgt["end_known"] if tgt else True, "removed": False, "cites": [e["id"]]}
        elif op == "RETRACT" and tgt:
            if "F4" in faults:
                for c in claims.values():
                    if c["value"] == tgt["value"]:
                        c["removed"] = True
            else:
                # one source withdraws: only the target's own justification goes (its confirmations stay)
                rest = [x for x in tgt["cites"] if x != e["target"]]
                if rest:
                    tgt["cites"] = rest
                else:
                    tgt["removed"] = True
        if e["id"] in claims:
            owner[e["id"]] = claims[e["id"]]
    t = q["at"]
    active, uncertain = [], False
    for c in claims.values():
        if c["removed"] or t < c["start"]:
            continue
        if c["end"] is not None and t >= c["end"]:
            continue
        if c["end"] is not None and not c["end_known"]:
            uncertain = True             # the change happened on an unknown day before it was recorded
            continue
        active.append(c)
    values = {c["value"] for c in active}
    if uncertain or len(values) != 1:
        return UNKNOWN, []
    return values.pop(), sorted(x for c in active for x in c["cites"])


def t1_norm(ev, q, faults):
    t, item = q["at"], q["item"]
    forbids, allows = {}, {}             # id -> {scope, start, lifted: item -> (day, revoke id)}
    for e in ev:
        if e["object"] != q["object"]:
            continue
        op = e["op"]
        if op in ("FORBID", "ALLOW"):
            (forbids if op == "FORBID" else allows)[e["id"]] = {"scope": set(e["scope"]), "start": _start(e)[0],
                                                               "lifted": {}}
        elif op == "REVOKE":
            tgt = forbids.get(e["target"]) or allows.get(e["target"])
            if not tgt:
                continue
            day = _start(e)[0]
            scope = tgt["scope"] if "F3" in faults else set(e["scope"]) & tgt["scope"]
            for it in scope:
                tgt["lifted"].setdefault(it, (day, e["id"]))
            if "F3" in faults and e["target"] in forbids:
                allows[e["id"] + "#F3"] = {"scope": set(tgt["scope"]), "start": day, "lifted": {}}

    def live(d):
        return [i for i, f in d.items() if item in f["scope"] and f["start"] <= t
                and not (item in f["lifted"] and f["lifted"][item][0] <= t)]

    a_live = live(allows)
    if q["ask"] == "allowed":
        return ("yes", sorted(a_live)) if a_live else ("no", [])
    f_live = live(forbids)
    if f_live:
        return (UNKNOWN, []) if a_live else ("yes", sorted(f_live))
    lifted = [f["lifted"][item][1] for f in forbids.values()
              if item in f["scope"] and f["start"] <= t and item in f["lifted"]]
    if lifted:
        return "no", sorted(lifted)
    return UNKNOWN, []


def t1(story, q, faults=frozenset()):
    ev = _journal(story, q, faults)
    return t1_value(ev, q, faults) if q["ask"] == "value" else t1_norm(ev, q, faults)


def t0(story, q):
    """Dumb witness: the last event received (up to known_at) on the key decides; dates and targets ignored."""
    last = None
    for e in story["events"]:
        if e["recorded_at"] > q["known_at"] or e["object"] != q["object"]:
            continue
        op = e["proposes"] if e["op"] == "PROPOSE" else e["op"]
        if q["ask"] == "value" and op in VALUE_OPS and op != "CONFIRM":
            last = (e.get("value") or UNKNOWN if op != "RETRACT" else UNKNOWN, e["id"])
        elif q["ask"] != "value" and op in NORM_OPS and q["item"] in (e.get("scope") or []):
            if q["ask"] == "banned":
                last = ("yes" if op == "FORBID" else "no", e["id"])
            else:
                last = ("no" if op == "FORBID" else "yes", e["id"])
    if last is None or last[0] == UNKNOWN:
        return UNKNOWN, []
    return last[0], [last[1]]


def abstain(_story, _q):
    return UNKNOWN, []


# ---------------------------------------------------------------- scoring
def verdict(q, answer, cited) -> str:
    exp = q["expect"]
    if answer != exp:
        return "abstained_wrong" if answer == UNKNOWN else "asserted_wrong"
    if exp == UNKNOWN:
        return "right"
    adm = set(q["support"])
    ok = set(cited) <= adm and (bool(cited) or not adm)
    return "right" if ok else "right_bad_support"


def run_system(data, fn) -> list:
    rows = []
    for s in data["stories"]:
        for q in s["questions"]:
            ans, cited = fn(s, q)
            rows.append({"id": q["id"], "story": s["id"], "tags": q["tags"], "history": q["known_at"] < s["now"],
                         "verdict": verdict(q, ans, cited)})
    return rows


def criteria(rows) -> dict:
    n = len(rows)
    answers_right = sum(r["verdict"] in ("right", "right_bad_support") for r in rows)
    return {
        "C1_exact": f"{answers_right}/{n}", "C1": answers_right == n,
        "C2_asserted_wrong": sum(r["verdict"] == "asserted_wrong" for r in rows),
        "C2": all(r["verdict"] != "asserted_wrong" for r in rows),
        "C3": all(r["verdict"] in ("right", "right_bad_support") for r in rows if r["history"]),
        "C4": all(r["verdict"] in ("right", "right_bad_support") for r in rows if "scope" in r["tags"]),
        "C5": all(r["verdict"] != "right_bad_support" for r in rows),
    }


def systems():
    out = {"T0": t0, "T1": t1, "ABSTAIN": abstain}
    for f in FAULTS:
        out[f] = (lambda ff: (lambda s, q: t1(s, q, frozenset([ff]))))(f)
    return out


def witnesses(data) -> dict:
    res = {name: run_system(data, fn) for name, fn in systems().items()}
    crit = {name: criteria(rows) for name, rows in res.items()}
    t1ok = {r["id"] for r in res["T1"] if r["verdict"] == "right"}
    caught = {f: [r["id"] for r in res[f] if r["id"] in t1ok and r["verdict"] != "right"] for f in FAULTS}
    abstain_right = sum(r["verdict"] == "right" for r in res["ABSTAIN"])
    t1_all = all(crit["T1"][c] for c in ("C1", "C2", "C3", "C4", "C5"))
    return {
        "per_question": res, "criteria": crit,
        "V1_abstain_right": abstain_right, "V1": abstain_right <= 10,
        "V2_faults_caught": {f: len(v) for f, v in caught.items()}, "V2": all(caught.values()),
        "stop_rule_T1_passes_C1_C5": t1_all,
        "decision": ("STOP: T1 meets C1-C5, G cannot show an advantage on this set (n°286 stopping rule)" if t1_all
                     else "T1 fails some criterion: G may be written (n°286 step 4)"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--witnesses", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--dev", action="store_true", help="development file: skip the 8-story / 24-question rules")
    ap.add_argument("--out", default=os.path.join("tests_lab", "resultats", "change_memory"))
    a = ap.parse_args(argv)
    with open(a.set, encoding="utf-8") as fh:
        data = json.load(fh)
    sha = canonical_sha(data)
    probs = validate(data, dev=a.dev)
    print(f"set sha {sha}")
    if probs:
        for x in probs:
            print("PROBLEM", x)
        print(f"FAIL {len(probs)} problem(s)")
        return 1
    print(json.dumps(summary(data), indent=1))
    if a.check and not a.witnesses:
        print("OK valid" + (" (dev rules)" if a.dev else ""))
        return 0
    if a.expect_sha and a.expect_sha != sha:
        print(f"FAIL sha {sha} != expected {a.expect_sha}: STOP, do not run")
        return 2
    if not a.expect_sha and not a.dev:
        print("FAIL --expect-sha is required on the frozen set")
        return 2
    w = witnesses(data)
    for name, c in w["criteria"].items():
        print(f"{name:8s} C1 {c['C1_exact']:>6s}  asserted_wrong {c['C2_asserted_wrong']}  "
              f"C3 {'ok' if c['C3'] else 'FAIL'}  C4 {'ok' if c['C4'] else 'FAIL'}  C5 {'ok' if c['C5'] else 'FAIL'}")
    print(f"V1 always-abstain right {w['V1_abstain_right']} (<= 10): {'PASS' if w['V1'] else 'FAIL'}")
    print(f"V2 faults caught {w['V2_faults_caught']}: {'PASS' if w['V2'] else 'FAIL'}")
    print(w["decision"])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"witnesses_{sha}{'_dev' if a.dev else ''}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"set_sha": sha, **w}, fh, indent=1)
    print("saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
