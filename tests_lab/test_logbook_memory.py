"""Offline checks U1-U5 of logbook 296 (persistent memory of the LOGBOOK), 0 API call.

Dev slice n°284-295 annotated by Claude (docs/logbook_memory/cursors_dev_284_295.json): SEEN and circular, plumbing
only. Run: python -W ignore tests_lab/test_logbook_memory.py   (last line ALL OK, or FAIL ...)
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import logbook_memory as lm  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LOGBOOK = os.path.join(ROOT, "LOGBOOK.md")
CURSORS = os.path.join(ROOT, "docs", "logbook_memory", "cursors_dev_284_295.json")
fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp()
try:
    # U1 progressive ingest == one-shot ingest; U2 a resume interprets only new entries
    a = lm.Store(os.path.join(tmp, "a"))
    r1 = lm.ingest(a, LOGBOOK, upto=287, cursors_path=CURSORS)
    r2 = lm.ingest(a, LOGBOOK, upto=295, cursors_path=CURSORS)
    r3 = lm.ingest(a, LOGBOOK, upto=295, cursors_path=CURSORS)
    b = lm.Store(os.path.join(tmp, "b"))
    lm.ingest(b, LOGBOOK, upto=295, cursors_path=CURSORS)
    a2 = lm.Store(os.path.join(tmp, "a"))                      # reload from disk
    check("U1 progressive (..287, ..295) == one-shot (..295), after reload", a2.content_sha() == b.content_sha(),
          f"{a2.content_sha()} vs {b.content_sha()}")
    check("U2 resume interprets only new entries (4 then 8 then 0)",
          (r1["interpreted"], r2["interpreted"], r3["interpreted"]) == (4, 8, 0),
          str((r1["interpreted"], r2["interpreted"], r3["interpreted"])))
    check("U2 no cursor of the dev slice rejected", not a2.rejected, json.dumps(a2.rejected)[:300])

    # U3 forged evidence / later reference / unknown target rejected
    def forged(n, text):
        return [{"id": "f1", "entry": n, "op": "ASSERT", "kind": "result", "object": "x", "value": "y",
                 "evidence": "this sentence is not in the entry"},
                {"id": "f2", "entry": n, "op": "ASSERT", "kind": "result", "object": "x", "value": "see n°999",
                 "evidence": text[10:60]},
                {"id": "f3", "entry": n, "op": "CHANGE", "kind": "result", "object": "x", "value": "z",
                 "target": "nope", "evidence": text[10:60]}]
    c = lm.Store(os.path.join(tmp, "c"))
    lm.ingest(c, LOGBOOK, upto=284, interpreter=lambda n, t: forged(n, t) if n == 284 else [])
    probs = {r["cursor"]: " ".join(r["problems"]) for r in c.rejected}
    check("U3 forged evidence rejected", "verbatim" in probs.get("f1", ""))
    check("U3 later entry named by the interpreter rejected", "hindsight" in probs.get("f2", ""))
    check("U3 unknown target rejected", "target" in probs.get("f3", ""))
    check("U3 nothing forged kept", not c.journal)

    # U4 an edited older entry is flagged (copy of the LOGBOOK, entry 100 changed)
    lb2 = os.path.join(tmp, "LOGBOOK_edited.md")
    with open(LOGBOOK, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    lines = [l + " EDITED" if l.startswith("| 100 |") else l for l in lines]
    with open(lb2, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    shutil.copytree(os.path.join(tmp, "b"), os.path.join(tmp, "d"))
    d = lm.Store(os.path.join(tmp, "d"))
    rd = lm.ingest(d, lb2, upto=296)
    check("U4 edited entry n°100 flagged, nothing else", [f["n"] for f in rd["flags"]] == [100], str(rd["flags"]))

    # U5 hindsight: every answer at known_at cites only entries <= known_at
    objs = sorted({x["object"] for x in b.journal})
    bad = []
    for k in range(284, 296):
        for o in objs:
            s = lm.state(b, o, k)
            if any(e > k for e in s["entries"]):
                bad.append((o, k))
            if all(x["entry"] > k for x in b.journal if x["object"] == o) and s["value"] != lm.UNKNOWN:
                bad.append((o, k, "answered before its first cursor"))
    check("U5 no answer uses a later cursor", not bad, str(bad[:5]))

    # dev answers on the target example (seen, circular: plumbing, not a measure)
    check("dev witness as known at 292 = W", lm.state(b, "chain/witness", 292)["value"].startswith("W:"))
    check("dev witness as known at 295 = W' (CORRECT n°293)", lm.state(b, "chain/witness", 295)["entries"] == [293])
    check("dev set-sha entry planned 290 at 289, changed to 291 at 290",
          (lm.state(b, "chain/set_sha_entry", 289)["value"], lm.state(b, "chain/set_sha_entry", 295)["value"]) ==
          ("290", "291"))
    m = lm.missing(b, "chain_advantage", 295)
    check("dev missing at 295 = citation criterion + cost measurement",
          sorted(x["need"] for x in m["open"]) == ["citation_criterion", "cost_measurement"])
    m2 = lm.missing(b, "chain_advantage", 292)
    check("dev missing at 292 = witness conventions + reply classes",
          sorted(x["need"] for x in m2["open"]) == ["witness_reply_classes", "witness_with_conventions"])
    lc = lm.lifecycle(b, "chain", 295)
    check("dev lifecycle keeps stages apart (merged 'no', activated unknown)",
          lc["merged"][0].startswith("no") and lc["activated"][0] == lm.UNKNOWN and lc["tested"][0] == "yes")
    check("dev banned compare vs W at 295, unknown at 293",
          (lm.banned(b, "chain/track", "compare_future_chain_vs_W", 295)["banned"],
           lm.banned(b, "chain/track", "compare_future_chain_vs_W", 293)["banned"]) == ("yes", lm.UNKNOWN))
    wi = lm.state(b, "chain/advantage_over_direct_llm", 295, without=(293, 294))
    check("dev what-if without n°293-294 -> the n°292 reading", wi["entries"] == [292])
    dz = lm.dossier(b, "chain", 295)
    check("dev dossier: status closed, 2 live norms, 2 open needs",
          dz["states"]["chain/track/status"][0].startswith("closed") and
          sum(n["banned"] == "yes" for n in dz["norms"]) == 2 and len(dz["needs"]["chain_advantage"]["open"]) == 2)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL OK" if not fails else f"FAIL {len(fails)}: {', '.join(fails)}")
sys.exit(1 if fails else 0)
