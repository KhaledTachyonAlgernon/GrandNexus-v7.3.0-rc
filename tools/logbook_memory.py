"""Persistent memory of the LOGBOOK (logbook 296): progressive ingestion, typed cursors, folds at known_at, 0 API call.

Two layers, one append-only store:
  entries   mechanical, every entry: number, kind, dates, entry references, hex ids, content sha (no interpretation)
  journal   interpreted cursors (the interpreter is an LLM or an annotator; here a cursors file): op, object, value,
            target, scope, kind, links, actor, verbatim evidence. Checked at ingestion (verbatim evidence, own entry,
            known target / links, no later entry cited); rejected cursors are logged in the store, never kept.
Queries fold the journal at known_at (an entry number) with T1 of tools/change_memory_bench.py, unchanged:
  state OBJ        value + cited cursors -> entries          banned OBJ ITEM   norm fold (FORBID / ALLOW / REVOKE)
  why OBJ          history + targeted / linked cursors       missing CLAIM     its 'need/CLAIM/...' objects still open
  lifecycle P      P/proposed, tested, authorised, merged, activated, each folded on its own (never inferred)
  --without N      what-if: the same fold without entry N's cursors

  python -W ignore tools/logbook_memory.py --store DIR ingest --logbook LOGBOOK.md [--upto N] [--cursors FILE]
  python -W ignore tools/logbook_memory.py --store DIR state chain/track/status --known-at 295
"""
import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from change_memory_bench import UNKNOWN, t1_norm, t1_value  # noqa: E402  (the fold of n°286, unchanged)

OPS = {"ASSERT", "CONFIRM", "CHANGE", "CORRECT", "RETRACT", "PROPOSE", "FORBID", "ALLOW", "REVOKE"}
KINDS = {"hypothesis", "protocol", "result", "decision", "need", "lesson", "lifecycle", "norm", "info"}
STAGES = ("proposed", "tested", "authorised", "merged", "activated")
ROW = re.compile(r"^\| (\d+) \| ")


# ---------------------------------------------------------------- mechanical layer
def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def parse_logbook(path: str) -> list:
    """[(n, row text)] in file order; only table rows '| n | ...'."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = ROW.match(line)
            if m:
                out.append((int(m.group(1)), line.rstrip("\n")))
    return out


def mechanical(n: int, text: str) -> dict:
    body = text.split(" | ", 1)[1] if " | " in text else text
    km = re.match(r"\(([A-Z][A-Z \-'/]+?)[,;)]", body)
    refs = sorted({int(x) for x in re.findall(r"n°(\d+)", body)})
    return {
        "n": n, "sha": sha(text), "bytes": len(text.encode("utf-8")),
        "kind": km.group(1) if km else None,
        "dates": sorted(set(re.findall(r"20\d\d-\d\d-\d\d(?:[ T]\d\d:\d\d(?::\d\d)?(?: ?UTC|Z)?)?", body)))[:12],
        "refs_back": [r for r in refs if r < n], "refs_forward": [r for r in refs if r > n],
        "hex_ids": sorted(set(h for h in re.findall(r"\b[0-9a-f]{7,40}\b", body)
                              if re.search(r"[a-f]", h) and re.search(r"\d", h)))[:20],
    }


# ---------------------------------------------------------------- store
class Store:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(path, exist_ok=True)
        self.entries = self._load("entries.json", [])
        self.journal = self._load("journal.json", [])
        self.rejected = self._load("rejected.json", [])
        self.state = self._load("state.json", {"last_n": 0, "interpreted": 0, "flags": []})

    def _load(self, name, default):
        p = os.path.join(self.path, name)
        if not os.path.exists(p):
            return default
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)

    def save(self):
        for name, obj in (("entries.json", self.entries), ("journal.json", self.journal),
                          ("rejected.json", self.rejected), ("state.json", self.state)):
            with open(os.path.join(self.path, name), "w", encoding="utf-8") as fh:
                json.dump(obj, fh, indent=1, ensure_ascii=False)

    def content_sha(self) -> str:
        """Order-sensitive sha of what the memory holds (entries + journal); counters excluded (U1)."""
        raw = json.dumps([self.entries, self.journal], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return sha(raw)


def check_cursor(c: dict, n: int, text: str, known_ids: set) -> list:
    p = []
    if c.get("entry") != n:
        p.append("recorded at another entry")
    if c.get("op") not in OPS:
        p.append("unknown op")
    if c.get("kind") not in KINDS:
        p.append("unknown kind")
    if not c.get("id") or c["id"] in known_ids:
        p.append("id missing or duplicated")
    if not c.get("object"):
        p.append("object missing")
    ev = c.get("evidence") or ""
    if not ev or norm_ws(ev) not in norm_ws(text):
        p.append("evidence is not a verbatim span of its entry")
    if c.get("target") and c["target"] not in known_ids:
        p.append("target not in the journal")
    for lk in c.get("links", []):
        if lk.get("to") not in known_ids:
            p.append(f"link to unknown cursor {lk.get('to')}")
    own = set(re.findall(r"n°(\d+)", text))          # a plan written in the entry itself may name a later number
    for r in re.findall(r"n°(\d+)", json.dumps(c, ensure_ascii=False)):
        if int(r) > n and r not in own:
            p.append(f"cites a later entry n°{r} that its own entry does not name (hindsight)")
    if c.get("op") in ("FORBID", "ALLOW", "REVOKE") and not c.get("scope"):
        p.append("norm without scope")
    return p


def ingest(store: Store, logbook: str, upto=None, cursors_path=None, interpreter=None) -> dict:
    """Ingest entries after store.state['last_n'] (and <= upto). `interpreter(n, text) -> [cursor]` or a cursors
    file (list of cursors, grouped by entry). Older entries are only hashed, to flag edits (U4)."""
    rows = parse_logbook(logbook)
    by_n = {n: t for n, t in rows}
    canned = {}
    if cursors_path:
        with open(cursors_path, encoding="utf-8") as fh:
            for c in json.load(fh):
                canned.setdefault(c["entry"], []).append(c)
    flags = []
    for e in store.entries:                                   # U4: an older entry edited since its ingestion
        cur = by_n.get(e["n"])
        if cur is None or sha(cur) != e["sha"]:
            flags.append({"n": e["n"], "flag": "source changed" if cur else "source removed"})
    seen_flags = {(f["n"], f["flag"]) for f in store.state["flags"]}
    store.state["flags"] += [f for f in flags if (f["n"], f["flag"]) not in seen_flags]
    known = {c["id"] for c in store.journal}
    done = {"entries": 0, "interpreted": 0, "kept": 0, "rejected": 0, "flags": flags}
    for n, text in rows:
        if n <= store.state["last_n"] or (upto is not None and n > upto):
            continue
        store.entries.append(mechanical(n, text))
        cands = interpreter(n, text) if interpreter else canned.get(n, [])
        if interpreter or n in canned:
            store.state["interpreted"] += 1
            done["interpreted"] += 1
        for c in cands:
            probs = check_cursor(c, n, text, known)
            if probs:
                store.rejected.append({"cursor": c.get("id"), "entry": n, "problems": probs})
                done["rejected"] += 1
                continue
            store.journal.append(c)
            known.add(c["id"])
            done["kept"] += 1
        store.state["last_n"] = n
        done["entries"] += 1
    store.save()
    return done


# ---------------------------------------------------------------- folds (T1 of n°286)
def _events(store: Store, known_at: int, without=()):
    """Journal as T1 events: recorded_at = entry number (the LOGBOOK's own order), hindsight cut at known_at (U5)."""
    out = []
    for c in store.journal:
        if c["entry"] > known_at or c["entry"] in without:
            continue
        e = {"id": c["id"], "op": c["op"], "object": c["object"], "recorded_at": c["entry"],
             "valid_from": c.get("valid_from"), "source": f"n°{c['entry']}"}
        for k in ("value", "target", "scope"):
            if c.get(k) is not None:
                e[k] = c[k]
        out.append(e)
    return out


def entries_of(store: Store, ids) -> list:
    m = {c["id"]: c["entry"] for c in store.journal}
    return sorted({m[i] for i in ids if i in m})


def state(store: Store, obj: str, known_at: int, at=None, without=()) -> dict:
    ev = _events(store, known_at, without)
    q = {"object": obj, "at": known_at if at is None else at, "known_at": known_at}
    val, cited = t1_value(ev, q, frozenset())
    return {"object": obj, "known_at": known_at, "value": val, "cited": cited, "entries": entries_of(store, cited)}


def banned(store: Store, obj: str, item: str, known_at: int, without=()) -> dict:
    ev = _events(store, known_at, without)
    q = {"object": obj, "item": item, "at": known_at, "known_at": known_at, "ask": "banned"}
    val, cited = t1_norm(ev, q, frozenset())
    conds = [c.get("condition") for c in store.journal if c["id"] in cited and c.get("condition")]
    return {"object": obj, "item": item, "banned": val, "cited": cited, "entries": entries_of(store, cited),
            "conditions": conds}


def missing(store: Store, claim: str, known_at: int, without=()) -> dict:
    prefix = f"need/{claim}/"
    objs = sorted({c["object"] for c in store.journal if c["object"].startswith(prefix) and c["entry"] <= known_at
                   and c["entry"] not in without})
    open_, met = [], []
    for o in objs:
        s = state(store, o, known_at, without=without)
        (open_ if s["value"] == "open" else met).append({"need": o[len(prefix):], "value": s["value"],
                                                          "entries": s["entries"]})
    return {"claim": claim, "known_at": known_at, "open": open_, "closed": met}


def lifecycle(store: Store, proposal: str, known_at: int) -> dict:
    """Each stage folded on its own object; a missing stage is 'unknown', never inferred from another stage."""
    return {st: (lambda s: (s["value"], s["entries"]))(state(store, f"{proposal}/{st}", known_at)) for st in STAGES}


def why(store: Store, obj: str, known_at: int) -> list:
    """The object's own cursors plus, transitively, the cursors they target or link to (<= known_at), entry order."""
    by_id = {c["id"]: c for c in store.journal if c["entry"] <= known_at}
    todo = [c["id"] for c in by_id.values() if c["object"] == obj]
    seen = set()
    while todo:
        i = todo.pop()
        if i in seen or i not in by_id:
            continue
        seen.add(i)
        c = by_id[i]
        todo += ([c["target"]] if c.get("target") else []) + [lk["to"] for lk in c.get("links", [])]
    rows = sorted((by_id[i] for i in seen), key=lambda c: (c["entry"], c["id"]))
    return [{"entry": c["entry"], "id": c["id"], "op": c["op"], "object": c["object"], "kind": c["kind"],
             "value": c.get("value"), "scope": c.get("scope"), "actor": c.get("actor"),
             "links": [f"{lk['rel']}->{lk['to']}" for lk in c.get("links", [])] +
                      ([f"target->{c['target']}"] if c.get("target") else []),
             "evidence": c["evidence"]} for c in rows]


def dossier(store: Store, prefix: str, known_at: int) -> dict:
    """One track at known_at: status objects, their why-chain, live norms, open needs (Dot's target example)."""
    objs = sorted({c["object"] for c in store.journal if c["entry"] <= known_at and c["object"].startswith(prefix)
                   and c["op"] not in ("FORBID", "ALLOW", "REVOKE")})
    states = {o: state(store, o, known_at) for o in objs}
    norms = []
    for c in store.journal:
        if c["entry"] <= known_at and c["object"].startswith(prefix) and c["op"] == "FORBID":
            for it in c["scope"]:
                b = banned(store, c["object"], it, known_at)
                norms.append({"object": c["object"], "item": it, "banned": b["banned"], "entries": b["entries"],
                              "conditions": b["conditions"]})
    needs = {}
    for c in store.journal:
        if c["entry"] <= known_at and c["object"].startswith("need/" + prefix):
            claim = c["object"].split("/")[1]
            needs.setdefault(claim, missing(store, claim, known_at))
    status_obj = next((o for o in objs if o.endswith("/status")), None)
    return {"prefix": prefix, "known_at": known_at,
            "states": {o: (s["value"], s["entries"]) for o, s in states.items()},
            "why_status": why(store, status_obj, known_at) if status_obj else [],
            "norms": norms, "needs": needs}


# ---------------------------------------------------------------- dumb control D (n°296)
def dumb(logbook: str, keywords: list, known_at: int) -> dict:
    """The newest entry <= known_at whose text holds every keyword (case-insensitive) is the answer's source."""
    best = None
    for n, t in parse_logbook(logbook):
        if n <= known_at and all(k.lower() in t.lower() for k in keywords):
            best = n
    return {"keywords": keywords, "entry": best}


def render_dossier(d: dict) -> str:
    out = [f"== {d['prefix']} as known at n°{d['known_at']}"]
    for o, (v, e) in d["states"].items():
        out.append(f"  {o} = {v}  [n°{', n°'.join(map(str, e)) or '-'}]")
    out.append("-- why the status (cursors it targets or links to, in entry order)")
    for r in d["why_status"]:
        out.append(f"  n°{r['entry']} {r['op']:<7} {r['object']} = {r['value'] or r['scope']}  \"{r['evidence']}\"")
    out.append("-- live norms (do not ... unless)")
    for nm in d["norms"]:
        out.append(f"  {nm['object']} / {nm['item']}: banned {nm['banned']} [n°{', n°'.join(map(str, nm['entries']))}]"
                   f" unless: {'; '.join(nm['conditions']) or '-'}")
    out.append("-- what is missing to conclude (needs still open; closed ones listed after)")
    for claim, m in d["needs"].items():
        for x in m["open"]:
            out.append(f"  OPEN   {claim}/{x['need']}  [n°{', n°'.join(map(str, x['entries']))}]")
        for x in m["closed"]:
            out.append(f"  closed {claim}/{x['need']} = {x['value']}  [n°{', n°'.join(map(str, x['entries']))}]")
    return "\n".join(out)


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("ingest")
    g.add_argument("--logbook", default="LOGBOOK.md")
    g.add_argument("--upto", type=int)
    g.add_argument("--cursors")
    for name in ("state", "why", "missing", "lifecycle", "dossier"):
        s = sub.add_parser(name)
        s.add_argument("key")
        s.add_argument("--known-at", type=int, required=True)
        s.add_argument("--without", type=int, nargs="*", default=[])
    b = sub.add_parser("banned")
    b.add_argument("key")
    b.add_argument("item")
    b.add_argument("--known-at", type=int, required=True)
    b.add_argument("--without", type=int, nargs="*", default=[])
    sub.add_parser("info")
    ob = sub.add_parser("objects")
    ob.add_argument("--known-at", type=int, required=True)
    ob.add_argument("--grep", default="")
    cu = sub.add_parser("cut")
    cu.add_argument("--logbook", required=True)
    cu.add_argument("--upto", type=int, required=True)
    cu.add_argument("--out", required=True)
    ap.add_argument("--log", help="append one line per query (command, output bytes, seconds) to this file")
    a = ap.parse_args(argv)
    if a.cmd == "cut":
        rows = [t for n, t in parse_logbook(a.logbook) if n <= a.upto]
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(rows) + "\n")
        print(f"{len(rows)} entries <= n°{a.upto} written to {a.out}")
        return 0
    import io
    import time
    from contextlib import redirect_stdout
    t0, buf = time.time(), io.StringIO()
    with redirect_stdout(buf):
        rc = _query(a)
    out = buf.getvalue()
    sys.stdout.write(out)
    if a.log:
        with open(a.log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"argv": sys.argv[1:] if argv is None else argv, "bytes": len(out.encode("utf-8")),
                                 "seconds": round(time.time() - t0, 3)}, ensure_ascii=False) + "\n")
    return rc


def _query(a) -> int:
    st = Store(a.store)
    if a.cmd == "ingest":
        r = ingest(st, a.logbook, a.upto, a.cursors)
        print(json.dumps({**r, "last_n": st.state["last_n"], "journal": len(st.journal),
                          "content_sha": st.content_sha()}, ensure_ascii=False))
        for f in r["flags"]:
            print("WARNING", f"n°{f['n']}: {f['flag']}")
        return 0
    if a.cmd == "objects":
        seen = {}
        for c in st.journal:
            if c["entry"] <= a.known_at and a.grep.lower() in c["object"].lower():
                f, l, k = seen.get(c["object"], (c["entry"], c["entry"], 0))
                seen[c["object"]] = (f, c["entry"], k + 1)
        for o, (f, l, k) in sorted(seen.items()):
            print(f"{o}  (cursors {k}, n°{f}-n°{l})")
        return 0
    if a.cmd == "info":
        print(json.dumps({"last_n": st.state["last_n"], "entries": len(st.entries), "journal": len(st.journal),
                          "rejected": len(st.rejected), "interpreted": st.state["interpreted"],
                          "flags": st.state["flags"], "content_sha": st.content_sha()}, ensure_ascii=False))
        return 0
    wo = tuple(a.without)
    if a.cmd == "state":
        r = state(st, a.key, a.known_at, without=wo)
    elif a.cmd == "missing":
        r = missing(st, a.key, a.known_at, without=wo)
    elif a.cmd == "lifecycle":
        r = lifecycle(st, a.key, a.known_at)
    elif a.cmd == "dossier":
        r = dossier(st, a.key, a.known_at)
        print(render_dossier(r))
        return 0
    elif a.cmd == "banned":
        r = banned(st, a.key, a.item, a.known_at, without=wo)
    else:
        for row in why(st, a.key, a.known_at):
            print(f"n°{row['entry']:<4} {row['id']:<8} {row['op']:<8} {row['object']} = {row['value'] or row['scope']}"
                  f"  [{', '.join(row['links'])}]\n        \"{row['evidence']}\"")
        return 0
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
