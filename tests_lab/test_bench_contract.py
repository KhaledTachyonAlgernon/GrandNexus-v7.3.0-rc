"""Offline tests of tools/bench_contract.py (track G-A, logbook 127): 0 API call, no ContractNLI file needed.
A small contract written for this test (not from ContractNLI) in ContractNLI's format, and a fake client that answers
by hypothesis. Checks: loading, label map, passage ids, BM25 and document order, citations from the anchors of the
statements used, the two targeted cases (a general clause and its exception both needed; two redundant passages, one
enough), scoring categories with failures in the denominator, the manifest (no text, no label), audit draw, controls
guarded, batch = synchronous.
    python -W ignore tests_lab/test_bench_contract.py
"""
import io
import json
import pathlib
import sys
import tempfile
import zipfile
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import bench_contract as G                                    # noqa: E402

SPANS = [
    "1. Confidential Information.",                                                                         # P0
    "The Recipient shall not disclose Confidential Information to any third party.",                        # P1
    "The obligations of this Section shall not apply to information that is required to be disclosed by law.",  # P2
    "This Agreement is governed by the laws of the State of New York.",                                      # P3
    "The Recipient may disclose Confidential Information to its employees who need to know it.",             # P4
    "The Recipient is permitted to share Confidential Information with employees having a need to know.",    # P5
]
TEXT, OFF = "", []
for sp in SPANS:
    OFF.append([len(TEXT), len(TEXT) + len(sp)])
    TEXT += sp + "\n"
LABELS = {
    "nda-1": {"short_description": "law", "hypothesis": "Receiving Party may disclose information required to be disclosed by law."},
    "nda-2": {"short_description": "employees", "hypothesis": "Receiving Party may share Confidential Information with its employees."},
    "nda-3": {"short_description": "no rights", "hypothesis": "Agreement shall not grant Receiving Party any right to Confidential Information."},
    "nda-4": {"short_description": "law gov", "hypothesis": "The Agreement is governed by the laws of New York."},
}
ANN = {"nda-1": {"choice": "Entailment", "spans": [1, 2]}, "nda-2": {"choice": "Entailment", "spans": [4, 5]},
       "nda-3": {"choice": "NotMentioned", "spans": []}, "nda-4": {"choice": "Entailment", "spans": [3]}}


def doc(i):
    return {"id": i, "file_name": f"{i}.txt", "text": TEXT, "document_type": "test", "url": "", "spans": OFF,
            "annotation_sets": [{"annotations": ANN}]}


DATA = {s: {"documents": [doc(f"{s}{i}") for i in range(3)], "labels": LABELS} for s in ("train", "test")}

# programs the fake translator returns, by hypothesis (quotes copied from the passages)
PROG = {
    "nda-1": '''```nx
required_by_law(V) => not bound(V). @ "shall not apply to information that is required to be disclosed by law"
not bound(V) => may_disclose(V). @ "The Recipient shall not disclose Confidential Information to any third party"
required_by_law(x). @ "required to be disclosed by law"
? may_disclose(x).
```''',
    # the redundant pair: only P5 is quoted, which is enough
    "nda-2": '''```nx
may_share(recipient, employees). @ "The Recipient is permitted to share Confidential Information with employees having a need to know"
? may_share(recipient, employees).
```''',
    # an assertion the contract does not support (gold NotMentioned)
    "nda-3": '''```nx
no_right(recipient). @ "The Recipient shall not disclose Confidential Information"
? no_right(recipient).
```''',
    "nda-4": "FAIL",
}


class Fake:
    """Answers by hypothesis; "FAIL" raises (a technical failure)."""
    def __init__(self):
        self.messages = self
        self.calls = 0

    def create(self, model, max_tokens, system, messages):
        self.calls += 1
        user = messages[0]["content"]
        key = next(k for k, v in LABELS.items() if v["hypothesis"] in user)
        if "VERDICT" in (system if isinstance(system, str) else system[0]["text"]):
            txt = "VERDICT: yes\nPASSAGES: P4, P99"
        else:
            if PROG[key] == "FAIL":
                raise RuntimeError("bad request (planted)")
            txt = PROG[key]
        return SimpleNamespace(id=f"f{self.calls}", model="fake-model", content=[SimpleNamespace(text=txt)],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))


def check(cond, msg):
    if not cond:
        print("FAIL", msg)
        sys.exit(1)
    print("ok  ", msg)


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    G.RAW_DIR, G.REPORT_DIR, G.MANIFEST_DIR = tmp / "raw", tmp / "rep", tmp / "man"
    # loading from a zip in ContractNLI's layout
    zp = tmp / "contract-nli.zip"
    with zipfile.ZipFile(zp, "w") as z:
        for s, d in DATA.items():
            z.writestr(f"contract-nli/{s}.json", json.dumps(d))
    data = G.load_cnli(zp)
    check(set(data) == {"train", "test"} and len(data["train"]["documents"]) == 3, "zip loaded, splits found")
    check(G.LABEL_MAP == {"Entailment": "yes", "Contradiction": "no", "NotMentioned": "unknown"}, "label map")
    d0 = data["train"]["documents"][0]
    ps = G.passages(d0)
    check([p for p, _ in ps] == list(range(6)) and ps[2][1] == SPANS[2], "passage id = ContractNLI span index")
    check(G.gold(d0, "nda-2") == ("yes", [4, 5]) and G.gold(d0, "nda-3") == ("unknown", []), "gold label and evidence")
    check(G.hyp_keys({"nda-11": 0, "nda-2": 0, "nda-1": 0}) == ["nda-1", "nda-2", "nda-11"], "hypothesis keys in numeric order")

    # BM25: relevant passages first, presentation in document order
    rank = G.bm25_rank(ps, LABELS["nda-2"]["hypothesis"])
    check(rank[0][0] in (4, 5), "BM25 ranks an employees passage first")
    top = G.retrieve(ps, LABELS["nda-1"]["hypothesis"], 3)
    check(top == sorted(top) and 2 in top, "top-k returned in document order, the law exception retrieved")
    check(G.render(ps, [2, 4]).splitlines()[0].startswith("[P2] "), "passages rendered as [P<id>] lines")

    # anchors -> passages
    check(G.anchor_passages("required to be disclosed by law", ps) == [2], "an anchor cites its passage")
    check(G.anchor_passages("to any third party. The obligations", ps) == [1, 2], "an anchor across two passages cites both")
    check(G.anchor_passages("P2 The obligations of this Section", ps) == [2], "a quote that copied its label is still placed")
    cited, amb = G.cite(["a", "b"], {"a": "Confidential Information", "b": "to its employees who need to know it"}, ps)
    check(cited == [4] and amb == 0, "an ambiguous anchor is resolved to a passage already cited")
    cited, amb = G.cite(["a"], {"a": "Confidential Information"}, ps)
    check(amb == 1 and len(cited) > 1, "an unresolved ambiguous anchor cites all its passages and is counted")

    # categories
    C = G.category
    check(C("unknown", "yes") == "unsupported_assertion" and C("no", "yes") == "contradicted_assertion"
          and C("yes", "no") == "contradicted_assertion" and C("yes", "unknown") == "decidable_abstention"
          and C("unknown", "unknown") == "correct" and C("unknown", "failure") == "technical_failure"
          and C("yes", "contradictory") == "contradictory_output", "scoring categories")

    # end to end, synchronous, k = 6 (everything shown)
    fake = Fake()
    rep = G.main(["--split", "train", "--docs", "2", "--seed", "1", "--k", "6"], client=fake, data=data)
    raw = json.loads(pathlib.Path(rep["raw_path"]).read_text(encoding="utf-8"))
    rows = {r["hyp_key"]: r for r in raw["rows"] if r["doc_id"] == raw["rows"][0]["doc_id"]}
    check(rows["nda-1"]["verdict"] == "yes" and rows["nda-1"]["cited"] == [1, 2],
          "general clause + exception: both statements used, both passages cited")
    check(rows["nda-2"]["verdict"] == "yes" and rows["nda-2"]["cited"] == [5], "redundant pair: one passage cited")
    sc = rep["score"]
    check(sc["n_cases"] == 8 and sc["per_gold"] == {"yes": 6, "unknown": 2}, "8 cases, gold counts")
    check(sc["categories"]["technical_failure"]["n"] == 2 and sc["accuracy"]["d"] == 8,
          "a failure stays in the accuracy denominator")
    check(sc["confusion_gold_x_output"]["yes"]["failure"] == 2 and sc["confusion_gold_x_output"]["unknown"]["unknown"] == 0,
          "a failure is never a good unknown (own column)")
    check(sc["categories"]["unsupported_assertion"]["n"] == 2, "yes on NotMentioned = unsupported assertion")
    check(sc["asserted_errors_over_all"] == {"n": 2, "d": 8, "pct": 25.0}
          and sc["asserted_errors_over_answered"] == {"n": 2, "d": 6, "pct": 33.33}, "asserted errors over all and over answered")
    check(sc["citations"]["cites_some_gold_span"]["n"] == 4 and sc["citations"]["citation_missing"]["n"] == 0,
          "redundant passage left out is not a missing citation")
    check(sc["retrieval"]["cases_all_gold_spans_in_topk"]["pct"] == 100.0, "k = all: recall 100%")
    check(isinstance(sc["accuracy_ci95_by_contract"], list), "bootstrap by contract")
    check("Confidential" not in json.dumps(rep), "the report holds no contract or hypothesis text")

    # the exception not retrieved (k = 1): the same reading cannot be anchored, the case is decided without it
    rank1 = G.retrieve(ps, LABELS["nda-1"]["hypothesis"], 1)
    check(not {1, 2} <= set(rank1), "k = 1 cannot show both the clause and its exception")

    # manifest: no text, no label, sha moves with the gold
    cases, refs = G.build_cases(data, "test", 2, 41, 3)
    m1 = G.manifest(cases, refs, {"x": 1})
    refs2 = [dict(r, gold="no") if i == 0 else r for i, r in enumerate(refs)]
    m2 = G.manifest(cases, refs2, {"x": 1})
    s = json.dumps(m1)
    check("Recipient" not in s and "hypothesis" not in s and "Entailment" not in s and '"gold"' not in s,
          "manifest holds ids and shas only")
    check(m1["sha"] != m2["sha"] and m1["sha"] == G.manifest(cases, refs, {"x": 1})["sha"], "manifest sha stable, moves with the gold")
    check("evidence" not in cases[0] and "gold" not in cases[0], "a case given to the system holds no label or evidence")

    # measurement guards
    try:
        G.main(["--split", "test", "--docs", "2", "--k", "3"], client=Fake(), data=data)
        check(False, "test split without --expect-sha refused")
    except SystemExit as e:
        check("expect-sha" in str(e), "test split without --expect-sha refused")
    try:
        G.main(["--split", "train", "--docs", "1", "--system", "llm_passages"], client=Fake(), data=data)
        check(False, "controls refused without --controls-requested")
    except SystemExit as e:
        check("Khaled" in str(e), "controls refused without --controls-requested")
    dry = G.main(["--split", "test", "--docs", "2", "--seed", "41", "--k", "3", "--dry-run"], client=Fake(), data=data)
    sha = dry["manifest"]["sha"]
    f2 = Fake()
    G.main(["--split", "test", "--docs", "2", "--seed", "41", "--k", "3", "--expect-sha", sha], client=f2, data=data)
    check(f2.calls > 0 and list(G.MANIFEST_DIR.glob("manifest_GA_test_*.json")), "measurement runs with the sha, manifest written")
    try:
        G.main(["--split", "test", "--docs", "2", "--seed", "41", "--k", "3", "--expect-sha", sha], client=Fake(), data=data)
        check(False, "a manifest is measured once")
    except SystemExit as e:
        check("already measured" in str(e), "a manifest is measured once")
    try:
        G.main(["--split", "train", "--docs", "2", "--max-usd", "0.0000001"], client=Fake(), data=data)
        check(False, "--max-usd refuses")
    except SystemExit as e:
        check("max-usd" in str(e), "--max-usd refuses a run above the cap")

    # control format (prepared, run here only with the fake)
    v, c, ok = G.parse_direct("VERDICT: no\nPASSAGES: P3, P7")
    check((v, c, ok) == ("no", [3, 7], True) and G.parse_direct("I think yes")[0] == "failure"
          and G.parse_direct("VERDICT: yes | no | unknown\nPASSAGES: none")[0] == "failure"
          and G.parse_direct("VERDICT: yes\nVERDICT: no")[0] == "failure"
          and G.parse_direct("VERDICT: Unknown.\nPASSAGES: none")[:2] == ("unknown", []),
          "control reply parsed; unreadable, echoed or double verdict = failure")
    rc = G.main(["--split", "train", "--docs", "1", "--k", "3", "--system", "llm_passages", "--controls-requested"], client=Fake(), data=data)
    check(rc["score"]["citations"]["citation_invalid_id"]["n"] > 0, "a cited id that was not shown is counted invalid")

    # audit draw: deterministic, stratified
    rr = [{"case_id": f"c{i}", "verdict": "yes" if i % 3 else "unknown"} for i in range(90)]
    a1, a2 = G.audit_draw(rr), G.audit_draw(rr)
    check(a1 == a2 and len(a1["strata"]["A"]["drawn"]) == 30 and len(a1["strata"]["U"]["drawn"]) == 10, "audit draw 30 + 10, seeded")

    # batch = synchronous (scripted batch API)
    from batch_runner import BatchSession

    class FakeBatches:
        def __init__(self, inner):
            self.inner, self.store, self.n = inner, {}, 0
            self.messages = SimpleNamespace(batches=self)

        def create(self, requests):
            self.n += 1
            bid = f"b{self.n}"
            out = []
            for r in requests:
                try:
                    m = self.inner.create(**r["params"])
                    out.append(SimpleNamespace(custom_id=r["custom_id"], result=SimpleNamespace(type="succeeded", message=m)))
                except Exception:
                    out.append(SimpleNamespace(custom_id=r["custom_id"], result=SimpleNamespace(type="errored", error=None)))
            self.store[bid] = out
            return SimpleNamespace(id=bid)

        def retrieve(self, bid):
            return SimpleNamespace(processing_status="ended")

        def results(self, bid):
            return self.store[bid]

    G.REPORT_DIR = tmp / "rep2"
    rb = G.main(["--split", "train", "--docs", "2", "--seed", "1", "--k", "6", "--batch"], client=FakeBatches(Fake()), data=data)
    check(rb["score"]["categories"] == rep["score"]["categories"]
          and rb["score"]["citations"]["cites_some_gold_span"] == rep["score"]["citations"]["cites_some_gold_span"],
          "batch mode gives the synchronous scores")
    print("ALL OK")


if __name__ == "__main__":
    main()
