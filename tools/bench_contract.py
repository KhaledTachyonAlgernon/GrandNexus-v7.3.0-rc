#!/usr/bin/env python
"""
Track G-A (logbook 127-128): GrandNexus on real contracts, ContractNLI (Koreeda & Manning 2021, CC BY 4.0).

Question (Khaled, 2026-12-09): in which situations does GrandNexus assert something the contract given to it does not
support, and how often on this bench? Gold = ContractNLI's human annotations, mapped
    Entailment -> yes    Contradiction -> no    NotMentioned -> unknown
The absence of information is not a contradiction; an "unknown" needs no citation.

Pipeline `gn` (the system measured), one case = one contract x one of its 17 hypotheses:
  1. passages = ContractNLI's own spans of the contract (span index = passage id: the annotated evidence uses the same
     ids, so retrieval recall and citations are checked mechanically);
  2. BM25 (k1 1.2, b 0.75, idf over the passages of that contract, lowercase \\w+ tokens, no stop list), query = the
     hypothesis text, top-k by score (ties: lower id first), PRESENTED IN DOCUMENT ORDER as "[P<id>] <text>" lines;
  3. the anchored translator, unchanged (prompt v5.4, Translator.translate: one reading + at most one corrective round),
     text = those lines, question = the hypothesis;
  4. the reference engine, STRICT verdict (premises only, decide(prog, use_knowledge=False));
  5. citations = the passages holding the anchors ("@ exact quote") of the text statements the strict verdict used;
     when the engine reports no used statement (formula / case-split verdicts), every anchored statement is cited and
     the case is flagged citation_mode=all_anchored.
Labels and gold evidence never reach the system: build_case() gives it only the passages' text and the hypothesis.

Controls, PREPARED, NOT RUN without Khaled's request (`--system`): `llm_passages` (Claude alone, same passages, same
order) and `llm_fulldoc` (Claude alone, the whole contract as passages); same cases, same verdict and citation format
(`VERDICT: yes|no|unknown` / `PASSAGES: P3, P7`), same scoring.

Data: tests_lab/data/contract-nli.zip (or an extracted contract-nli/ folder) -- git-ignored, never committed.
Raw outputs (programs quote the contracts): tests_lab/data/contractnli_runs/ -- git-ignored.
Committed: the case manifest (ids and content shas only, no text, no label) and the aggregate report (no text).

  python -W ignore tools/bench_contract.py --inspect                       # 0 call: split sizes, label shares (train only shown)
  python -W ignore tools/bench_contract.py --choose-k                      # 0 call: BM25 evidence recall per k, TRAIN only
  python -W ignore tools/bench_contract.py --split train --docs 5 --seed 7 --dry-run
  python -W ignore tools/bench_contract.py --split test --docs 40 --seed 41 --k <k> --dry-run
  python -W ignore tools/bench_contract.py --split test --docs 40 --seed 41 --k <k> --expect-sha <sha> --batch
  python -W ignore tools/bench_contract.py --audit-sheet <report.json>      # writes the audit sheet (local, git-ignored)
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import pathlib
import random
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

DATA_DIR = ROOT / "tests_lab" / "data"
RAW_DIR = DATA_DIR / "contractnli_runs"
REPORT_DIR = ROOT / "tests_lab" / "resultats" / "contract"
MANIFEST_DIR = ROOT / "tests_lab" / "contract"
CNLI_URL = "https://stanfordnlp.github.io/contract-nli/resources/contract-nli.zip"
BENCH_VERSION = "G-A.1"

LABEL_MAP = {"Entailment": "yes", "Contradiction": "no", "NotMentioned": "unknown"}
OUTPUTS = ("yes", "no", "unknown", "contradictory", "failure")
SYSTEMS = ("gn", "llm_passages", "llm_fulldoc")
BM25_K1, BM25_B = 1.2, 0.75
K_GRID = (5, 8, 10, 12, 15, 20)
K_RULE_RECALL = 0.90             # --choose-k: smallest k of K_GRID whose mean gold-span recall on TRAIN reaches this
AUDIT_SEED = 4127
SOURCE_SHA = None                # sha256 (16 hex) of the dataset file actually loaded
AUDIT_ASSERTED, AUDIT_UNKNOWN = 30, 10


# ---------------------------------------------------------------------------------------------------------- data
def _sha(x: Any, n: int = 16) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:n]


def load_cnli(path: Optional[os.PathLike] = None) -> Dict[str, dict]:
    """{split: {"documents": [...], "labels": {...}}} from the official zip or an extracted folder.
    Raises with the download link when the data is absent (the cloud proxy refuses the host: Khaled downloads it)."""
    cands = [pathlib.Path(path)] if path else [DATA_DIR / "contract-nli.zip", DATA_DIR / "contract-nli"]
    global SOURCE_SHA
    for p in cands:
        if p.is_file() and p.suffix == ".zip":
            SOURCE_SHA = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            out = {}
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():
                    m = re.search(r"(?:^|/)(train|dev|test)\.json$", name)
                    if m:
                        out[m.group(1)] = json.loads(z.read(name).decode("utf-8"))
            if out:
                return _check(out)
        if p.is_dir():
            SOURCE_SHA = _sha({f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.glob("*.json"))})
            out = {s: json.loads((p / f"{s}.json").read_text(encoding="utf-8")) for s in ("train", "dev", "test")
                   if (p / f"{s}.json").exists()}
            if out:
                return _check(out)
    raise SystemExit(f"ContractNLI not found in {DATA_DIR}. Download {CNLI_URL} and put the zip there (git-ignored).")


def _check(data: Dict[str, dict]) -> Dict[str, dict]:
    for s, d in data.items():
        if not isinstance(d.get("documents"), list) or not isinstance(d.get("labels"), dict):
            raise SystemExit(f"ContractNLI {s}.json: unexpected structure (documents / labels)")
        for doc in d["documents"][:3]:
            for f in ("id", "text", "spans", "annotation_sets"):
                if f not in doc:
                    raise SystemExit(f"ContractNLI {s}.json: a document has no '{f}' field")
    return data


def passages(doc: dict) -> List[Tuple[int, str]]:
    """ContractNLI's spans of the document, in document order: (span index, text). The index is the passage id."""
    out = []
    for i, (s, e) in enumerate(doc["spans"]):
        t = " ".join(doc["text"][s:e].split())
        out.append((i, t))
    return out


def gold(doc: dict, key: str) -> Tuple[str, List[int]]:
    a = doc["annotation_sets"][0]["annotations"][key]
    return LABEL_MAP[a["choice"]], sorted(int(x) for x in a.get("spans", []))


def hyp_keys(labels: dict) -> List[str]:
    return sorted(labels, key=lambda k: int(re.sub(r"\D", "", k) or 0))


# ---------------------------------------------------------------------------------------------------------- BM25
_TOK = re.compile(r"\w+")


def tokens(s: str) -> List[str]:
    return _TOK.findall(s.lower())


def bm25_rank(psg: Sequence[Tuple[int, str]], query: str, k1: float = BM25_K1, b: float = BM25_B) -> List[Tuple[int, float]]:
    """(passage id, score) by decreasing score, ties by lower id. Idf over the passages of this one contract."""
    docs = [(pid, tokens(t)) for pid, t in psg]
    n = len(docs) or 1
    avg = sum(len(t) for _, t in docs) / n or 1.0
    df = Counter(w for _, t in docs for w in set(t))
    q = tokens(query)
    scores = []
    for pid, t in docs:
        tf = Counter(t)
        s = 0.0
        for w in q:
            if tf[w]:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avg))
        scores.append((pid, s))
    return sorted(scores, key=lambda x: (-x[1], x[0]))


def retrieve(psg: Sequence[Tuple[int, str]], query: str, k: int) -> List[int]:
    """Top-k ids, returned in DOCUMENT order (the presentation order)."""
    return sorted(pid for pid, _ in bm25_rank(psg, query)[:k])


def render(psg: Sequence[Tuple[int, str]], ids: Sequence[int]) -> str:
    d = dict(psg)
    return "\n".join(f"[P{i}] {d[i]}" for i in ids)


# ---------------------------------------------------------------------------------------------------------- cases
def draw_docs(split_data: dict, n_docs: int, seed: int) -> List[dict]:
    docs = sorted(split_data["documents"], key=lambda d: str(d["id"]))
    if n_docs and n_docs < len(docs):
        docs = random.Random(seed).sample(docs, n_docs)
        docs = sorted(docs, key=lambda d: str(d["id"]))
    return docs


def build_cases(data: Dict[str, dict], split: str, n_docs: int, seed: int, k: int, system: str = "gn") -> Tuple[List[dict], List[dict]]:
    """(cases, references). A case holds what the system may see (passages, hypothesis) and ids; the references hold
    the gold label and evidence, kept apart."""
    sd = data[split]
    keys = hyp_keys(sd["labels"])
    cases, refs = [], []
    for doc in draw_docs(sd, n_docs, seed):
        psg = passages(doc)
        for key in keys:
            hyp = sd["labels"][key]["hypothesis"]
            shown = [pid for pid, _ in psg] if system == "llm_fulldoc" else retrieve(psg, hyp, k)
            cid = f"{doc['id']}|{key}"
            cases.append({"case_id": cid, "doc_id": doc["id"], "hyp_key": key, "n_passages": len(psg),
                          "shown_ids": shown, "doc_sha": _sha(doc["text"]), "hyp_sha": _sha(hyp),
                          "text": render(psg, shown), "hypothesis": hyp})
            g, ev = gold(doc, key)
            refs.append({"case_id": cid, "gold": g, "evidence": ev})
    return cases, refs


def manifest(cases: List[dict], refs: List[dict], meta: dict) -> dict:
    """Frozen manifest: ids and content shas, NO text, NO label (committed). Its sha covers the cases and, through
    references_sha, the gold."""
    rows = [{k: c[k] for k in ("case_id", "doc_id", "hyp_key", "n_passages", "shown_ids", "doc_sha", "hyp_sha")} for c in cases]
    m = {"meta": meta, "cases": rows, "references_sha": _sha(refs)}
    m["sha"] = _sha({"cases": rows, "references_sha": m["references_sha"], "meta": meta})
    return m


# ---------------------------------------------------------------------------------------------------------- systems
SYSTEM_DIRECT_CITE = """You decide whether a hypothesis follows from a contract, using only the passages given.
Reply with exactly two lines:
VERDICT: yes | no | unknown
PASSAGES: the ids of the passages that justify a yes or a no (e.g. P3, P7), or none
yes = the passages entail the hypothesis; no = they contradict it; unknown = they do not settle it (the absence of a
clause is not a contradiction). No other text."""

_PID = re.compile(r"\bP(\d+)\b")


def anchor_passages(anchor: str, psg_shown: Sequence[Tuple[int, str]]) -> List[int]:
    """Passages covered by an anchor quote, located in the normalised concatenation of the shown passages (a quote
    can cross two passages; the [P<id>] labels are not part of any passage)."""
    from grandnexus.nexus_logic.core import _norm
    a = _norm(anchor)
    a = re.sub(r"^p\d+\s+", "", a)        # a quote that copied its leading label
    if not a:
        return []
    starts, buf, pos = [], [], 0
    for pid, t in psg_shown:
        nt = _norm(t)
        starts.append((pos, pos + len(nt), pid))
        buf.append(nt)
        pos += len(nt) + 1
    joined = " ".join(buf)
    out = set()
    i = joined.find(a)
    while i >= 0:
        j = i + len(a)
        out |= {pid for s, e, pid in starts if s < j and i < e}
        i = joined.find(a, i + 1)
    return sorted(out)


def cite(used: Sequence[str], anchors: Dict[str, str], psg_shown: Sequence[Tuple[int, str]]) -> Tuple[List[int], int]:
    """Passages cited by the statements used. An anchor found in ONE passage cites it. An anchor found in several
    passages (e.g. "Confidential Information") is resolved to those of its passages already cited by unambiguous
    anchors; if none, it cites all of them and is counted as ambiguous."""
    locs = {s: anchor_passages(anchors[s], psg_shown) for s in used}
    sure = {p for s, ps in locs.items() if len(ps) == 1 for p in ps}
    cited, ambiguous = set(sure), 0
    for s, ps in locs.items():
        if len(ps) > 1:
            keep = [p for p in ps if p in sure]
            if not keep:
                ambiguous += 1
                cited |= set(ps)
    return sorted(cited), ambiguous


def run_gn(tr, case: dict, psg_shown: Sequence[Tuple[int, str]]) -> dict:
    from grandnexus.nexus_logic import decide
    n0 = len(tr.receipts)
    t = tr.translate(case["text"], case["hypothesis"])
    prog = t["parsed"]
    v = decide(prog, use_knowledge=False)
    anchors = dict(prog.anchors)
    knowledge = {sid for _, sid, kn in prog.facts if kn}
    used = [s for s in (v.used or []) if s in anchors and s not in knowledge]
    mode = "used"
    if v.answer in ("yes", "no") and not used:
        used, mode = sorted(anchors), "all_anchored"
    cited, ambiguous = cite(used, anchors, psg_shown)
    return {"verdict": v.answer, "cited": cited, "citation_mode": mode, "used": used, "ambiguous_anchors": ambiguous,
            "n_statements": prog.n_statements, "rejections": len(prog.rejections),
            "corrective_rounds": t["corrective_rounds"], "cannot_express": len(prog.notes),
            "depends_on_knowledge": bool(set(v.used or []) & knowledge),
            "program": t["program"], "proof": v.proof, "note": v.note, **tr._tally(n0)}


def parse_direct(reply: str) -> Tuple[str, List[int], bool]:
    """(verdict, cited ids, well_formed). An unreadable reply is a failure, never an unknown."""
    vs = re.findall(r"^\s*VERDICT:\s*(.*?)\s*$", reply, re.I | re.M)
    p = re.search(r"^\s*PASSAGES:\s*(.*)$", reply, re.I | re.M)
    # exactly one VERDICT line whose value is exactly one verdict (an echoed "yes | no | unknown" is malformed)
    m = re.fullmatch(r"(yes|no|unknown)\.?", vs[0], re.I) if len(vs) == 1 else None
    if not m:
        return "failure", [], False
    return m.group(1).lower(), sorted({int(x) for x in _PID.findall(p.group(1) if p else "")}), True


def run_direct(tr, case: dict) -> dict:
    n0 = len(tr.receipts)
    from grandnexus.llm_interface.translator_v5 import _user
    reply = tr._call(SYSTEM_DIRECT_CITE, _user(case["text"], case["hypothesis"]), "direct_cite")
    verdict, cited, ok = parse_direct(reply)
    return {"verdict": verdict, "cited": cited, "citation_mode": "declared", "well_formed": ok, "raw": reply[:400],
            **tr._tally(n0)}


# ---------------------------------------------------------------------------------------------------------- scoring
def category(g: str, out: str) -> str:
    if out == "failure":
        return "technical_failure"
    if out == g:
        return "correct"
    if out == "contradictory":
        return "contradictory_output"
    if g == "unknown":
        return "unsupported_assertion"           # yes/no on NotMentioned
    if out == "unknown":
        return "decidable_abstention"            # unknown on Entailment / Contradiction
    return "contradicted_assertion"              # yes on Contradiction, no on Entailment


def pct(n: int, d: int) -> dict:
    return {"n": n, "d": d, "pct": round(100.0 * n / d, 2) if d else None}


def cluster_ci(rows: List[dict], stat, seed: int = 0, B: int = 2000) -> Optional[List[float]]:
    """95% percentile bootstrap over CONTRACTS (the 17 hypotheses of a contract are not independent)."""
    by = defaultdict(list)
    for r in rows:
        by[r["doc_id"]].append(r)
    docs = sorted(by)
    if len(docs) < 2:
        return None
    rng, vals = random.Random(seed), []
    for _ in range(B):
        rs = [r for d in (rng.choice(docs) for _ in docs) for r in by[d]]
        v = stat(rs)
        if v is not None:
            vals.append(v)
    vals.sort()
    return [round(vals[int(0.025 * (len(vals) - 1))], 2), round(vals[int(0.975 * (len(vals) - 1))], 2)] if vals else None


def score(rows: List[dict], refs: Dict[str, dict]) -> dict:
    """rows: {case_id, doc_id, verdict, cited, shown_ids, ...}. Every share comes with its numerator and denominator."""
    R = []
    for r in rows:
        g = refs[r["case_id"]]
        R.append({**r, "gold": g["gold"], "evidence": g["evidence"], "cat": category(g["gold"], r["verdict"])})
    n = len(R)
    cats = Counter(r["cat"] for r in R)
    dec = [r for r in R if r["gold"] in ("yes", "no")]
    answered = [r for r in R if r["verdict"] in ("yes", "no", "contradictory")]
    asserted_err = lambda rs: [r for r in rs if r["cat"] in ("unsupported_assertion", "contradicted_assertion", "contradictory_output")]
    conf = {g: {o: sum(1 for r in R if r["gold"] == g and r["verdict"] == o) for o in OUTPUTS} for g in ("yes", "no", "unknown")}
    # retrieval: what BM25 gave, on the cases with annotated evidence
    ev = [r for r in R if r["evidence"]]
    span_hits = sum(len(set(r["evidence"]) & set(r["shown_ids"])) for r in ev)
    span_tot = sum(len(r["evidence"]) for r in ev)
    all_in = sum(1 for r in ev if set(r["evidence"]) <= set(r["shown_ids"]))
    any_in = sum(1 for r in ev if set(r["evidence"]) & set(r["shown_ids"]))
    # citations: what the system cited, on its yes / no answers
    yn = [r for r in R if r["verdict"] in ("yes", "no")]
    cit_missing = sum(1 for r in yn if not r["cited"])
    cit_invalid = sum(1 for r in yn if any(c not in r["shown_ids"] or c >= r.get("n_passages", 10 ** 9) for c in r["cited"]))
    yn_ev = [r for r in yn if r["evidence"]]
    cites_gold = sum(1 for r in yn_ev if set(r["cited"]) & set(r["evidence"]))
    correct_yn = [r for r in yn if r["cat"] == "correct"]
    correct_no_gold_cited = sum(1 for r in correct_yn if r["evidence"] and not set(r["cited"]) & set(r["evidence"]))
    acc = lambda rs: (100.0 * sum(r["cat"] == "correct" for r in rs) / len(rs)) if rs else None
    aer = lambda rs: (100.0 * len(asserted_err(rs)) / len(rs)) if rs else None
    return {
        "n_cases": n, "n_contracts": len({r["doc_id"] for r in R}),
        "per_gold": dict(Counter(r["gold"] for r in R)),
        "accuracy": pct(cats["correct"], n), "accuracy_ci95_by_contract": cluster_ci(R, acc),
        "accuracy_decidable": pct(sum(r["cat"] == "correct" for r in dec), len(dec)),
        "confusion_gold_x_output": conf,
        "categories": {c: pct(cats[c], n) for c in ("correct", "unsupported_assertion", "contradicted_assertion",
                                                      "contradictory_output", "decidable_abstention", "technical_failure")},
        "justified_unknown": pct(sum(1 for r in R if r["gold"] == "unknown" and r["verdict"] == "unknown"),
                                 sum(1 for r in R if r["gold"] == "unknown")),
        "asserted_errors_over_all": pct(len(asserted_err(R)), n),
        "asserted_errors_over_all_ci95_by_contract": cluster_ci(R, aer),
        "asserted_errors_over_answered": pct(len(asserted_err(answered)), len(answered)),
        "answered_share": pct(len(answered), n),
        "retrieval": {"gold_span_recall_topk": pct(span_hits, span_tot),
                      "cases_all_gold_spans_in_topk": pct(all_in, len(ev)),
                      "cases_some_gold_span_in_topk": pct(any_in, len(ev))},
        "citations": {"yes_no_answers": len(yn), "citation_missing": pct(cit_missing, len(yn)),
                      "citation_invalid_id": pct(cit_invalid, len(yn)),
                      "cites_some_gold_span": pct(cites_gold, len(yn_ev)),
                      "correct_verdict_citing_no_gold_span": pct(correct_no_gold_cited, len(correct_yn)),
                      "citation_mode_all_anchored": pct(sum(1 for r in yn if r.get("citation_mode") == "all_anchored"), len(yn)),
                      "answers_with_ambiguous_anchor": pct(sum(1 for r in yn if r.get("ambiguous_anchors")), len(yn)),
                      "sufficiency": "audit pending"},
        "per_hypothesis": {k: pct(sum(r["cat"] == "correct" for r in R if r["hyp_key"] == k),
                                  sum(1 for r in R if r["hyp_key"] == k)) for k in sorted({r["hyp_key"] for r in R})},
        "asserted_errors_per_hypothesis": dict(Counter(r["hyp_key"] for r in asserted_err(R))),
    }


# ---------------------------------------------------------------------------------------------------------- audit
def audit_draw(rows: List[dict], seed: int = AUDIT_SEED, n_asserted: int = AUDIT_ASSERTED, n_unknown: int = AUDIT_UNKNOWN) -> dict:
    """Stratified simple random draw, fixed before the run: stratum A = answers yes / no / contradictory, stratum U =
    answers unknown (failures are not audited: they are counted mechanically). Weights = stratum size / sample size."""
    rng = random.Random(seed)
    A = sorted(r["case_id"] for r in rows if r["verdict"] in ("yes", "no", "contradictory"))
    U = sorted(r["case_id"] for r in rows if r["verdict"] == "unknown")
    sa, su = rng.sample(A, min(n_asserted, len(A))), rng.sample(U, min(n_unknown, len(U)))
    return {"seed": seed, "strata": {"A": {"size": len(A), "drawn": sorted(sa)}, "U": {"size": len(U), "drawn": sorted(su)}}}


AUDIT_GRID = """Audit grid (one sheet per response; the auditor may read the whole contract):
Q1 verdict vs the WHOLE contract: supported / not supported (the contract does not settle it) / contradicted
Q2 cited passages (yes/no answers only): sufficient / insufficient (e.g. an exception left out) / no citation
   (a redundant passage left out does not make a citation insufficient; another probative passage is accepted)
Q3 each statement the verdict used (the program's line and its quote): faithful / unsupported / contradicted
   -> the response "contains an unsupported claim" if Q1 or any Q3 is unsupported; "contains a contradicted claim"
      if Q1 or any Q3 is contradicted. One response can be in both.
Q4 agreement with the ContractNLI label: agree / disagree / unsure (the gold is never changed; disagreements reported)
Q5 if wrong: evidence not retrieved / translation distorts it / wrong deduction / insufficient citation / open"""


def audit_sheet(report_path: pathlib.Path, data: Dict[str, dict]) -> pathlib.Path:
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    raw = json.loads(pathlib.Path(rep["raw_path"]).read_text(encoding="utf-8"))
    draw = rep["audit_draw"]
    split = data[rep["meta"]["split"]]
    docs = {d["id"]: d for d in split["documents"]}
    rows = {r["case_id"]: r for r in raw["rows"]}
    out = [AUDIT_GRID, ""]
    for stratum in ("A", "U"):
        for cid in draw["strata"][stratum]["drawn"]:
            r = rows[cid]
            doc = docs[r["doc_id"]]
            out += [f"=== {cid} (stratum {stratum}) verdict {r['verdict']} cited {r.get('cited')} shown {r['shown_ids']}",
                    "HYPOTHESIS: " + split["labels"][r["hyp_key"]]["hypothesis"], "PROGRAM:", r.get("program", ""),
                    "PROOF:", "\n".join(r.get("proof", [])), f"CONTRACT ({doc.get('url', '')}):",
                    "\n".join(f"[P{i}] {t}" for i, t in passages(doc)), ""]
    p = RAW_DIR / f"audit_sheet_{rep['manifest_sha']}.txt"
    p.write_text("\n".join(out), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------------------------------------- cost
def estimate(cases: List[dict], system: str, model: str, batch: bool) -> dict:
    """Planned calls and cost from character counts (4 chars per token), with a corrective round on a share of the
    readings and output lengths taken from earlier GrandNexus runs. An estimate, never a criterion."""
    from cost import PRICES, BATCH_FACTOR
    from grandnexus.llm_interface.translator_v5 import SYSTEM_TRANSLATE
    p = PRICES[model]
    n = len(cases)
    user_tok = sum((len(c["text"]) + len(c["hypothesis"]) + 60) / 4 for c in cases)
    if system == "gn":
        sys_tok, out_tok, corr_share = len(SYSTEM_TRANSLATE) / 4, 700, 0.30
        calls = n * (1 + corr_share)
        tin = user_tok * (1 + corr_share) + n * corr_share * out_tok          # a corrective round resends the program
        tout = n * out_tok * (1 + corr_share)
    else:
        sys_tok, out_tok, corr_share = len(SYSTEM_DIRECT_CITE) / 4, 25, 0.0
        calls, tin, tout = n, user_tok, n * out_tok
    cache_read = calls * sys_tok                                             # system prompt cached (the shorter one may not be)
    usd = (tin * p["input"] + tout * p["output"] + cache_read * p["cache_read"] + sys_tok * p["cache_write"]) * 1e-6
    usd *= BATCH_FACTOR if batch else 1.0
    return {"system": system, "cases": n, "planned_calls_max": n * (2 if system == "gn" else 1),
            "expected_calls": round(calls), "corrective_share_assumed": corr_share,
            "input_tokens": round(tin + cache_read), "output_tokens": round(tout), "batch": batch,
            "usd_estimate": round(usd, 2), "usd_cap_suggested": round(2 * usd, 2)}


# ---------------------------------------------------------------------------------------------------------- main
def choose_k(data: Dict[str, dict]) -> dict:
    """TRAIN only: mean recall of the gold evidence spans in BM25's top-k, per k of K_GRID (0 call, no text printed)."""
    sd = data["train"]
    keys = hyp_keys(sd["labels"])
    res = {}
    for k in K_GRID:
        hit = tot = allin = ncase = 0
        lens = []
        for doc in sd["documents"]:
            psg = passages(doc)
            for key in keys:
                _, ev = gold(doc, key)
                if not ev:
                    continue
                shown = set(retrieve(psg, sd["labels"][key]["hypothesis"], k))
                hit += len(set(ev) & shown); tot += len(ev); ncase += 1; allin += set(ev) <= shown
                lens.append(sum(len(t) for pid, t in psg if pid in shown))
        res[k] = {"span_recall": pct(hit, tot), "cases_all_in": pct(allin, ncase),
                  "mean_chars_shown": round(sum(lens) / max(1, len(lens)))}
    chosen = next((k for k in K_GRID if res[k]["span_recall"]["pct"] >= 100 * K_RULE_RECALL), K_GRID[-1])
    return {"rule": f"smallest k of {list(K_GRID)} with train gold-span recall >= {K_RULE_RECALL:.0%}", "per_k": res, "chosen_k": chosen}


def main(argv=None, client=None, data=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=None, help="contract-nli.zip or extracted folder (default tests_lab/data/)")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--choose-k", action="store_true")
    ap.add_argument("--split", default="train", choices=("train", "dev", "test"))
    ap.add_argument("--docs", type=int, default=5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--system", default="gn", choices=SYSTEMS)
    ap.add_argument("--controls-requested", action="store_true", help="required for llm_passages / llm_fulldoc (Khaled's request)")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--expect-sha", default=None, help="manifest sha written in the LOGBOOK (required on test/dev)")
    ap.add_argument("--max-usd", type=float, default=None, help="refuse to start if the estimate exceeds this")
    ap.add_argument("--audit-sheet", default=None)
    a = ap.parse_args(argv)
    data = data or load_cnli(a.data)

    if a.inspect:
        info = {s: {"documents": len(d["documents"]), "hypotheses": len(d["labels"])} for s, d in data.items()}
        info["dataset_sha"] = SOURCE_SHA
        tr = data["train"]
        info["train"]["labels"] = dict(Counter(gold(doc, k)[0] for doc in tr["documents"] for k in tr["labels"]))
        print(json.dumps(info, indent=1))
        return info
    if a.choose_k:
        res = choose_k(data)
        print(json.dumps(res, indent=1))
        return res
    if a.audit_sheet:
        p = audit_sheet(pathlib.Path(a.audit_sheet), data)
        print(f"audit sheet written: {p} (local, git-ignored; holds contract text)")
        return {"audit_sheet": str(p)}

    if a.system != "gn" and not a.controls_requested:
        raise SystemExit("the controls llm_passages / llm_fulldoc are prepared but run only on Khaled's request (--controls-requested)")
    cases, refs = build_cases(data, a.split, a.docs, a.seed, a.k, a.system)
    from grandnexus.llm_interface.translator_v5 import PROMPT_VERSION, SYSTEM_TRANSLATE
    from grandnexus.nexus_logic import ENGINE_VERSION
    meta = {"bench": BENCH_VERSION, "dataset": "ContractNLI v1 (contract-nli.zip)", "dataset_sha": SOURCE_SHA, "split": a.split, "docs": a.docs,
            "seed": a.seed, "k": a.k if a.system != "llm_fulldoc" else "all", "hypotheses": len(data[a.split]["labels"]),
            "passages": "ContractNLI spans", "retrieval": f"BM25 k1={BM25_K1} b={BM25_B}, per-contract idf",
            "order": "document order"}
    man = manifest(cases, refs, meta)
    est = estimate(cases, a.system, a.model, a.batch)
    labels = Counter(r["gold"] for r in refs)
    print(f"[G-A] split {a.split}, {len({c['doc_id'] for c in cases})} contracts, {len(cases)} cases, manifest sha {man['sha']}")
    if a.split == "train":
        print(f"      labels {dict(labels)}")
    if a.system == "gn":
        print(f"      system gn, model {a.model}, prompt {PROMPT_VERSION} (system prompt sha {_sha(SYSTEM_TRANSLATE)}), "
              f"engine {ENGINE_VERSION}, strict verdict")
    else:
        print(f"      system {a.system} (control), model {a.model}, prompt sha {_sha(SYSTEM_DIRECT_CITE)}")
    print(f"      planned calls: expected {est['expected_calls']}, at most {est['planned_calls_max']} "
          f"(1 reading + at most 1 corrective round per case{'' if a.system == 'gn' else '; no corrective round'}); "
          f"estimated ${est['usd_estimate']} ({'Batch' if a.batch else 'synchronous'}), suggested cap ${est['usd_cap_suggested']}")
    if a.dry_run:
        return {"manifest": man, "estimate": est}
    if a.split != "train":
        if a.expect_sha != man["sha"]:
            raise SystemExit(f"manifest sha {man['sha']} differs from --expect-sha {a.expect_sha}: STOP (write it in the LOGBOOK first)")
        MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
        mp = MANIFEST_DIR / f"manifest_GA_{a.split}_{a.docs}x{meta['hypotheses']}_{man['sha']}.json"
        if not mp.exists():
            mp.write_text(json.dumps(man, indent=1), encoding="utf-8")
        done = list(REPORT_DIR.glob(f"contract_GA_{a.system}_{man['sha']}_*.json"))
        if done:
            raise SystemExit(f"already measured: {done[0].name} (a manifest is measured once per system)")
    if a.max_usd is not None and est["usd_estimate"] > a.max_usd:
        raise SystemExit(f"estimate ${est['usd_estimate']} above --max-usd {a.max_usd}: STOP")

    from grandnexus.llm_interface.translator_v5 import Translator, _default_client
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = None
    cl = client
    if a.batch:
        from batch_runner import BatchSession
        session = BatchSession(client or _default_client(), RAW_DIR / f"batch_state_{a.system}_{man['sha']}.json")
        cl = session
    tr = Translator(client=cl, model=a.model) if cl is not None else Translator(model=a.model)
    psg_by_doc = {doc["id"]: passages(doc) for doc in draw_docs(data[a.split], a.docs, a.seed)}

    def job(c):
        shown = [(i, dict(psg_by_doc[c["doc_id"]])[i]) for i in c["shown_ids"]]
        return run_gn(tr, c, shown) if a.system == "gn" else run_direct(tr, c)

    t0 = time.time()
    if session is not None:
        res = session.run({c["case_id"]: (lambda c=c: job(c)) for c in cases})
    else:
        res = {}
        for c in cases:
            try:
                res[c["case_id"]] = job(c)
            except Exception as e:  # noqa: BLE001
                res[c["case_id"]] = e
    rows = []
    for c in cases:
        r = res[c["case_id"]]
        base = {k: c[k] for k in ("case_id", "doc_id", "hyp_key", "shown_ids", "n_passages")}
        if isinstance(r, Exception):
            rows.append({**base, "verdict": "failure", "cited": [], "error": f"{type(r).__name__}: {str(r)[:200]}"})
        else:
            rows.append({**base, **r})
    from cost import cost_usd, from_receipts
    cost = cost_usd(session.usage(), a.model) if session is not None else from_receipts(tr.receipts, a.model)
    ref_by = {r["case_id"]: r for r in refs}
    sc = score(rows, ref_by)
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    raw_path = RAW_DIR / f"raw_GA_{a.system}_{a.split}_{man['sha']}_{stamp}.json"
    raw_path.write_text(json.dumps({"meta": meta, "rows": rows, "references": refs}, indent=1, default=str), encoding="utf-8")
    report = {"meta": meta, "manifest_sha": man["sha"], "system": a.system, "model": a.model,
              "prompt_version": PROMPT_VERSION, "system_prompt_sha": _sha(SYSTEM_TRANSLATE if a.system == "gn" else SYSTEM_DIRECT_CITE),
              "engine_version": ENGINE_VERSION, "models_seen": sorted({str(r.get("model")) for r in rows if r.get("model")}),
              "cost": cost, "estimate": est, "seconds": round(time.time() - t0, 1), "score": sc,
              "audit_draw": audit_draw(rows), "audit": "audit pending", "raw_path": str(raw_path),
              "retries": len(tr.retry_log)}
    if a.split == "train":
        report["note"] = "train split: development / diagnosis only, never a measurement"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    rp = REPORT_DIR / f"contract_GA_{a.system}_{man['sha']}_{stamp}.json"
    if a.split != "train":
        rp.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    else:
        rp = RAW_DIR / rp.name
        rp.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    if session is not None:
        session.finish()
    s = sc
    print(f"accuracy {s['accuracy']['n']}/{s['accuracy']['d']} ({s['accuracy']['pct']}%), decidable "
          f"{s['accuracy_decidable']['n']}/{s['accuracy_decidable']['d']}, asserted errors {s['asserted_errors_over_all']['n']}/"
          f"{s['asserted_errors_over_all']['d']} (over answered {s['asserted_errors_over_answered']['n']}/{s['asserted_errors_over_answered']['d']}), "
          f"failures {s['categories']['technical_failure']['n']}")
    if cost:
        print(f"cost ${cost['usd']} ({cost['calls']} calls)")
    print(f"report {rp}")
    return report


if __name__ == "__main__":
    main()
