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
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List, Optional

from grandnexus.memory.living import (ATOM, QUESTION_TEXT, READ_QUERY, Memory, Structured, goal_of, goal_of_program,
                                      lexicon_block, question_block, template_fits, verdict, verdict_support)

PIPELINES = ("structured", "concat", "latest", "always_unknown")
READERS = ("grammar", "translator")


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
        (template_fits), retrieval by reach. repair 0 with ontology 2: the living memory of logbook 102-119."""
        if reader not in READERS:
            raise ValueError(f"unknown reader {reader!r} ({', '.join(READERS)})")
        if reader == "translator" and translator is None:
            raise ValueError("reader 'translator' needs a translator_v5.Translator (an API key, or an injected one)")
        if extractor is None:
            from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
            extractor = PremiseExtractor()
        self.extractor, self.reasoner, self.translator = extractor, reasoner, translator
        self.reader, self.ontology, self.question_note, self.repair = reader, ontology, question_note, repair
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

    # The memories import the 2025 graph engine (networkx, numpy): about 1 s on Windows, so they are built on first use
    # rather than at boot (logbook 105-106); their logic is unchanged.
    @property
    def lab(self) -> Structured:
        if self._lab is None:
            self._lab = Structured()
        return self._lab

    @property
    def mem(self) -> Memory:
        if self._mem is None:
            self._mem = Memory(reach=self.repair >= 1)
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
        while self.session < (session if session is not None else max(0, self.session)):
            self.new_session()
        if self.reader == "grammar":
            return self._tell_grammar(text)
        try:
            out = self.translator.translate(text, READ_QUERY, lexicon_block(self.mem, True, self.ontology))
        except Exception:  # noqa: BLE001  (an API error that outlived the retries): an empty reading, as in the benches
            self.failed_readings += 1
            self.journal.append(["failed", text])
            self.texts.append((self.session, text, ()))
            return 0
        return self._store_program(text, out["program"], out["parsed"])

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
        if pipeline == "always_unknown":
            out = {"answer": "unknown", "facts": 0, "goal": None}
        elif pipeline in ("concat", "latest"):
            out = self._ask_text(question, pipeline)
        elif self.reader == "grammar":
            out = self._ask_grammar(question)
        else:
            out = self._ask_translator(question)
        return out if detail else out["answer"]

    def _ask_grammar(self, question: str) -> dict:
        goals = self.extractor.extract(question).goals
        g0 = goals[0] if goals else ""
        m = ATOM.match(g0)
        if not m:
            return {"answer": "unknown", "facts": 0, "goal": g0 or None}
        _neg, rel, a, b = m.groups()
        if rel == "live":
            evs = self.lab.live_events(g0)                       # one retrieval, as live_episodic
            items = [("fact", e.content) for e in evs]
            expl = [self.lab.event_items(e) for e in evs]
        else:
            idx = self.lab.path_graph_idx(a, b)
            items = [self.lab.items[i] for i in idx]
            expl = [[i] for i in idx]
        ans = verdict(items, g0)
        _ans, used = verdict_support(items, g0)
        srcs = [self.lab.src[i] for k in used for i in expl[k]]
        return {"answer": ans, "facts": len(items), "goal": g0, "support": self._support(srcs),
                "support_complete": all(expl[k] for k in used) and _ans == ans}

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
        from grandnexus.nexus_logic import decide, parse
        v = decide(parse("\n".join(lines + [f"? {goal}."]), require_anchor=False), use_knowledge=False)
        used = [lines[int(sid[1:]) - 1] for sid in v.used if sid[1:].isdigit() and int(sid[1:]) <= len(lines)]
        expl = [self.mem.explain(l) for l in used]
        return self._support([s for e in expl for s in e]), all(expl) and v.answer == ans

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
            return {"answer": ans, "facts": n, "goal": goal, "route": "template", "lines": lines, "support": sup,
                    "support_complete": ok}
        from grandnexus.nexus_logic import parse
        try:
            r = read_question(self.translator, question, question_block(self.mem, True, self.ontology, self.question_note))
        except Exception:  # noqa: BLE001  (a failed question reading counts as unknown, logbook 91)
            return {"answer": "unknown", "facts": 0, "goal": None, "failed": True, "route": "translator"}
        prog = parse(r["program"])
        ans, n, goal, lines = self.mem.decide_goal(prog, detail=True)
        sup, ok = self._support_of_lines(lines, goal, ans) if goal else ([], True)
        return {"answer": ans, "facts": n, "goal": goal or (goal_of_program(prog) or (None,))[0], "route": "translator",
                "program": r["program"], "lines": lines,       # route, program, lines: for tracing (logbook 119)
                "support": sup, "support_complete": ok}

    # ---- persistence
    def save(self, path) -> pathlib.Path:
        path = pathlib.Path(path)
        path.write_text(json.dumps({"format": "grandnexus-living-1", "reader": self.reader, "ontology": self.ontology,
                                    "question_note": self.question_note, "repair": self.repair, "journal": self.journal}, ensure_ascii=False),
                        encoding="utf-8")
        return path

    def load(self, path) -> int:
        """Replace the memory by the one saved at path (replayed without any call). Returns the number of entries."""
        from grandnexus.nexus_logic import parse
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        if d.get("format") != "grandnexus-living-1" or d.get("reader") != self.reader:
            raise ValueError(f"{path}: not a living memory saved with the {self.reader!r} reader")
        self.ontology, self.question_note = d["ontology"], d["question_note"]
        self.repair = d.get("repair", 0)                  # a memory saved before logbook 120: its own retrieval
        self.reset()
        anchor = getattr(self.translator, "require_anchor", True)
        for e in d["journal"]:
            if e[0] == "session":
                self.new_session()
            elif e[0] == "tell":
                self._tell_grammar(e[1])
            elif e[0] == "program":
                self._store_program(e[1], e[2], parse(e[2], source_text=e[1], require_anchor=anchor))
            elif e[0] == "failed":
                self.failed_readings += 1
                self.journal.append(e)
                self.texts.append((self.session, e[1], ()))
        return len(d["journal"])

    def describe(self) -> Dict[str, Any]:
        return {"reader": self.reader, "session": self.session, "texts": len(self.texts),
                "statements": len(self.lab.items) if self.reader == "grammar" else len(self.mem.items) + len(self.mem.global_rules)}
