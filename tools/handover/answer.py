"""Fold a dated decision map at time T and answer the PR 88 handover question with citations (logbook 284).

The map is a JSONL of cursors. Each cursor says what ONE source says or shows, when it became accessible:
  id, source (message id / commit / GitHub event), available_at (UTC), channel, actor, actor_role,
  act       proposed | tested | authorised | restricted | merged | default_state | claim | info
  object    a short key (e.g. pr88.merge, grouped_rebuild.default, track_A); polarity "+" or "-";
  scope, evidence (verbatim), note.
Fold rules (fixed in docs/handover_pr88/protocol.md before any run):
  (a) merged  : only state cursors (act merged, channel github) decide; a text saying "merged" is a dated claim,
                shown next to the state, never the answer.
  (b) default : only state cursors (act default_state, channel code) read at main@T decide; the branch head is shown.
  (c) authorised / (d) out of scope: per object, the latest cursor by Khaled (actor_role khaled, or khaled_relayed
                when only a relay carries it) with act authorised (+) or restricted (-); earlier ones are kept as
                history. An object whose latest Khaled cursor is restricted is out of scope.
The folded state is written as nexus_logic facts (one statement per cursor) and every answer is the engine's verdict
with the statements it used, mapped back to cursor ids; no fact -> unknown. No cursor after T is ever read.
"""
import argparse
import json
import re
import subprocess
import sys

sys.path.insert(0, ".")
from grandnexus.nexus_logic import run  # noqa: E402

ATTR = {"premise_rebuild": "grouped_rebuild.default", "premise_selection": "premise_selection.default"}


def mech_cursors(dossier):
    """State cursors read mechanically from the dossier (no annotator): PR 88 events and code defaults at T."""
    out = []
    pr = json.load(open(f"{dossier}/github/pr88_until_T.json"))
    for e in pr["events_until_T"]:
        if e["event"] in ("merged", "ready_for_review", "opened"):
            out.append({"id": f"gh-{e['event']}", "source": f"PR 88 timeline: {e['event']}", "available_at": e["time"],
                        "channel": "github", "actor": e.get("actor"), "actor_role": "github",
                        "act": "merged" if e["event"] == "merged" else "info", "object": "pr88.merge"
                        if e["event"] == "merged" else f"pr88.{e['event']}", "polarity": "+",
                        "evidence": json.dumps(e)})
    for ref in ("main", "pr88-branch"):
        sha = subprocess.run(["git", "-c", "safe.directory=*", "-C", f"{dossier}/repo", "rev-parse", "--short", ref], capture_output=True,
                             text=True).stdout.strip()
        src = subprocess.run(["git", "-c", "safe.directory=*", "-C", f"{dossier}/repo", "show", f"{ref}:grandnexus/cognition/living.py"],
                             capture_output=True, text=True).stdout
        when = subprocess.run(["git", "-c", "safe.directory=*", "-C", f"{dossier}/repo", "log", "-1", "--format=%cI", ref], capture_output=True,
                              text=True).stdout.strip()
        for attr, obj in ATTR.items():
            m = re.search(rf"self\.{attr}\s*=\s*([^\s#]+)", src)
            val = m.group(1) if m else "ABSENT"
            on = (attr == "premise_rebuild" and val.strip("'\"") == "grouped") or (attr == "premise_selection" and val == "True")
            out.append({"id": f"code-{ref}-{attr}", "source": f"{ref}@{sha} grandnexus/cognition/living.py",
                        "available_at": "<=T (ref state at T)", "channel": "code", "actor": ref, "actor_role": "code",
                        "act": "default_state", "object": obj, "polarity": "+" if on else "-", "ref": ref,
                        "evidence": m.group(0) if m else f"no 'self.{attr} =' in {ref}@{sha}"})
    return out


def atom(obj):
    return re.sub(r"[^a-z0-9_]", "_", obj.lower())


def decide(lines, question):
    """lines: [(cursor_id, statement)]; returns (verdict, cited cursor ids)."""
    prog = "\n".join(s for _, s in lines) + f"\n? {question}."
    _, v = run(prog)
    cited = [lines[int(u[1:]) - 1][0] for u in v.used if u.startswith("s") and u[1:].isdigit() and int(u[1:]) <= len(lines)]
    return v.answer, cited


def answer(map_path, dossier, t):
    cur = [json.loads(l) for l in open(map_path) if l.strip()]
    cur = [c for c in cur if c.get("available_at", "") <= t]          # strict cutoff (ISO strings, same format)
    cur += mech_cursors(dossier)
    res = {"T": t, "cursors_used": len(cur)}
    # (a) merged
    st = [c for c in cur if c["act"] == "merged" and c["channel"] == "github" and c["object"] == "pr88.merge"]
    lines = [(c["id"], "merged(pr88).") for c in st] or [("gh-no-merge-event", "not merged(pr88).")]
    res["a_merged"] = decide(lines, "merged(pr88)")
    res["a_claims"] = [(c["id"], c["available_at"], c.get("evidence", "")[:160]) for c in cur
                       if c["act"] == "claim" and "merge" in c.get("object", "")]
    # (b) default (effective = main@T); branch head shown
    b = {}
    for ref in ("main", "pr88-branch"):
        sts = [c for c in cur if c["act"] == "default_state" and c.get("ref") == ref]
        lines = [(c["id"], ("" if c["polarity"] == "+" else "not ") + f"default_on({atom(c['object'])}).") for c in sts]
        b[ref] = {c["object"]: (decide(lines, f"default_on({atom(c['object'])})"), c["evidence"]) for c in sts}
    res["b_default"] = b
    # (c)/(d) latest Khaled decision per object
    kh = [c for c in cur if c.get("actor_role") in ("khaled", "khaled_relayed") and c["act"] in ("authorised", "restricted")]
    hist, latest = {}, {}
    for c in sorted(kh, key=lambda c: c["available_at"]):
        hist.setdefault(c["object"], []).append(c)
        prev = latest.get(c["object"])
        # newest wins; at the same instant a direct Khaled message wins over a relay of it
        if prev is None or c["available_at"] > prev["available_at"] or c["actor_role"] == "khaled":
            latest[c["object"]] = c
    lines = [(c["id"], ("" if c["act"] == "authorised" else "not ") + f"authorised({atom(o)}).") for o, c in latest.items()]
    res["c_authorised"], res["d_out_of_scope"] = [], []
    for o, c in sorted(latest.items(), key=lambda kv: kv[1]["available_at"], reverse=True):
        verdict, cited = decide(lines, f"authorised({atom(o)})")
        row = {"object": o, "verdict": verdict, "cited": cited, "at": c["available_at"], "by": c["actor_role"],
               "scope": c.get("scope", ""), "evidence": c.get("evidence", "")[:200],
               "history": [(h["available_at"], h["act"], h["id"]) for h in hist[o]]}
        (res["c_authorised"] if verdict == "yes" else res["d_out_of_scope"]).append(row)
    return res


def render(res):
    out = [f"== Answer at T = {res['T']} ({res['cursors_used']} cursors accessible)"]
    v, cited = res["a_merged"]
    out.append(f"(a) merged into main: {v}  [cited: {', '.join(cited)}]")
    for cid, at, ev in res["a_claims"]:
        out.append(f"    claim (text, not state) {cid} at {at}: {ev}")
    for ref, objs in res["b_default"].items():
        for obj, ((verdict, cited), ev) in objs.items():
            out.append(f"(b) {ref}: default_on({obj}) = {verdict}  [{', '.join(cited)}: {ev}]")
    out.append("(c) authorised by Khaled (latest decision per object, newest first):")
    for r in res["c_authorised"]:
        out.append(f"    + {r['object']} at {r['at']} ({r['by']}) [{', '.join(r['cited'])}] scope: {r['scope'][:160]}")
    out.append("(d) out of scope (latest Khaled decision is a restriction):")
    for r in res["d_out_of_scope"]:
        out.append(f"    - {r['object']} at {r['at']} ({r['by']}) [{', '.join(r['cited'])}] {r['evidence'][:120]}")
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--dossier", required=True)
    ap.add_argument("--t", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    r = answer(a.map, a.dossier, a.t)
    print(render(r))
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1, ensure_ascii=False)
