"""
The living memory as a core module (logbook 102, track L): boot(profile="living") gives gn.tell / gn.ask.

    gn = boot(profile="living")                  # reader "grammar": the premise extractor, 0 API call
    gn.tell("Bob is a chess player.")            # a text read into the structured memory (one session until new_session)
    gn.new_session()                             # the next session (time: a later residence supersedes the earlier one)
    gn.ask("Is Bob a chess player?")             # -> "yes" / "no" / "unknown" / "contradictory" (strict)
    gn.save("memory.json"); gn.load("memory.json")

Readers (the memories and their logic are the bench's, moved unchanged to grandnexus/memory/living.py):
  grammar     each told text is read by the premise extractor; the lab memory (Structured, logbook 79-80) answers
              through the 2025 graph engine (chains) and the repaired episodic memory ("live", succession)
  translator  each told text is read by the anchored translator with the shared lexicon (ontology v2 by default) into
              Memory (logbook 82-101); a canonical question goes through the template, any other question through the
              translator's question line (question note 2, no substitution check: logbook 101)
Pipelines of ask (grammar reader), all on what was told through the same interface (logbook 102's controls):
  structured      the system: the memory above
  concat          every text told so far plus the question, read at once by the grammar pathway (logbook 79-80)
  latest          concat keeping, for each person, only the latest text that gives a residence (logbook 76)
  always_unknown  the floor
Persistence: save() writes a journal (sessions, told texts, and with the translator the programs it wrote); load()
replays it into an empty memory without any call.
Provenance (logbook 130): ask(question, detail=True) on the structured pipeline also returns "support": the told
sentences (with the translator, the anchored quotes) and their sessions behind the statements the reference engine
actually used; a former residence cites the old residence and the residence that superseded it. Sources are rebuilt
by load() from the journal, so a reloaded memory cites the same sentences and sessions.
Open questions (logbook 135, grammar reader, canonical wording): "Where does X live?", "Where did X live before?",
"Who lives in C?", "What is X?", "Who is q?". ask() returns the list of what the strict engine settles (["lyon"],
["chess_player", "not calm"]; [] = I don't know), never a claim that nothing else holds; detail=True adds "answers",
each element with its own support.
"""
from __future__ import annotations

import json
import pathlib
import re
from typing import Any, Dict, List, Optional

from grandnexus.memory.living import (ATOM, QUESTION_TEXT, READ_QUERY, Memory, Structured, goal_of, goal_of_program,
                                      lexicon_block, question_block, template_fits, unknown_reason, verdict, verdict_note,
                                      verdict_support)

PIPELINES = ("structured", "concat", "latest", "always_unknown")
# Logbook 135 (track Q): open questions, canonical wording, grammar reader. An answer is a list (empty: "I don't know").
OPEN_TEMPLATES = (("where_now", r"Where does (\w+) live\?$"), ("where_before", r"Where did (\w+) live before\?$"),
                  ("who_lives", r"Who lives in (\w+)\?$"), ("what_is", r"What is (\w+)\?$"),
                  ("who_is", r"Who is (?:an? )?([\w ]+)\?$"))


def open_kind(question: str):
    """(kind, argument) of an open question in canonical wording, or None."""
    import re
    for kind, pat in OPEN_TEMPLATES:
        m = re.match(pat, question.strip())
        if m:
            return kind, m.group(1)
    return None
READERS = ("grammar", "translator")
def _stmt(line: str) -> str:
    """Logbook 154: the statement of a program line, without its anchor and spaces ("not lives_in(ann,lyon)")."""
    st = line.split(" @ ")[0].strip().rstrip(".").strip()
    if not st or st.startswith(("?", "%")):
        return ""
    m = re.match(r"not\s+(.*)$", st)
    return "not " + re.sub(r"\s+", "", m.group(1)) if m else re.sub(r"\s+", "", st)


def _denial(statement: str) -> str:
    return statement[4:] if statement.startswith("not ") else "not " + statement


def _whole(journal: list) -> set:
    """Journal positions retracted whole: told texts, and since logbook 354 the partial retractions (4 fields) of a
    correction that was itself retracted."""
    return {j for e in journal if e[0] == "retract" and len(e) < 4 for j in e[2]}


# Logbook 154 (sandbox): a word cue for a retroactive denial ("Ann never lived in Lyon"); "no longer" is not one.
RETRO = re.compile(r"\b(never|not ever)\b", re.IGNORECASE)


def read_question(tr, question: str, block: str) -> dict:
    """The translator reads a question asked alone (logbook 91; moved from tools/living_questions.py, unchanged). Its
    program is the question line; anything else it writes is ignored. One more round when no valid question line came
    back."""
    import grandnexus.llm_interface.translator_v5 as T
    from grandnexus.nexus_logic import parse
    user = block + T._user(QUESTION_TEXT, question)
    program = T.extract_program(tr._call(T.SYSTEM_TRANSLATE, user, "question"))
    prog, rounds = parse(program), 0
    if not prog.questions and tr.corrective_rounds > 0:
        rounds = 1
        msg = (user + "\n\nYOUR PROGRAM:\n```nx\n" + program.strip() + "\n```\n\nThe checker found no valid question line"
               + (":\n" + "\n".join(str(r) for r in prog.rejections) if prog.rejections else ".")
               + "\n\nReturn the program again in the same format: exactly one line starting with \"?\" and ending with "
                 "\".\", and nothing else.")
        program = T.extract_program(tr._call(T.SYSTEM_TRANSLATE, msg, "correct"))
    return {"program": program, "rounds": rounds}


class LivingMemory:
    """tell / ask over the structured memory of the living bench. Registered in NexusCore as "living_memory"."""

    def __init__(self, extractor=None, reasoner=None, translator=None, reader: str = "grammar", ontology: int = 3,
                 question_note: int = 2, repair: int = 1) -> None:
        """repair 1 (logbook 120, default): ontology 3, the template only for names the memory can know
        (template_fits), retrieval by reach. repair 0 with ontology 2: the living memory of logbook 102-119.
        repair 2 with ontology 4 (logbook 176, sandbox, opt-in): told former residences (lived_in) and person names
        resolved across their variants (Memory former / names). Ontology 5 (logbook 178): the same, where a childhood
        city alone is not a former residence."""
        if reader not in READERS:
            raise ValueError(f"unknown reader {reader!r} ({', '.join(READERS)})")
        if reader == "translator" and translator is None:
            raise ValueError("reader 'translator' needs a translator_v5.Translator (an API key, or an injected one)")
        if extractor is None:
            from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
            extractor = PremiseExtractor()
        self.extractor, self.reasoner, self.translator = extractor, reasoner, translator
        self.reader, self.ontology, self.question_note, self.repair = reader, ontology, question_note, repair
        self.corrections = False                # logbook 154: retroactive corrections on the LLM reader (sandbox, opt-in)
        self.revision = False                   # logbook 189: hypotheses revised by epoch (sandbox, opt-in)
        self.grammar_reach = False              # logbook 197: grammar reader retrieves by reach (opt-in, default undecided)
        self.path_conjectures = False           # logbook 221: opt-in flag read by path_mining.path_conjecture (prototype)
        self.premise_selection = False          # logbook 236-237: closed category questions select their premises by
        self.premise_budget = None              # signed connections + consistency registry (experimental, opt-in)
        self.premise_rebuild = "per_write"      # logbook 254 (step 3): "grouped" checks a rebuilt index once (opt-in)
        self.reset()

    # ---- state
    def reset(self) -> None:
        self._lab = None                        # grammar reader: Structured, built on first use (logbook 106)
        self._mem = None                        # translator reader: Memory, built on first use (logbook 106)
        self.session = -1
        self.texts: List[tuple] = []            # (session, text, subjects whose residence it gives): concat / latest
        self.journal: List[list] = []           # what save() writes and load() replays
        self.sources: List[dict] = []           # logbook 130: each told text: journal position, session, text
        self.failed_readings = 0
        self.pending_correction = None          # logbook 154: a retroactive correction waiting for the person's choice
        self.last_correction = None
        self.incomplete = None                  # logbook 259 (E4): set when a replay or a restore failed (see _write)

    # The memories import the 2025 graph engine (networkx, numpy): about 1 s on Windows, so they are built on first use
    # rather than at boot (logbook 105-106); their logic is unchanged.
    @property
    def lab(self) -> Structured:
        if self._lab is None:
            self._lab = Structured()
        self._lab.reach = self.grammar_reach      # logbook 197: the option applies from the next question on
        self._lab.rebuild = self.premise_rebuild  # logbook 254
        return self._lab

    @property
    def mem(self) -> Memory:
        if self._mem is None:
            self._mem = Memory(reach=self.repair >= 1, former=self.repair >= 2, names=self.repair >= 2)
        self._mem.selection, self._mem.budget = self.premise_selection, self.premise_budget    # logbook 237
        self._mem.rebuild = self.premise_rebuild                                               # logbook 254
        return self._mem

    def new_session(self) -> int:
        self.session += 1
        self.lab.new_session()
        self.mem.new_session()
        self.journal.append(["session"])
        return self.session

    # ---- tell
    def tell(self, text: str, session: Optional[int] = None) -> int:
        """Read a text into the memory, at the given session (sessions are opened up to it) or the current one (the
        first is opened if none is). Returns the number of statements stored (0 for a failed reading)."""
        self._refuse_if_incomplete("tell")
        while self.session < (session if session is not None else max(0, self.session)):
            self.new_session()
        if self.reader == "grammar":
            return self._write(lambda: self._tell_grammar(text))
        try:
            out = self.translator.translate(text, READ_QUERY, lexicon_block(self.mem, True, self.ontology))
        except Exception:  # noqa: BLE001  (an API error that outlived the retries): an empty reading, as in the benches
            self.failed_readings += 1
            self.journal.append(["failed", text])
            self.texts.append((self.session, text, ()))
            return 0
        return self._write(lambda: self._store_read(text, out))

    def _store_read(self, text: str, out: dict) -> int:
        if self.corrections and RETRO.search(text):          # logbook 154: "never ..." denies what was told before
            fix = self._retro_correction(text, out["program"], out["parsed"])
            if fix is not None:
                return fix
        return self._store_program(text, out["program"], out["parsed"])

    # ---- logbook 259 (E4): a write is a transaction
    def _write(self, store):
        """Run one write (store premises, provenance, texts, journal). The journal is append-only during a write (a
        correction's replay rebuilds a new list whose head is the old one), so the state before is the old list's head:
        no copy on the ordinary path. On any exception the journal held before is replayed (store, index, sources, texts
        and journal restored completely; a cost paid on that path only) and the exception re-raised; if the restore
        itself fails, the memory is flagged incomplete (ask answers unknown, save and tell refuse) until a load."""
        j0, n0 = self.journal, len(self.journal)
        try:
            return store()
        except BaseException:
            try:
                self._replay(j0[:n0])
            except BaseException:  # noqa: BLE001  (the original exception is re-raised below)
                self.incomplete = {"reason": "restore_failed", "journal": j0[:n0]}
            raise

    def _refuse_if_incomplete(self, op: str) -> None:
        if self.incomplete:
            raise RuntimeError(f"{op}: the living memory is incomplete ({self.incomplete['reason']}): load a saved memory")

    # ---- retroactive correction on the LLM reader (logbook 154, sandbox)
    def _told_lines(self) -> list:
        """(journal position, session, text, [statement lines]) of every told program not retracted."""
        from grandnexus.nexus_logic import parse
        part = self.retracted_statements()
        done = _whole(self.journal)
        ses, out = -1, []
        for j, e in enumerate(self.journal):
            if e[0] == "session":
                ses += 1
            elif e[0] == "program" and j not in done:
                lines = [_stmt(l) for l in e[2].splitlines() if _stmt(l)]
                out.append((j, ses, e[1], [l for l in lines if l not in part.get(j, [])]))
        return out

    def _retro_correction(self, text: str, program: str, prog):
        """A sentence with a retroactive cue ("never", "not ever") read as negated facts: each negated fact names the
        told statement it denies. Exactly one told text holding that statement: that statement alone is retracted
        (the rest of the text stays; the journal keeps the text and records the retraction; rebuilt by replay), then
        the correction is stored; returns the number of statements stored. Several told texts hold it (ambiguous):
        nothing changes, the candidates wait in `pending_correction` for the person's choice (resolve_correction);
        returns 0. No target told: None (the sentence is stored as an ordinary negation)."""
        denied = [_stmt(str(lit.atom)) for lit, _sid, k in prog.facts if lit.neg and not k]
        if not denied:
            return None
        told = self._told_lines()
        cands = [(j, ses, t, lines) for j, ses, t, lines in told if any(d in lines for d in denied)]
        if not cands:
            return None
        if len(cands) == 1:                       # one told text holds it: retract that statement only
            j, ses, t, lines = cands[0]
            gone = [l for l in lines if l in denied]
            self._replay(self.journal + [["retract", text, [j], gone]])
            self.last_correction = {"text": text, "retracted": [{"session": ses, "sentence": t, "statements": gone}]}
            return self._store_program(text, program, prog)
        self.pending_correction = {"text": text, "program": program, "denied": denied,
                                   "candidates": [{"journal": j, "session": ses, "sentence": t, "statements": lines}
                                                  for j, ses, t, lines in cands]}
        return 0

    def resolve_correction(self, choice: Optional[int]) -> int:
        """The person's answer to a pending correction: the index of the candidate to retract (then the correction is
        stored), or None to cancel (nothing changes). Returns the number of statements stored."""
        from grandnexus.nexus_logic import parse
        pc, self.pending_correction = self.pending_correction, None
        if pc is None or choice is None:
            return 0
        self._refuse_if_incomplete("resolve_correction")
        c = pc["candidates"][choice]
        gone = [l for l in c["statements"] if l in pc["denied"]]

        def store():
            self._replay(self.journal + [["retract", pc["text"], [c["journal"]], gone]])
            self.last_correction = {"text": pc["text"], "retracted": [{"session": c["session"], "sentence": c["sentence"], "statements": gone}]}
            anchor = getattr(self.translator, "require_anchor", True)
            return self._store_program(pc["text"], pc["program"], parse(pc["program"], source_text=pc["text"], require_anchor=anchor))
        return self._write(store)

    def _source(self, text: str) -> int:
        """Record the told text about to be journaled; returns its source id (logbook 130)."""
        self.sources.append({"journal": len(self.journal), "session": self.session, "text": text})
        return len(self.sources) - 1

    def _tell_grammar(self, text: str) -> int:
        ex = self.extractor.extract(text)
        items = [("fact", a) for a in ex.facts] + [("univ", u["category"], u["clause"].obj, u["clause"]) for u in ex.universals]
        sid = self._source(text)
        for it in items:
            self.lab.add(it, src=(sid, None))
        lives = tuple(m.group(3) for m in (ATOM.match(it[1]) for it in items if it[0] == "fact")
                      if m and m.group(2) == "live" and not m.group(1))
        self.texts.append((self.session, text, lives))
        self.journal.append(["tell", text])
        return len(items)

    def _store_program(self, text: str, program: str, prog) -> int:
        self.mem.add_program(prog, source=self._source(text))
        self.texts.append((self.session, text, ()))
        self.journal.append(["program", text, program])
        return len(prog.facts) + len(prog.rules)

    # ---- ask
    def ask(self, question: str, pipeline: str = "structured", detail: bool = False):
        """Strict verdict of a question (yes / no / unknown / contradictory); detail=True: a dict with the verdict, the
        number of statements used and the goal, and on the structured pipeline the support (logbook 130): a list of
        {"session", "journal", "sentence"} in telling order, [] when the engine used nothing."""
        if pipeline not in PIPELINES:
            raise ValueError(f"unknown pipeline {pipeline!r} ({', '.join(PIPELINES)})")
        if self.incomplete:                                  # logbook 259 (E4): no verdict from an incomplete memory
            out = {"answer": "unknown", "facts": 0, "goal": None, "unknown_reason": "incomplete_memory", "support": []}
            return out if detail else out["answer"]
        if pipeline == "structured" and open_kind(question) is not None:
            out = self._ask_open_grammar(question) if self.reader == "grammar" else self._ask_open_translator(question)
            return out if detail else out["answer"]
        if pipeline == "always_unknown":
            out = {"answer": "unknown", "facts": 0, "goal": None}
        elif pipeline in ("concat", "latest"):
            out = self._ask_text(question, pipeline)
        elif self.reader == "grammar":
            out = self._ask_grammar(question)
            if detail and out["answer"] == "unknown":
                out["missing"] = self.missing(question)
                out["conjecture"] = self.conjecture(question)      # logbook 142: apart, never the answer
        else:
            out = self._ask_translator(question)
        return out if detail else out["answer"]

    def _ask_grammar(self, question: str) -> dict:
        goals = self.extractor.extract(question).goals
        return self._decide_grammar(goals[0] if goals else "", selection=self.premise_selection)

    def _decide_grammar(self, g0: str, selection: bool = False) -> dict:
        """The strict verdict of one goal atom on the lab memory, with its support (logbook 130); the body of
        _ask_grammar, unchanged, so that open questions (logbook 135) decide each candidate exactly as a yes/no question."""
        m = ATOM.match(g0)
        if not m:
            return {"answer": "unknown", "facts": 0, "goal": g0 or None}
        _neg, rel, a, b = m.groups()
        stats = None
        if rel == "live":
            evs = self.lab.live_events(g0)                       # one retrieval, as live_episodic
            items = [("fact", e.content) for e in evs]
            expl = [self.lab.event_items(e) for e in evs]
        elif selection and rel == "is":                          # logbook 237: premise selection (opt-in; closed
            idx, stats = self.lab.select_idx(a, b, self.premise_budget)    # questions only, open ones never pass it)
            items = [self.lab.items[i] for i in idx]
            expl = [[i] for i in idx]
        else:
            idx = self.lab.path_graph_idx(a, b)
            items = [self.lab.items[i] for i in idx]
            expl = [[i] for i in idx]
        if stats is not None:                                    # logbook 249 (S0): same answer, with the engine's note
            ans, note = verdict_note(items, g0)
        else:
            ans = verdict(items, g0)
        _ans, used = verdict_support(items, g0)
        srcs = [self.lab.src[i] for k in used for i in expl[k]]
        out = {"answer": ans, "facts": len(items), "goal": g0, "support": self._support(srcs),
               "support_complete": all(expl[k] for k in used) and _ans == ans}
        if stats is not None:
            out["selection"] = stats
            if unknown_reason(ans, note):
                out["unknown_reason"] = "resource_limit"             # logbook 249 (S0): not a logical unknown
            out["support_items"] = sorted({i for k in used for i in expl[k]})    # logbook 238 (C3): exact premises
        return out

    # ---- open questions (logbook 135, track Q): grammar reader, canonical wording
    def _decide_items(self, items: list, expl: list, g0: str) -> dict:
        """Strict verdict of g0 on the given items (no retrieval), with the support of the statements the engine used."""
        ans = verdict(items, g0)
        _ans, used = verdict_support(items, g0)
        srcs = [self.lab.src[i] for k in used for i in expl[k]]
        return {"answer": ans, "support": self._support(srcs), "support_complete": all(expl[k] for k in used) and _ans == ans}

    def _residence(self, person: str) -> tuple:
        """(current told value or None, former values, items, explanations) of one person, read from the stored
        residence events (told and derived), never through a retrieval: an open question changes no activation, so the
        yes/no verdicts that follow are the same as without it (criterion O4)."""
        evs = [e for e in self.lab.epi.events.values()
               if (e.metadata or {}).get("relation") == "live" and (e.metadata or {}).get("subject") == person]
        told = [e for e in evs if not e.metadata.get("derived")]
        cur = [e for e in told if not e.metadata.get("superseded_by")]
        neg = [e for e in evs if e.metadata.get("derived") and not e.metadata.get("superseded_by")]
        live = cur[-1:] + neg
        items = [("fact", e.content) for e in live]
        expl = [self.lab.event_items(e) for e in live]
        former = list(dict.fromkeys(e.metadata["value"] for e in neg if not cur or e.metadata["value"] != cur[-1].metadata["value"]))
        return (cur[-1].metadata["value"] if cur else None), former, items, expl

    @staticmethod
    def _city_word(value: str, support: list) -> str:
        """A residence value (in_tour) or a person (jame) -> the word as the told sentences write it (tours, james),
        lowercase."""
        v = value[3:] if value.startswith("in_") else value
        for u in support:
            for t in re.findall(r"\w+", u["sentence"]):
                if t.lower().startswith(v) and len(t) - len(v) <= 2:
                    return t.lower()
        return v

    def _people(self) -> list:
        """Every individual a told fact is about (is / live facts), in order of first mention."""
        out = []
        for it in self.lab.items:
            m = ATOM.match(it[1]) if it[0] == "fact" else None
            if m and m.group(3) not in out:
                out.append(m.group(3))
        return out

    def _reachable(self, a: str) -> list:
        """The names reachable from a through the stored links, at most 3 links (the depth of path_graph_idx)."""
        seen, frontier = [a], [a]
        for _ in range(3):
            nxt = []
            for x in frontier:
                for y, _i in self.lab.adj.get(x, []):
                    if y not in seen:
                        seen.append(y)
                        nxt.append(y)
            frontier = nxt
        return seen[1:]

    # ---- the missing statement (logbook 139, track B): grammar reader, "is" questions that come out unknown
    MISSING_CAP = 5                               # requests per case (logbook 140, fixed before the measurement)

    @staticmethod
    def _words(n: str) -> str:
        return n.replace("_", " ")

    def _upstream(self, q: str, people: set) -> dict:
        """name -> number of links from it to q, for every name with a path to q (at most 3 links), people left out."""
        rev = {}
        for a, outs in self.lab.adj.items():
            for b, _i in outs:
                rev.setdefault(b, []).append(a)
        dist, frontier = {q: 0}, [q]
        for d in range(1, 4):
            nxt = []
            for x in frontier:
                for y in rev.get(x, []):
                    if y not in dist and y not in people:
                        dist[y] = d
                        nxt.append(y)
            frontier = nxt
        return dist

    def _missing_candidates(self, goal: str) -> list:
        """The one-statement completions of an "is" goal, before verification: (kind, names, sentences, question, order).
        (F) "X is a u" for every name u with a path to the quality asked; (L) "Every a is b" from a name X reaches to the
        quality asked (both polarities) or to a name with a path to it. Never the question itself or its negation."""
        m = ATOM.match(goal)
        if not m or m.group(2) != "is":
            return []
        _neg, _rel, p, q = m.groups()
        people = set(self._people())
        up = self._upstream(q, people)
        told = {(a, b) for a, outs in self.lab.adj.items() for b, _i in outs}
        P = p.capitalize()
        out = []
        for u, d in up.items():                   # the completed chain must be retrievable: at most 3 links
            if u == q or (p, u) in told or 1 + d > 3:
                continue
            w = self._words(u)
            out.append(("fact", (p, u), [f"{P} is {'an' if w[0] in 'aeiou' else 'a'} {w}."],
                        f"Is {P} {'an' if w[0] in 'aeiou' else 'a'} {w}?", (0, d, u)))
        dist_p, frontier = {p: 0}, [p]
        for k in range(1, 3):
            nxt = []
            for x in frontier:
                for y, _i in self.lab.adj.get(x, []):
                    if y not in dist_p:
                        dist_p[y] = k
                        nxt.append(y)
            frontier = nxt
        reach = [x for x in dist_p if x not in people and x != q]
        for a in reach:
            for b, d in up.items():
                if a == b or (a, b) in told or dist_p[a] + 1 + d > 3:
                    continue
                wa, wb = self._words(a), self._words(b)
                if b == q:
                    sents = [f"Every {wa} is {wb}.", f"No {wa} is {wb}."]
                    qtext = f"Is every {wa} {wb}, or is no {wa} {wb}?"
                else:
                    sents = [f"Every {wa} is {'an' if wb[0] in 'aeiou' else 'a'} {wb}."]
                    qtext = f"Is every {wa} {'an' if wb[0] in 'aeiou' else 'a'} {wb}?"
                out.append(("link", (a, b), sents, qtext, (1, dist_p[a] + d, a + " " + b)))
        out.sort(key=lambda c: c[4])
        return out

    def _items_of(self, sentence: str) -> list:
        ex = self.extractor.extract(sentence)
        return [("fact", a) for a in ex.facts] + [("univ", u["category"], u["clause"].obj, u["clause"]) for u in ex.universals]

    def _regularity_breaks(self, kind: str, names: tuple) -> int:
        """Sandbox ranking (logbook 140): how many regularities of the memory's own statements a request would break,
        read from what is told at the time of asking (no world knowledge):
          r1  people are told names that are told of people ("X is a u": u is the object of some told person fact);
          r2  a general statement starts from a name that some told general statement or person fact uses as a
              kind (a name that is only ever a conclusion, a quality, never starts one);
          r3  a name that already leads to another kind leads to only one ("Every a is a b" when a already has a link
              to a name that has links of its own)."""
        people = set(self._people())
        person_objs = {b for a, outs in self.lab.adj.items() if a in people for b, _i in outs}
        sources = {a for a, outs in self.lab.adj.items() if a not in people and outs}
        kinds = person_objs | sources
        if kind == "fact":
            return int(names[1] not in person_objs)
        a, b = names
        breaks = int(a not in kinds)
        if b in sources:                                  # a link to a kind (not to a quality)
            breaks += int(any(y in sources for y, _i in self.lab.adj.get(a, [])))
        return breaks

    def missing(self, question: str, cap: Optional[int] = None, order: str = "chain") -> list:
        """Requests for an "is" question that the strict engine leaves unknown: each one statement that, added alone to
        what was told, makes the engine decide it. Nothing is written into the memory. [] if the question is decided,
        not an "is" question, or no single statement would decide it."""
        goals = self.extractor.extract(question).goals
        g0 = goals[0] if goals else ""
        if self.reader != "grammar" or not ATOM.match(g0) or self._decide_grammar(g0)["answer"] != "unknown":
            return []
        base = list(self.lab.items)
        cands = self._missing_candidates(g0)
        if order == "regular":                            # sandbox (logbook 140): fewest regularity breaks first
            cands = sorted(cands, key=lambda c: (self._regularity_breaks(c[0], c[1]), c[4]))
        limit = self.MISSING_CAP if cap is None else cap
        out = []
        for kind, names, sents, qtext, _o in cands:
            if len(out) >= limit:                 # checked first: a cap of 0 returns nothing (PR 27 review)
                break
            if any(verdict(base + self._items_of(s), g0) in ("yes", "no") for s in sents):
                out.append({"kind": kind, "names": list(names), "statements": sents, "question": qtext})
        return out

    # ---- hypotheses (logbook 142, track H): induced from told cases, kept apart from the strict channel
    HYP_T = 0.3                                   # Wilson lower bound threshold (logbook 144, set on the debug seeds 5 and 11)

    def cases(self) -> dict:
        """person -> (kinds told with an article, {quality: polarity}) from the told statements (grammar reader)."""
        kinds_named = set()
        for src in self.sources:
            for m in re.finditer(r"\bis (?:not )?an? ([a-z][a-z ]*?)[.?]", src["text"]):
                kinds_named.add(m.group(1).replace(" ", "_"))
        out: dict = {}
        for it in self.lab.items:
            m = ATOM.match(it[1]) if it[0] == "fact" else None
            if not m or m.group(2) != "is":
                continue
            neg, _rel, p, x = m.groups()
            kinds, quals = out.setdefault(p, (set(), {}))
            if x in kinds_named:
                if not neg:
                    kinds.add(x)
            else:
                quals[x] = not neg
        return out

    def _ordered_qualities(self, cases: dict) -> list:
        """[(person, quality, polarity)] in the order the qualities were told (grammar reader; logbook 189)."""
        out = []
        for it in self.lab.items:
            m = ATOM.match(it[1]) if it[0] == "fact" else None
            if not m or m.group(2) != "is":
                continue
            neg, _rel, p, x = m.groups()
            if p in cases and x in cases[p][1] and x not in cases[p][0]:
                out.append((p, x, not neg))
        return out

    def hypotheses(self, threshold: Optional[float] = None) -> list:
        """The general statements the told cases suggest, never told and never used by the strict engine, each with its
        support, its counter-examples, and the people behind them (logbook 142)."""
        from grandnexus.memory.induction import induce, induce_revising
        t = self.HYP_T if threshold is None else threshold
        cases = self.cases()
        if self.revision:                         # logbook 189 (opt-in): 3 contradictions in a row revise, history kept
            hs = induce_revising({p: k for p, (k, _q) in cases.items()}, self._ordered_qualities(cases), t)
        else:
            hs = induce(cases, t)
        for h in hs:                              # logbook 147: a regularity the user already stated is marked, with its source
            idx = [i for i, it in enumerate(self.lab.items) if it[0] == "univ" and it[3].kind == "is" and it[1] == h["kind"]
                   and it[2] == h["quality"] and bool(it[3].negated) != bool(h["polarity"])]
            h["stated"] = self._support([self.lab.src[i] for i in idx]) if idx else []
        return hs

    def conjecture(self, question: str, threshold: Optional[float] = None) -> Optional[dict]:
        """For an "is" question the strict engine leaves unknown: {"answer": "yes"/"no", "hypotheses": [...]}, or None."""
        from grandnexus.memory.induction import conjecture
        goals = self.extractor.extract(question).goals
        m = ATOM.match(goals[0]) if goals else None
        if self.reader != "grammar" or not m or m.group(2) != "is":
            return None
        p, a = m.group(3), m.group(4)
        kinds = self.cases().get(p, (set(), {}))[0]
        pol, used = conjecture(self.hypotheses(threshold), kinds, a)
        if pol is None:
            return None
        return {"answer": "yes" if pol else "no",
                "hypotheses": [("Every " if h["polarity"] else "No ") + h["kind"].replace("_", " ") + " is " + a.replace("_", " ")
                               + f" (support {h['support']}, counter {h['counter']})" for h in used]}

    def _ask_open_grammar(self, question: str) -> dict:
        """An open question -> every element the strict engine settles, each with its support. The memory is an open
        world: the answer is what is known, never a claim that nothing else holds. Elements: {"value", "polarity"
        ("yes" for "is / lives there", "no" for "is not / no longer lives there"), "support", "support_complete"}."""
        kind, arg = open_kind(question)
        x = arg.lower().replace(" ", "_")
        if kind == "who_lives":                   # the city as the reader names it (the extractor writes in_tour for Tours)
            g = ATOM.match((self.extractor.extract(f"Does Somebody live in {arg}?").goals or [""])[0])
            x = g.group(4)[3:] if g and g.group(4).startswith("in_") else x
        elif kind == "who_is":                    # the quality as the reader names it
            g = ATOM.match((self.extractor.extract(f"Is Somebody {arg}?").goals or [""])[0])
            x = g.group(4) if g else x
        else:                                     # the person as the reader names it (jame for James: Graphify, PR 25)
            g = ATOM.match((self.extractor.extract(f"Is {arg} calm?").goals or [""])[0])
            x = g.group(3) if g else x
        elems = []
        if kind in ("where_now", "where_before", "who_lives"):
            people = [x] if kind != "who_lives" else self._people()
            for p in people:
                cur, former, items, expl = self._residence(p)
                if kind == "where_before":
                    cands = [(p, v, "no") for v in former]
                elif cur is not None and (kind == "where_now" or cur == f"in_{x}"):
                    cands = [(p, cur, "yes")]
                else:
                    cands = []
                for person, v, pol in cands:
                    d = self._decide_items(items, expl, f"live({person},{v})")
                    if d["answer"] == pol:
                        elems.append({"value": self._city_word(person if kind == "who_lives" else v, d["support"]),
                                      "polarity": pol, "support": d["support"], "support_complete": d["support_complete"]})
        else:
            pairs = [(x, c) for c in self._reachable(x)] if kind == "what_is" else [(p, x) for p in self._people()]
            for p, c in pairs:
                d = self._decide_grammar(f"is({p},{c})")
                if d["answer"] in ("yes", "no"):
                    elems.append({"value": c if kind == "what_is" else self._city_word(p, d["support"]), "polarity": d["answer"], "support": d["support"],
                                  "support_complete": d["support_complete"]})
        elems.sort(key=lambda e: (e["polarity"] != "yes", e["value"]))
        answer = [e["value"] if e["polarity"] == "yes" or kind == "where_before" else "not " + e["value"] for e in elems]
        return {"answer": answer, "open": kind, "answers": elems, "facts": sum(len(e["support"]) for e in elems)}

    def _ask_open_translator(self, question: str) -> dict:
        """Logbook 151: an open question in canonical wording on the LLM reader, 0 call. Residence (where_now,
        where_before) is read from the memory's own residence events (succession, logbook 77), each element decided by
        the strict engine on its statements and cited with its sources; the other kinds are not handled: the answer is
        "I don't know" ([]), flagged "unhandled"."""
        from grandnexus.memory.living import explain_event
        from grandnexus.nexus_logic import decide, parse
        kind, arg = open_kind(question)
        if kind not in ("where_now", "where_before"):
            return {"answer": [], "open": kind, "answers": [], "facts": 0, "unhandled": True}
        person = arg.lower()
        if self.mem.names:                                   # logbook 176: the person as stored, or not decided
            person, amb = self.mem.resolve(person)
            if amb:
                return {"answer": [], "open": kind, "answers": [], "facts": 0, "ambiguous": amb}
        evs = [e for e in self.mem.epi.events.values()
               if (e.metadata or {}).get("relation") == "lives_in" and (e.metadata or {}).get("subject") == person]
        cur = [e for e in evs if not e.metadata.get("derived") and not e.metadata.get("superseded_by")][-1:]
        if kind == "where_now":
            cands = [(e, e.metadata["value"], "yes", [e.metadata.get("src")]) for e in cur]
        else:
            now = cur[0].metadata["value"] if cur else None
            neg = [e for e in evs if e.metadata.get("derived") and not e.metadata.get("superseded_by")
                   and e.metadata["value"] != now]
            cands = [(e, e.metadata["value"], "no", explain_event(self.mem.epi, e, "src")) for e in neg]
        elems, seen = [], set()
        for e, v, pol, srcs in cands:
            if v in seen:
                continue
            verdict_ = decide(parse(f"{e.content}.\n? lives_in({person}, {v}).", require_anchor=False), use_knowledge=False)
            if verdict_.answer == pol:                       # the strict engine settles it from that statement alone
                seen.add(v)
                sup = self._support([x for x in srcs if x is not None])
                elems.append({"value": v, "polarity": pol, "support": sup, "support_complete": bool(sup) and None not in srcs})
        elems.sort(key=lambda e: e["value"])
        return {"answer": [e["value"] for e in elems], "open": kind, "answers": elems,
                "facts": sum(len(e["support"]) for e in elems)}

    def _support(self, srcs: list) -> list:
        """Sources -> [{"session", "journal", "sentence"}], deduplicated, in telling order (logbook 130)."""
        out = {}
        for s in srcs:
            if s is None:
                continue
            sid, quote = s
            src = self.sources[sid]
            sentence = quote if quote else src["text"]
            pos = src["text"].find(quote) if quote else 0
            out[(src["journal"], pos if pos >= 0 else 0, sentence)] = {"session": src["session"], "journal": src["journal"],
                                                                     "sentence": sentence}
        return [out[k] for k in sorted(out)]

    def _support_of_lines(self, lines: list, goal: str, ans: str) -> tuple:
        """The engine's used statements among the lines given to it, explained down to their sources (logbook 130).
        parse numbers one sid per line, s1 for lines[0]."""
        used, answer = self._used_lines(lines, goal)
        expl = [self.mem.explain(l) for l in used]
        return self._support([s for e in expl for s in e]), all(expl) and answer == ans

    @staticmethod
    def _used_lines(lines: list, goal: str) -> tuple:
        """(the lines the engine used, its answer) for goal on the given lines (the body of _support_of_lines)."""
        from grandnexus.nexus_logic import decide, parse
        v = decide(parse("\n".join(lines + [f"? {goal}."]), require_anchor=False), use_knowledge=False)
        return [lines[int(sid[1:]) - 1] for sid in v.used if sid[1:].isdigit() and int(sid[1:]) <= len(lines)], v.answer

    def _ask_text(self, question: str, pipeline: str) -> dict:
        if self.reader != "grammar" or self.reasoner is None:
            raise ValueError("the concat and latest controls run on the grammar reader with a text reasoner")
        kept = self.texts
        if pipeline == "latest":
            last = {}
            for i, (_s, _t, lives) in enumerate(self.texts):
                for p in lives:
                    last[p] = i
            kept = [x for i, x in enumerate(self.texts) if not x[2] or any(last[p] == i for p in x[2])]
        ctx = [t for _s, t, _l in kept]
        r = self.reasoner.answer(" ".join(ctx + [question]), mode="grammar")
        return {"answer": r.get("answer") if isinstance(r, dict) else str(r), "facts": len(ctx), "goal": None}

    def _ask_translator(self, question: str) -> dict:
        if goal_of(question) is not None and (self.repair < 1 or template_fits(self.mem, question)):  # template, 0 call
            ans, n, goal, lines = self.mem.decide(question, detail=True)
            sup, ok = self._support_of_lines(lines, goal, ans) if goal else ([], True)
            out = {"answer": ans, "facts": n, "goal": goal, "route": "template", "lines": lines, "support": sup,
                   "support_complete": ok}
            if self.premise_selection and self.mem.last_selection is not None:
                out["selection"] = self.mem.last_selection        # logbook 237
                if unknown_reason(ans, self.mem.last_note):
                    out["unknown_reason"] = "resource_limit"      # logbook 249 (S0): not a logical unknown
                out["support_lines"] = self._used_lines(lines, goal)[0] if goal else []    # logbook 238 (C3)
            return out
        from grandnexus.nexus_logic import parse
        try:
            r = read_question(self.translator, question, question_block(self.mem, True, self.ontology, self.question_note))
        except Exception:  # noqa: BLE001  (a failed question reading counts as unknown, logbook 91)
            return {"answer": "unknown", "facts": 0, "goal": None, "failed": True, "route": "translator"}
        prog = parse(r["program"])
        g = (goal_of_program(prog) or (None,))[0]
        if g and re.search(r"[(,]\s*[A-Z_]", g):            # logbook 151: an open question in free wording (a variable
            return {"answer": "unknown", "facts": 0, "goal": g, "route": "translator", "program": r["program"],   # in the
                    "lines": [], "support": [], "support_complete": True, "open_unhandled": True}             # goal): abstain
        ans, n, goal, lines = self.mem.decide_goal(prog, detail=True)
        sup, ok = self._support_of_lines(lines, goal, ans) if goal else ([], True)
        out = {"answer": ans, "facts": n, "goal": goal or (goal_of_program(prog) or (None,))[0], "route": "translator",
               "program": r["program"], "lines": lines,       # route, program, lines: for tracing (logbook 119)
               "support": sup, "support_complete": ok}
        if self.premise_selection and self.mem.last_selection is not None:
            out["selection"] = self.mem.last_selection        # logbook 237
            if unknown_reason(ans, self.mem.last_note):
                out["unknown_reason"] = "resource_limit"      # logbook 249 (S0): not a logical unknown
            out["support_lines"] = self._used_lines(lines, goal)[0] if goal else []    # logbook 238 (C3)
        return out

    # ---- persistence
    def save(self, path) -> pathlib.Path:
        self._refuse_if_incomplete("save")                   # logbook 259 (E4): never persist a truncated journal
        path = pathlib.Path(path)
        path.write_text(json.dumps({"format": "grandnexus-living-1", "reader": self.reader, "ontology": self.ontology,
                                    "question_note": self.question_note, "repair": self.repair, "journal": self.journal}, ensure_ascii=False),
                        encoding="utf-8")
        return path

    def load(self, path) -> int:
        """Replace the memory by the one saved at path (replayed without any call). Returns the number of entries."""
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        if d.get("format") != "grandnexus-living-1" or d.get("reader") != self.reader:
            raise ValueError(f"{path}: not a living memory saved with the {self.reader!r} reader")
        self.ontology, self.question_note = d["ontology"], d["question_note"]
        self.repair = d.get("repair", 0)                  # a memory saved before logbook 120: its own retrieval
        self._replay(d["journal"])
        return len(d["journal"])

    def _replay(self, journal: list) -> None:
        """Rebuild the memory from a journal, without any call. A told text that a later "retract" entry names is kept
        in the journal and its sources but stores nothing (logbook 149)."""
        from grandnexus.nexus_logic import parse
        self.reset()
        retracted = _whole(journal)
        partial: dict = {}                       # logbook 154: journal position -> statements retracted from that text
        for k, e in enumerate(journal):
            if e[0] == "retract" and len(e) >= 4 and k not in retracted:    # logbook 354: unless itself withdrawn
                for j in e[2]:
                    partial.setdefault(j, set()).update(e[3])
        anchor = getattr(self.translator, "require_anchor", True)
        try:
            self._replay_entries(journal, retracted, partial, anchor)
        except BaseException:
            self.incomplete = {"reason": "replay_failed", "journal": list(journal)}    # logbook 259 (E4)
            raise

    def _replay_entries(self, journal, retracted, partial, anchor) -> None:
        from grandnexus.nexus_logic import parse
        for e in journal:
            if e[0] == "session":
                self.new_session()
            elif e[0] == "retract":
                self.journal.append(e)
            elif e[0] in ("tell", "program") and len(self.journal) in retracted:
                self._source(e[1])
                self.journal.append(e)
            elif e[0] == "tell":
                self._tell_grammar(e[1])
            elif e[0] == "program" and len(self.journal) in partial:
                gone = partial[len(self.journal)]
                kept = "\n".join(l for l in e[2].splitlines() if _stmt(l) not in gone)
                self._store_program(e[1], kept, parse(kept, source_text=e[1], require_anchor=anchor))
                self.journal[-1] = e                     # the journal keeps the text as told
            elif e[0] == "program":
                self._store_program(e[1], e[2], parse(e[2], source_text=e[1], require_anchor=anchor))
            elif e[0] == "failed":
                self.failed_readings += 1
                self.journal.append(e)
                self.texts.append((self.session, e[1], ()))

    # ---- retroactive correction (logbook 149, sandbox): a told statement declared wrong
    @staticmethod
    def _norm(text: str) -> str:
        return " ".join(text.strip().rstrip(".").split()).lower()

    def retracted(self) -> dict:
        """journal position of a retracted told text -> (session of the retraction, its journal position)."""
        out, ses, whole = {}, -1, _whole(self.journal)
        for k, e in enumerate(self.journal):
            if e[0] == "session":
                ses += 1
            elif e[0] == "retract" and k not in whole:           # logbook 354: a withdrawn correction retracts nothing
                for j in e[2]:
                    if self.journal[j][0] != "retract":
                        out[j] = (ses, k)
        return out

    def retracted_statements(self) -> dict:
        """Logbook 154: journal position -> statements retracted from that text (only part of it), else nothing."""
        out, whole = {}, _whole(self.journal)
        for k, e in enumerate(self.journal):
            if e[0] == "retract" and len(e) >= 4 and k not in whole:
                for j in e[2]:
                    out.setdefault(j, []).extend(e[3])
        return out

    def retract(self, text: str, telling: Optional[int] = None) -> int:
        """Declare a told text wrong (both readers): every telling of it not yet retracted stops counting, as if it had
        never been told, while the journal keeps it and records the retraction; the memory is rebuilt from the journal
        (no call). Returns the number of tellings retracted (0: nothing told matches).
        Translator reader (logbook 354): when the text was itself a retroactive correction (logbook 154), what it had
        cancelled comes back too, unless another correction still standing denies the same statement.
        telling (logbook 366): withdraw only the telling at this journal position (the "journal" field of self.sources
        and of a cited support), so that two sources with the same words can be withdrawn apart. Returns 0 and changes
        nothing when that position does not hold a standing telling of this text. The corrections that still stand are
        then applied again to the tellings that still stand, the choices already made being kept (logbook 367)."""
        self._refuse_if_incomplete("retract")
        kind = "tell" if self.reader == "grammar" else "program"
        done, key = _whole(self.journal), self._norm(text)
        idx = [j for j, e in enumerate(self.journal) if e[0] == kind and j not in done and self._norm(e[1]) == key
               and (telling is None or j == telling)]
        if not idx:
            return 0
        if telling is not None:
            new, void = self._cancellations(done | set(idx))
            self._replay(self.journal + new + [["retract", text, idx + void]])
            return 1
        undone = [k for k, e in enumerate(self.journal) if e[0] == "retract" and len(e) >= 4 and k not in done
                  and self._norm(e[1]) == key]
        self._replay(self.journal + self._still_denied(undone, done | set(idx)) + [["retract", text, idx + undone]])
        return len(idx)

    def _still_denied(self, undone: list, gone: set) -> list:
        """Logbook 354: the cancellations another standing correction takes over when those of `undone` are withdrawn."""
        out = []
        for k in undone:
            for j in self.journal[k][2]:
                for st in self.journal[k][3]:
                    for i, e in enumerate(self.journal):
                        if i > j and e[0] == "program" and i not in gone and RETRO.search(e[1]) \
                                and _denial(st) in {_stmt(l) for l in e[2].splitlines()}:
                            out.append(["retract", e[1], [j], [st]])
                            break
        return out

    def _cancellations(self, gone: set) -> tuple:
        """Logbook 367: what the retroactive corrections cancel once the journal positions `gone` are withdrawn, as the
        history told again would (logbook 154), each cancellation belonging to one telling. A correction keeps the
        sources it already cancelled while they stand; otherwise it cancels the only earlier source that holds what it
        denies; several, and no choice made: it cancels none. Returns (retract entries to add, positions of those to
        withdraw). An entry added here names its correction in a fifth field; the one written when a correction is told
        comes just before it in the journal; one handed over by _still_denied is the first standing telling's."""
        entries = [(k, e) for k, e in enumerate(self.journal) if e[0] == "retract" and len(e) >= 4 and k not in gone]
        if not entries and not self.corrections:
            return [], []
        lines = {j: [_stmt(l) for l in e[2].splitlines() if _stmt(l)] for j, e in enumerate(self.journal)
                 if e[0] == "program"}
        done = _whole(self.journal)
        made: dict = {}                                     # correction -> {(source, statements): journal position}
        for k, e in entries:
            key, after = self._norm(e[1]), self.journal[k + 1] if k + 1 < len(self.journal) else [None]
            if len(e) >= 5:
                owner = e[4]
            elif after[0] == "program" and self._norm(after[1]) == key:
                owner = k + 1
            else:
                owner = next((i for i in lines if i > e[2][0] and i not in done
                              and self._norm(self.journal[i][1]) == key), None)
            made.setdefault(owner, {})[(e[2][0], tuple(e[3]))] = k
        new, kept, cancelled = [], set(), set()             # cancelled: (source, statement)
        for i in lines:
            if i in gone or not RETRO.search(self.journal[i][1]):
                continue
            denied = {_denial(l) for l in lines[i] if l.startswith("not ")}
            held = {j: [l for l in lines[j] if l in denied and (j, l) not in cancelled]
                    for j in lines if j < i and j not in gone}
            held = {j: ls for j, ls in held.items() if ls}
            mine = made.get(i, {})
            chosen = [j for j in held if any(j == src for src, _ls in mine)] or (list(held) if len(held) == 1 else [])
            for j in chosen:
                cancelled.update((j, l) for l in held[j])
                k = mine.get((j, tuple(held[j])))
                if k is None:
                    new.append(["retract", self.journal[i][1], [j], held[j], i])
                else:
                    kept.add(k)
        return new, [k for k, _e in entries if k not in kept]

    def describe(self) -> Dict[str, Any]:
        return {"reader": self.reader, "session": self.session, "texts": len(self.texts),
                "statements": len(self.lab.items) if self.reader == "grammar" else len(self.mem.items) + len(self.mem.global_rules)}
