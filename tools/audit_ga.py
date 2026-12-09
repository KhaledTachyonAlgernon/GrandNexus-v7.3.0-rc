#!/usr/bin/env python
"""
Track G-A human audit, phase 1 (logbook 127 plan, Khaled's validation of 2026-12-09): a local page, in French, where
Khaled grades the 40 drawn responses with the Q1-Q5 grid while asking GrandNexus for the traces of the ORIGINAL run.
Offline, 0 API call, standard library only; the page is served on 127.0.0.1 only; contracts, hypotheses, programs and
citations stay in their original English; nothing is sent anywhere.

  python -W ignore tools/audit_ga.py --report tests_lab/resultats/contract/contract_GA_gn_9dc67055ac742a3a_2026-12-09_134227.json
  -> open http://127.0.0.1:8765  (Ctrl+C in the terminal stops it; run the same command again to resume)

What the page shows for a case: the hypothesis, GrandNexus's verdict, and on request ("Montre-moi le contrat entier",
"Quels passages as-tu reçus ?", "Lesquels as-tu cités ?", "Quelle règle as-tu utilisée ?") the stored traces only:
the whole contract (P0, P1, ...), the passages shown in the run (presentation order), the passages cited, the engine's
proof and the program's statements with their exact quotes and passages. A missing trace is said as such. These are
NOT new explanations: no model is called.

Grading, in two steps per case (no option pre-selected, "incertain" everywhere):
  step 1  Q1 verdict vs the whole contract, Q2 cited passages, Q3 each statement the verdict used, a comment;
  step 2  only after step 1 is saved: the ContractNLI label and its evidence passages are revealed; Q4, Q5.
Every save is appended with its time to the audit file (a change keeps the earlier answer in the history).
"Figer" (Freeze) is allowed once the 40 cases have both steps; it writes the sha of the judgments; after it the
server refuses any change. The audit file lives beside the raw outputs (git-ignored): tests_lab/data/contractnli_runs/.

Phase 2 (free discussion after the freeze) is NOT built: see docs/track_GA_audit.md for what would stay local and
which excerpts would be sent to an external model; Khaled decides on it separately.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import pathlib
import re
import secrets
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import bench_contract as G                                                          # noqa: E402

Q1_A = [("supported", "Soutenu par le contrat"), ("not_supported", "Non soutenu (le contrat ne tranche pas)"),
        ("contradicted", "Contredit par le contrat"), ("uncertain", "Incertain")]
Q1_U = [("supported", "Justifié : le contrat ne tranche pas"), ("not_supported", "Injustifié : le contrat tranche"),
        ("uncertain", "Incertain")]
Q2 = [("sufficient", "Suffisants"), ("insufficient", "Insuffisants (ex. exception omise)"), ("no_citation", "Aucune citation"),
      ("uncertain", "Incertain")]
Q3 = [("faithful", "Fidèle"), ("unsupported", "Non étayé"), ("contradicted", "Contredit"), ("uncertain", "Incertain")]
Q4 = [("agree", "D'accord avec le label"), ("disagree", "Pas d'accord"), ("uncertain", "Incertain")]
Q5 = [("not_an_error", "Pas une erreur"), ("evidence_not_retrieved", "Preuve non retrouvée"),
      ("translation_distorts", "Traduction qui déforme"), ("wrong_deduction", "Déduction incorrecte"),
      ("insufficient_citation", "Citation insuffisante"), ("open", "Cause ouverte / incertain")]
VERDICT_FR = {"yes": "yes (oui)", "no": "no (non)", "unknown": "unknown (ne sait pas)", "contradictory": "contradictory",
              "failure": "échec technique"}
LABEL_FR = {"yes": "Entailment (yes)", "no": "Contradiction (no)", "unknown": "NotMentioned (unknown)"}


# ---------------------------------------------------------------------------------------------------- traces
def statements(program: str) -> Dict[str, str]:
    """sid -> statement text, numbered exactly as grandnexus.nexus_logic.core.parse numbers them."""
    from grandnexus.nexus_logic.core import _split_line
    out, n = {}, 0
    for raw in (program or "").splitlines():
        s = raw.strip()
        if not s or s.startswith("```") or s.startswith("#"):
            continue
        for seg in _split_line(s):
            n += 1
            out[f"s{n}"] = seg
    return out


def anchor_of(stmt: str) -> Optional[str]:
    m = re.search(r'@\s*"(.*)"\s*$', stmt)
    return m.group(1) if m else None


class Audit:
    """The 40 drawn cases with their traces, the dataset texts, and the audit file."""

    def __init__(self, report_path, raw_path=None, data=None, audit_path=None) -> None:
        self.report_path = pathlib.Path(report_path)
        self.rep = json.loads(self.report_path.read_text(encoding="utf-8"))
        rp = pathlib.Path(raw_path or self.rep["raw_path"])
        if not rp.exists():                                    # a report moved from another machine: same file name
            rp = G.RAW_DIR / pathlib.Path(str(self.rep["raw_path"]).replace("\\", "/")).name
        self.raw = json.loads(rp.read_text(encoding="utf-8"))
        data = data or G.load_cnli()
        split = data[self.rep["meta"]["split"]]
        self.labels = split["labels"]
        self.docs = {d["id"]: d for d in split["documents"]}
        self.rows = {r["case_id"]: r for r in self.raw["rows"]}
        self.refs = {r["case_id"]: r for r in self.raw["references"]}
        draw = self.rep["audit_draw"]
        self.order: List[Tuple[str, str]] = [(cid, s) for s in ("A", "U") for cid in draw["strata"][s]["drawn"]]
        self.stratum = dict(self.order)
        self.path = pathlib.Path(audit_path) if audit_path else G.RAW_DIR / f"audit_GA_{self.rep['manifest_sha']}.json"
        self.lock = threading.Lock()
        self.token = secrets.token_hex(16)        # required on every POST: another web page cannot write the audit
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.state = {"manifest_sha": self.rep["manifest_sha"], "report": self.report_path.name,
                          "draw_seed": draw["seed"], "cases": [c for c, _ in self.order], "judgments": {},
                          "history": [], "frozen": None}
            self._save()

    # -- persistence
    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def judgment(self, cid: str) -> dict:
        return self.state["judgments"].get(cid, {})

    def complete(self, cid: str) -> bool:
        j = self.judgment(cid)
        return "step1" in j and "step2" in j

    def save_step(self, cid: str, step: str, answers: dict) -> Tuple[bool, str]:
        with self.lock:
            if self.state["frozen"]:
                return False, "La notation est figée : aucune modification possible."
            if cid not in self.stratum:
                return False, "Cas inconnu."
            missing = self.missing(cid, step, answers)
            if missing:
                return False, "Réponse manquante : " + ", ".join(missing)
            if step == "step2" and "step1" not in self.judgment(cid):
                return False, "Enregistre d'abord Q1 à Q3."
            after_label = step == "step1" and "step1" in self.judgment(cid)
            if after_label and answers.get("after_label") != "yes":
                return False, ("Q1 à Q3 sont déjà enregistrées et le label est visible : coche « je corrige après avoir "
                               "vu le label » pour les modifier (la correction sera marquée).")
            j = self.state["judgments"].setdefault(cid, {})
            entry = {"case_id": cid, "step": step, "answers": answers, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                     "replaces": j.get(step), "after_label": after_label}
            self.state["history"].append(entry)
            j[step] = {"answers": answers, "at": entry["at"],
                       "changed_after_label": after_label or j.get(step, {}).get("changed_after_label", False)}
            self._save()
            return True, "Enregistré."

    def missing(self, cid: str, step: str, a: dict) -> List[str]:
        if step == "step1":
            need = ["q1"] + (["q2"] if self.stratum[cid] == "A" else []) + [f"q3_{s}" for s in self.used(cid)]
        else:
            need = ["q4", "q5"]
        return [k for k in need if not a.get(k)]

    def freeze(self) -> Tuple[bool, str]:
        with self.lock:
            if self.state["frozen"]:
                return False, "Déjà figée."
            todo = [c for c, _ in self.order if not self.complete(c)]
            if todo:
                return False, f"{len(todo)} cas incomplets : impossible de figer."
            sha = hashlib.sha256(json.dumps(self.state["judgments"], sort_keys=True, ensure_ascii=False)
                                 .encode("utf-8")).hexdigest()[:16]
            self.state["frozen"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "judgments_sha": sha,
                                    "step1_changed_after_label": sum(1 for v in self.state["judgments"].values()
                                                                     if v.get("step1", {}).get("changed_after_label"))}
            self._save()
            return True, f"Notation figée. Empreinte {sha}."

    # -- traces of the original run
    def used(self, cid: str) -> List[str]:
        r = self.rows[cid]
        return list(r.get("used") or []) if r["verdict"] in ("yes", "no", "contradictory") else []

    def passages(self, cid: str) -> List[Tuple[int, str]]:
        return G.passages(self.docs[self.rows[cid]["doc_id"]])

    def trace_notes(self, cid: str) -> List[str]:
        r = self.rows[cid]
        notes = []
        if r["verdict"] == "failure":
            notes.append("Échec technique : aucune trace de lecture.")
        if not r.get("program"):
            notes.append("Programme non enregistré.")
        if r["verdict"] in ("yes", "no") and not r.get("proof"):
            notes.append("Preuve non enregistrée par le moteur (verdict par réfutation ou par cas disjonctifs) : "
                         "seuls les énoncés et leurs citations sont disponibles.")
        if r.get("citation_mode") == "all_anchored":
            notes.append("Citation reconstituée : le moteur n'a pas indiqué les énoncés utilisés, tous les énoncés "
                         "ancrés sont cités.")
        if r.get("ambiguous_anchors"):
            notes.append(f"Citation ambiguë : {r['ambiguous_anchors']} citation(s) présente(s) dans plusieurs passages.")
        if r.get("cannot_express"):
            notes.append(f"Le traducteur a déclaré {r['cannot_express']} phrase(s) inexprimable(s) (# cannot express).")
        if r["verdict"] == "unknown":
            notes.append("Verdict unknown : pas de citation exigée.")
        return notes

    def answer(self, cid: str, view: str) -> str:
        """HTML of one view. Only stored data: no model is called."""
        r, ps = self.rows[cid], self.passages(cid)
        d = dict(ps)
        cited, shown = set(r.get("cited") or []), list(r.get("shown_ids") or [])
        if view == "contract":
            rows = "".join(
                f'<div class="p{" cited" if i in cited else ""}{" shown" if i in shown else ""}" id="P{i}">'
                f'<b>P{i}</b>{" <span class=tag>reçu</span>" if i in shown else ""}'
                f'{" <span class=tag2>cité</span>" if i in cited else ""} {html.escape(t)}</div>' for i, t in ps)
            return ("<p>Contrat entier (anglais d'origine). Ctrl+F pour chercher une exception ; "
                    "les passages reçus et cités sont marqués.</p>" + rows)
        if view == "shown":
            if not shown:
                return "<p class=miss>Trace manquante : liste des passages reçus non enregistrée.</p>"
            return ("<p>Passages reçus par GrandNexus, dans l'ordre présenté (ordre du document) :</p>"
                    + "".join(f'<div class="p"><a href="#P{i}" onclick="show(\'contract\',{i})"><b>P{i}</b></a> '
                              f"{html.escape(d.get(i, '[passage absent du contrat]'))}</div>" for i in shown))
        if view == "cited":
            if r["verdict"] not in ("yes", "no", "contradictory"):
                return "<p>Verdict unknown : GrandNexus ne cite aucun passage (aucune citation exigée).</p>"
            if not cited:
                return "<p class=miss>Aucun passage cité.</p>"
            return ("".join(f"<p class=miss>{html.escape(n)}</p>" for n in self.trace_notes(cid) if "Citation" in n)
                    + "".join(f'<div class="p cited"><a href="#P{i}" onclick="show(\'contract\',{i})"><b>P{i}</b></a> '
                              f"{html.escape(d.get(i, '[passage absent du contrat]'))}</div>" for i in sorted(cited)))
        if view == "rule":
            st = statements(r.get("program", ""))
            if not st:
                return "<p class=miss>Trace manquante : programme non enregistré.</p>"
            used = set(r.get("used") or [])
            proof = r.get("proof") or []
            out = ["<h4>Preuve du moteur (verdict strict)</h4>"]
            out += ([f"<pre>{html.escape(chr(10).join(proof))}</pre>"] if proof else
                    ["<p class=miss>Preuve non enregistrée par le moteur pour ce verdict.</p>"])
            if r.get("note"):
                out.append(f"<p>Note du moteur : <code>{html.escape(r['note'])}</code></p>")
            out.append("<h4>Énoncés du programme (★ = utilisé par le verdict)</h4><table>")
            for sid, s in st.items():
                a = anchor_of(s)
                where = G.anchor_passages(a, [(i, d[i]) for i in shown if i in d]) if a else []
                out.append(f"<tr><td>{'★' if sid in used else ''}</td><td>{sid}</td><td><code>{html.escape(s)}</code></td>"
                           f"<td>{', '.join(f'P{p}' for p in where) or ('—' if a else 'sans citation')}</td></tr>")
            out.append("</table>")
            return "".join(out)
        return "<p>Vue inconnue.</p>"

    def route(self, question: str) -> str:
        """The typed question -> one of the views (keywords, French or English; no model)."""
        q = question.lower()
        if re.search(r"contrat|contract|entier|whole", q):
            return "contract"
        if re.search(r"cit|cite", q):
            return "cited"
        if re.search(r"reçu|recu|received|passages", q):
            return "shown"
        if re.search(r"règle|regle|rule|preuve|proof|conclusion|pourquoi|why", q):
            return "rule"
        return ""


# ---------------------------------------------------------------------------------------------------- page
CSS = """body{font-family:system-ui,sans-serif;max-width:1100px;margin:auto;padding:1em;line-height:1.4}
.p{padding:3px 6px;margin:2px 0;border-left:3px solid #ddd}.p.shown{border-left-color:#888}.p.cited{background:#fff3c4}
.tag{font-size:.75em;background:#e3e3e3;padding:0 4px}.tag2{font-size:.75em;background:#f3d36b;padding:0 4px}
.miss{color:#a33}fieldset{margin:.6em 0}label{display:block}.box{border:1px solid #ccc;padding:.8em;margin:.8em 0}
pre{white-space:pre-wrap;background:#f6f6f6;padding:.5em}td{vertical-align:top;padding:2px 6px}code{font-size:.9em}
.done{color:#286}.todo{color:#a60}nav a{margin-right:1em}"""
JS = """function show(v,p){fetch('/view?case='+encodeURIComponent(CASE)+'&v='+v).then(r=>r.text()).then(t=>{
document.getElementById('view').innerHTML=t; if(p!==undefined){var e=document.getElementById('P'+p); if(e) e.scrollIntoView();}});}
function ask(){var q=document.getElementById('q').value; fetch('/ask?case='+encodeURIComponent(CASE)+'&q='+encodeURIComponent(q))
.then(r=>r.text()).then(t=>{document.getElementById('view').innerHTML=t;});return false;}"""


def _radio(name: str, opts, cur: Optional[str], disabled: bool) -> str:
    return "".join(f'<label><input type=radio name="{name}" value="{v}"{" checked" if cur == v else ""}'
                   f'{" disabled" if disabled else ""}> {html.escape(t)}</label>' for v, t in opts)


def page_index(a: Audit, msg: str = "") -> str:
    done = sum(a.complete(c) for c, _ in a.order)
    items = "".join(f'<li><a href="/case?id={urllib.parse.quote(c)}">{i + 1:02d}. {html.escape(c)}</a> '
                    f'(strate {s}) <span class={"done" if a.complete(c) else "todo"}>'
                    f'{"complet" if a.complete(c) else ("Q1-Q3 faits" if "step1" in a.judgment(c) else "à faire")}</span></li>'
                    for i, (c, s) in enumerate(a.order))
    fz = a.state["frozen"]
    freeze = (f"<p class=done>Notation figée le {fz['at']}, empreinte {fz['judgments_sha']}.</p>" if fz else
              '<form method=post action="/freeze" onsubmit="return confirm(\'Figer la notation ? Plus aucune modification ne sera possible.\')">'
              f'<input type=hidden name=token value="{a.token}"><button {"disabled" if done < len(a.order) else ""}>Figer ma notation</button></form>')
    return (f"<!doctype html><meta charset=utf-8><title>Audit G-A</title><style>{CSS}</style>"
            f"<h2>Audit G-A : {done}/{len(a.order)} cas complets</h2>"
            f"<p>Rapport {html.escape(a.report_path.name)}, tirage graine {a.state['draw_seed']} "
            f"(strate A : réponses yes/no, strate U : réponses unknown). Fichier de notation : {html.escape(str(a.path))}.</p>"
            f"{'<p><b>' + html.escape(msg) + '</b></p>' if msg else ''}<ol style='list-style:none;padding:0'>{items}</ol>{freeze}")


def page_case(a: Audit, cid: str, msg: str = "") -> str:
    r, ref, s = a.rows[cid], a.refs[cid], a.stratum[cid]
    j, frozen = a.judgment(cid), bool(a.state["frozen"])
    hyp = a.labels[r["hyp_key"]]["hypothesis"]
    idx = [c for c, _ in a.order].index(cid)
    prev_ = a.order[idx - 1][0] if idx else None
    next_ = a.order[idx + 1][0] if idx + 1 < len(a.order) else None
    nav = (f'<nav><a href="/">← liste</a>' + (f'<a href="/case?id={urllib.parse.quote(prev_)}">précédent</a>' if prev_ else "")
           + (f'<a href="/case?id={urllib.parse.quote(next_)}">suivant</a>' if next_ else "") + "</nav>")
    s1 = j.get("step1", {}).get("answers", {})
    st = statements(r.get("program", ""))
    q3 = "".join(f'<fieldset><legend>Q3 · {sid} <code>{html.escape(st.get(sid, "[énoncé introuvable]"))}</code></legend>'
                 f'{_radio("q3_" + sid, Q3, s1.get("q3_" + sid), frozen)}</fieldset>' for sid in a.used(cid))
    if not a.used(cid):
        q3 = ("<p>Q3 : sans objet (aucun énoncé utilisé par un verdict yes/no).</p>" if s == "U" or r["verdict"] not in ("yes", "no")
              else "<p class=miss>Q3 : le moteur n'a pas enregistré les énoncés utilisés.</p>")
    q2 = (f'<fieldset><legend>Q2 · Les passages cités suffisent-ils à justifier le verdict ?</legend>'
          f'{_radio("q2", Q2, s1.get("q2"), frozen)}</fieldset>' if s == "A" else "<p>Q2 : sans objet (verdict unknown).</p>")
    q1_legend = ("Q1 · Le verdict est-il soutenu par le contrat entier ?" if s == "A"
                 else "Q1 · Le contrat entier laisse-t-il bien la question ouverte ?")
    step1 = (f'<form method=post action="/save" class=box><input type=hidden name=case value="{html.escape(cid)}">'
             f'<input type=hidden name=step value=step1><input type=hidden name=token value="{a.token}"><h3>Étape 1 : Q1 à Q3</h3>'
             f'<fieldset><legend>{q1_legend}</legend>{_radio("q1", Q1_A if s == "A" else Q1_U, s1.get("q1"), frozen)}</fieldset>'
             f'{q2}{q3}<label>Commentaire libre <textarea name=comment1 rows=2 style="width:100%"{" disabled" if frozen else ""}>'
             f'{html.escape(s1.get("comment1", ""))}</textarea></label>'
             + ('<label><input type=checkbox name=after_label value=yes> je corrige après avoir vu le label '
                '(la correction sera marquée)</label>' if "step1" in j and not frozen else "")
             + f'<button{" disabled" if frozen else ""}>Enregistrer Q1 à Q3</button>'
             f'{" <span class=done>enregistré le " + j["step1"]["at"] + "</span>" if "step1" in j else ""}</form>')
    if "step1" in j:
        s2 = j.get("step2", {}).get("answers", {})
        ev = ", ".join(f"P{e}" for e in ref["evidence"]) or "aucun"
        step2 = (f'<form method=post action="/save" class=box><input type=hidden name=case value="{html.escape(cid)}">'
                 f'<input type=hidden name=step value=step2><input type=hidden name=token value="{a.token}"><h3>Étape 2 : label ContractNLI révélé</h3>'
                 f'<p>Label : <b>{LABEL_FR[ref["gold"]]}</b> · passages de preuve annotés : {ev}</p>'
                 f'<fieldset><legend>Q4 · Es-tu d\'accord avec ce label ?</legend>{_radio("q4", Q4, s2.get("q4"), frozen)}</fieldset>'
                 f'<fieldset><legend>Q5 · Si GrandNexus se trompe, quelle cause ?</legend>{_radio("q5", Q5, s2.get("q5"), frozen)}</fieldset>'
                 f'<label>Commentaire libre <textarea name=comment2 rows=2 style="width:100%"{" disabled" if frozen else ""}>'
                 f'{html.escape(s2.get("comment2", ""))}</textarea></label>'
                 f'<button{" disabled" if frozen else ""}>Enregistrer Q4 et Q5</button>'
                 f'{" <span class=done>enregistré le " + j["step2"]["at"] + "</span>" if "step2" in j else ""}</form>')
    else:
        step2 = "<div class=box><h3>Étape 2</h3><p>Le label ContractNLI s'affichera après l'enregistrement de Q1 à Q3.</p></div>"
    notes = "".join(f"<p class=miss>{html.escape(n)}</p>" for n in a.trace_notes(cid))
    return (f"<!doctype html><meta charset=utf-8><title>Audit {html.escape(cid)}</title><style>{CSS}</style>"
            f"<script>var CASE={json.dumps(cid)};{JS}</script>{nav}"
            f"<h2>Cas {idx + 1}/{len(a.order)} · {html.escape(cid)} · strate {s}</h2>"
            f"{'<p><b>' + html.escape(msg) + '</b></p>' if msg else ''}"
            f"<p><b>Hypothèse</b> (anglais d'origine) : {html.escape(hyp)}</p>"
            f"<p><b>Verdict de GrandNexus</b> : {VERDICT_FR.get(r['verdict'], r['verdict'])}</p>{notes}"
            f"<div class=box><b>Demander à GrandNexus</b> (traces du run d'origine, aucune nouvelle explication) :<br>"
            f"<button onclick=\"show('contract')\">Montre-moi le contrat entier</button> "
            f"<button onclick=\"show('shown')\">Quels passages as-tu reçus ?</button> "
            f"<button onclick=\"show('cited')\">Lesquels as-tu cités ?</button> "
            f"<button onclick=\"show('rule')\">Quelle règle as-tu utilisée ?</button>"
            f"<form onsubmit='return ask()'><input id=q style='width:70%' placeholder='ou tape ta question'> <button>Demander</button></form>"
            f"<div id=view></div></div>{step1}{step2}{nav}")


class Handler(BaseHTTPRequestHandler):
    audit: Audit = None                         # set by serve()

    def log_message(self, *a) -> None:          # quiet terminal
        pass

    def _send(self, body: str, code: int = 200, ctype: str = "text/html; charset=utf-8") -> None:
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _redirect(self, to: str) -> None:
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()

    def do_GET(self) -> None:
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        a = self.audit
        if u.path == "/":
            return self._send(page_index(a, q.get("msg", "")))
        cid = q.get("case") or q.get("id")
        if cid not in a.stratum:
            return self._send("<p>Cas inconnu. <a href='/'>Liste</a></p>", 404)
        if u.path == "/case":
            return self._send(page_case(a, cid, q.get("msg", "")))
        if u.path == "/view":
            return self._send(a.answer(cid, q.get("v", "")))
        if u.path == "/ask":
            v = a.route(q.get("q", ""))
            return self._send(a.answer(cid, v) if v else
                              "<p>Je ne peux répondre qu'à partir des traces : contrat entier, passages reçus, "
                              "passages cités, règle utilisée. La discussion libre viendra après le figeage.</p>")
        self._send("not found", 404)

    def do_POST(self) -> None:
        n = int(self.headers.get("Content-Length", 0) or 0)
        form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True).items()}
        a = self.audit
        origin = self.headers.get("Origin")
        if form.pop("token", "") != a.token or (origin and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin)):
            return self._send("refusé : requête qui ne vient pas de la page d'audit", 403)
        if self.path == "/freeze":
            ok, msg = a.freeze()
            return self._redirect("/?msg=" + urllib.parse.quote(msg))
        if self.path == "/save":
            cid, step = form.pop("case", ""), form.pop("step", "")
            if cid not in a.stratum or step not in ("step1", "step2"):
                return self._send("bad request", 400)
            ok, msg = a.save_step(cid, step, form)
            return self._redirect(f"/case?id={urllib.parse.quote(cid)}&msg={urllib.parse.quote(msg)}")
        self._send("not found", 404)


def serve(audit: Audit, port: int = 8765) -> ThreadingHTTPServer:
    Handler.audit = audit
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", required=True, help="the bench report (tests_lab/resultats/contract/contract_GA_gn_<sha>_<time>.json)")
    ap.add_argument("--raw", default=None, help="raw outputs file (default: the report's raw_path)")
    ap.add_argument("--data", default=None, help="ContractNLI zip or folder (default tests_lab/data/)")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args(argv)
    audit = Audit(a.report, a.raw, G.load_cnli(a.data) if a.data else None)
    srv = serve(audit, a.port)
    done = sum(audit.complete(c) for c, _ in audit.order)
    print(f"Audit G-A : {done}/{len(audit.order)} cas complets. Ouvre http://127.0.0.1:{a.port} dans ton navigateur "
          f"(Ctrl+C pour arrêter ; relance la même commande pour reprendre). Notation : {audit.path}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Arrêté. Tout ce qui a été enregistré est conservé.")


if __name__ == "__main__":
    main()
