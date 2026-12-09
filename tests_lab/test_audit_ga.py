"""Offline tests of tools/audit_ga.py (G-A audit page, phase 1): 0 API call, no ContractNLI file needed. A run of the
bench on the contract written for tests_lab/test_bench_contract.py (fake client) gives a report and raw outputs; the
audit page is then driven through its HTTP server on 127.0.0.1.
    python -W ignore tests_lab/test_audit_ga.py
"""
import json
import pathlib
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests_lab"))
import bench_contract as G                                    # noqa: E402
import test_bench_contract as T                               # noqa: E402
import audit_ga as A                                          # noqa: E402


def check(cond, msg):
    if not cond:
        print("FAIL", msg)
        sys.exit(1)
    print("ok  ", msg)


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    G.RAW_DIR, G.REPORT_DIR, G.MANIFEST_DIR = tmp / "raw", tmp / "rep", tmp / "man"
    data = T.DATA
    T.PROG["nda-4"] = '```nx\ngoverned(agreement, new_york). @ "This Agreement is governed by the laws of the State of New York"\n? governed(agreement, england).\n```'
    dry = G.main(["--split", "test", "--docs", "3", "--seed", "41", "--k", "6", "--dry-run"], client=T.Fake(), data=data)
    G.main(["--split", "test", "--docs", "3", "--seed", "41", "--k", "6", "--expect-sha", dry["manifest"]["sha"]],
           client=T.Fake(), data=data)
    rep_path = next(G.REPORT_DIR.glob("contract_GA_gn_*.json"))
    audit_file = tmp / "audit.json"
    a = A.Audit(rep_path, data=data, audit_path=audit_file)
    n_a = sum(1 for _, s in a.order if s == "A")
    check(len(a.order) == 12 and n_a == 9, "the frozen draw of the report is used (A = yes/no answers, U = unknown)")

    srv = A.serve(a, 0)
    host, port = srv.server_address
    check(host == "127.0.0.1", "served on 127.0.0.1 only")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    get = lambda p: urllib.request.urlopen(base + p).read().decode("utf-8")

    def post(p, form, token=True, headers=None):
        f = dict(form, token=a.token) if token else dict(form)
        req = urllib.request.Request(base + p, data=urllib.parse.urlencode(f).encode("utf-8"), method="POST",
                                     headers=headers or {})
        try:
            return urllib.request.urlopen(req).read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}"

    cid = next(c for c, s in a.order if s == "A" and a.rows[c]["hyp_key"] == "nda-1")
    q = urllib.parse.quote(cid)
    h = get(f"/case?id={q}")
    check("Audit G-A" in get("/") and "Hypothèse" in h and "Montre-moi le contrat entier" in h, "French page")
    check(T.LABELS["nda-1"]["hypothesis"] in h.replace("&#x27;", "'"), "hypothesis in its original English")
    check("Entailment" not in h and "passages de preuve annotés" not in h, "label and gold evidence hidden before Q1-Q3")
    check(" checked" not in h, "no option pre-selected")
    check(h.count("Incertain") >= 3, "'incertain' offered on every question")

    c = get(f"/view?case={q}&v=contract")
    check(all(f'id="P{i}"' in c for i in range(6)) and "cité" in c, "whole contract, numbered, cited passages marked")
    check("P1" in get(f"/view?case={q}&v=cited") and "P2" in get(f"/view?case={q}&v=cited"), "cited passages of the run")
    r = get(f"/view?case={q}&v=rule")
    check("Preuve du moteur" in r and "★" in r and "required_by_law" in r, "rule: stored proof and used statements")
    check("Lesquels" not in get(f"/ask?case={q}&q=" + urllib.parse.quote("Lesquels as-tu cités ?")) and
          "cited" in a.route("Lesquels as-tu cités ?") and a.route("Montre-moi le contrat entier") == "contract"
          and a.route("Quelle règle as-tu utilisée ?") == "rule" and a.route("Quels passages as-tu reçus ?") == "shown",
          "typed questions routed to the stored traces")
    check("après le figeage" in get(f"/ask?case={q}&q=" + urllib.parse.quote("Que penses-tu du droit ?")),
          "a free question is refused before the freeze (no model)")

    # missing-trace notes
    u = next(c for c, s in a.order if s == "U")
    fake_row = dict(a.rows[cid], proof=[], citation_mode="all_anchored")
    a.rows["x"] = fake_row
    notes = " ".join(a.trace_notes("x"))
    check("Preuve non enregistrée" in notes and "Citation reconstituée" in notes, "a missing trace is said as such")
    del a.rows["x"]
    check("aucune citation exigée" in get(f"/view?case={urllib.parse.quote(u)}&v=cited"), "unknown: no citation required")

    # grading
    post("/save", {"case": cid, "step": "step2", "q4": "agree", "q5": "not_an_error"})
    check("step2" not in a.judgment(cid), "Q4 refused before Q1-Q3")
    post("/save", {"case": cid, "step": "step1", "q1": "supported"})
    check("step1" not in a.judgment(cid), "an incomplete step 1 is refused")
    used = a.used(cid)
    form = {"case": cid, "step": "step1", "q1": "uncertain", "q2": "sufficient", "comment1": "<b>x</b>"}
    form.update({f"q3_{s}": "faithful" for s in used})
    post("/save", form)
    check(a.judgment(cid)["step1"]["answers"]["q1"] == "uncertain", "step 1 saved, 'incertain' accepted")
    h = get(f"/case?id={q}")
    check("Entailment (yes)" in h and "P1, P2" in h, "label and gold evidence revealed after Q1-Q3")
    check("<b>x</b>" not in h, "comments escaped")
    form["q1"] = "supported"
    post("/save", form)
    check(a.judgment(cid)["step1"]["answers"]["q1"] == "uncertain", "Q1-Q3 not changed after the label without the box")
    check("je corrige après avoir vu le label" in get(f"/case?id={q}"), "the correction box is offered")
    post("/save", dict(form, after_label="yes"))
    check(a.judgment(cid)["step1"]["changed_after_label"] and a.state["history"][-1]["after_label"]
          and a.state["history"][-1]["replaces"]["answers"]["q1"] == "uncertain",
          "a correction after the label is marked and keeps the earlier answer")
    check(post("/save", dict(form, q1="contradicted"), token=False) == "HTTP 403"
          and a.judgment(cid)["step1"]["answers"]["q1"] == "supported", "a POST without the page token is refused")
    check(post("/save", dict(form, q1="contradicted", after_label="yes"), headers={"Origin": "https://evil.example"}) == "HTTP 403",
          "a POST from another origin is refused")

    # resume: a new instance reads the same file
    b = A.Audit(rep_path, data=data, audit_path=audit_file)
    check(b.judgment(cid)["step1"]["answers"]["q1"] == "supported", "interrupt and resume")

    # freeze
    check(post("/freeze", {}, token=False) == "HTTP 403", "freeze without the token refused")
    post("/freeze", {})
    check(not a.state["frozen"], "freeze refused while cases are incomplete")
    for c2, s in a.order:
        f1 = {"case": c2, "step": "step1", "q1": "uncertain"}
        if s == "A":
            f1["q2"] = "uncertain"
        f1.update({f"q3_{x}": "uncertain" for x in a.used(c2)})
        if "step1" in a.judgment(c2):
            f1["after_label"] = "yes"
        post("/save", f1)
        post("/save", {"case": c2, "step": "step2", "q4": "uncertain", "q5": "open"})
    check(all(a.complete(c2) for c2, _ in a.order), "40-style completion reached on the test draw")
    post("/freeze", {})
    check(a.state["frozen"] and len(a.state["frozen"]["judgments_sha"]) == 16, "Figer writes the sha of the judgments")
    check(a.state["frozen"]["step1_changed_after_label"] == 1, "the freeze counts the corrections after the label")
    before = json.dumps(a.state["judgments"], sort_keys=True)
    post("/save", {"case": cid, "step": "step2", "q4": "disagree", "q5": "open"})
    check(json.dumps(a.state["judgments"], sort_keys=True) == before, "no change after the freeze")
    check(" disabled" in get(f"/case?id={q}"), "the form is locked after the freeze")
    on_disk = json.loads(audit_file.read_text(encoding="utf-8"))
    check(on_disk["frozen"] == a.state["frozen"], "frozen state on disk")
    srv.shutdown()
    print("ALL OK")


if __name__ == "__main__":
    main()
