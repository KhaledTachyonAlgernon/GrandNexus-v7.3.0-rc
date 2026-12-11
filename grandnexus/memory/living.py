"""
The structured memory of the living bench, moved out of the tools into GrandNexus (logbook 102, track L), logic unchanged:
  Structured  the lab memory of tools/living_lab.py (logbook 79-80): fed with the items of the premise extractor
              (atoms such as is(bob,chess_player), live(alice,in_lyon), universal rules); 2025 graph engine and semantic
              memory for chains, repaired episodic memory for "live" (succession), and the trivial structures
  Memory      the memory of tools/living_llm.py (logbook 82-101): fed with the nx programs of the anchored translator
              (ontology names, lives_in single-valued); decide() for canonical questions, decide_goal() for a question
              line read by the translator
plus the ontology, lexicon and question blocks the translator receives. The tools import them from here (one code path);
grandnexus/cognition/living.py wires them into boot(profile="living") as gn.tell / gn.ask.
"""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import replace

ATOM = re.compile(r"^(not )?(\w+)\((\w+),(\w+)\)$")


def verdict(items: list, goal: str) -> str:
    """Atoms and universal rules -> the reference engine's strict verdict, grounding the rules on the individuals as
    the premise extractor does."""
    from grandnexus.nexus_logic.bridge import verdict_from_atoms
    facts = [it[1] for it in items if it[0] == "fact"]
    univs = [it for it in items if it[0] == "univ"]
    inds = []
    for a in facts + [goal]:
        m = ATOM.match(a)
        if m and m.group(3) not in inds:
            inds.append(m.group(3))
    rules = [{"if": f"is({i},{u[1]})", "then": u[3].proposition(i)} for i in inds for u in univs]
    return verdict_from_atoms(facts, rules, [goal], use_knowledge=False).answer


def verdict_support(items: list, goal: str) -> tuple:
    """Logbook 130: the same program as verdict(), decided once, with the positions (in items) of the statements the
    reference engine actually used (Verdict.used): a grounded rule maps back to its universal item. Returns
    (answer, sorted positions). The sids are numbered exactly as program_from_atoms numbers them."""
    from grandnexus.nexus_logic.bridge import lit as _lit, program_from_atoms
    from grandnexus.nexus_logic.core import decide
    facts = [(k, it[1]) for k, it in enumerate(items) if it[0] == "fact"]
    univs = [(k, it) for k, it in enumerate(items) if it[0] == "univ"]
    inds = []
    for a in [f for _k, f in facts] + [goal]:
        m = ATOM.match(a)
        if m and m.group(3) not in inds:
            inds.append(m.group(3))
    rules, owners = [], []
    for i in inds:
        for k, u in univs:
            rules.append({"if": f"is({i},{u[1]})", "then": u[3].proposition(i)})
            owners.append(k)
    prog = program_from_atoms([f for _k, f in facts], rules, [goal])
    owner, n = {}, 0
    for k, f in facts:                                       # a fact takes a sid when it is a ground literal
        l = _lit(f)
        if l is not None and not l.vars():
            n += 1
            owner[f"s{n}"] = k
    for r, k in zip(rules, owners):                          # a rule takes a sid before its safety check
        body = [_lit(r["if"])]
        head = _lit(r["then"])
        if head is None or body[0] is None or head in body:
            continue
        n += 1
        owner[f"s{n}"] = k
    v = decide(prog, use_knowledge=False)
    return v.answer, sorted({owner[sid] for sid in v.used if sid in owner})


class Structured:
    """The three structured pipelines, fed with the same extracted items."""

    def __init__(self) -> None:
        from grandnexus.graph.graph_engine import InMemoryGraphEngine
        from grandnexus.memory import semantic as S
        from grandnexus.memory.episodic import EpisodicMemory, EpisodicMemoryConfig
        self.S = S
        self.items: list = []                                   # every extracted item, by index
        self.src: list = []                                     # logbook 130: the source of each item (or None)
        self.adj: dict = defaultdict(list)                      # trivial: node -> [(next node, item index)]
        self.live_log: list = []                                # trivial: (subject, value) in order
        self.graph = InMemoryGraphEngine()
        self.sem = S.SemanticMemory(S.SemanticMemoryConfig())
        self.epi = EpisodicMemory(EpisodicMemoryConfig(single_valued_relations={"live": "not live({subject},{value})"}))
        self.episode = None

    def new_session(self) -> None:
        if self.episode is not None:
            self.epi.close_episode(self.episode)
        self.episode = self.epi.create_episode("session").episode_id

    def _node(self, x: str) -> None:
        try:
            self.graph.get_node(x)
        except Exception:  # noqa: BLE001  (NodeNotFoundError)
            self.graph.add_node(node_id=x, label="Concept")
        if self.sem.get_concept(x) is None:
            self.sem.add_concept(self.S.Concept(concept_id=x, name=x))

    def add(self, item: tuple, src=None) -> None:
        i = len(self.items)
        self.items.append(item)
        self.src.append(src)
        if item[0] == "fact":
            m = ATOM.match(item[1])
            if not m:
                return
            neg, rel, a, b = m.groups()
            if rel == "live" and not neg:
                self.live_log.append((a, b))
                self.epi.add_event(self.episode, item[1], metadata={"subject": a, "relation": "live", "value": b, "idx": i})
                return
            src, dst = a, b
        else:
            src, dst = item[1], item[2]
        self.adj[src].append((dst, i))
        self._node(src)
        self._node(dst)
        self.graph.add_edge(src, dst, "rel", properties={"idx": i})
        self.sem.add_relation(self.S.Relation(relation_id=str(uuid.uuid4()), source_concept_id=src,
                                              relation_type=self.S.RelationType.RELATED_TO, target_concept_id=dst, properties={"idx": i}))

    # ---- "is" questions: items on a path from the person to the asked concept
    def path_trivial(self, a: str, b: str) -> list:
        parent, frontier = {a: None}, [a]
        for _ in range(3):
            nxt = []
            for x in frontier:
                for y, i in self.adj.get(x, []):
                    if y not in parent:
                        parent[y] = (x, i)
                        nxt.append(y)
            frontier = nxt
        out, cur = [], b if b in parent else None
        while cur is not None and parent[cur] is not None:
            cur, i = parent[cur]
            out.insert(0, self.items[i])
        return out

    def path_graph(self, a: str, b: str) -> list:
        return [self.items[i] for i in self.path_graph_idx(a, b)]

    def path_graph_idx(self, a: str, b: str) -> list:
        """The indices of the items path_graph returns, in the same order (logbook 130)."""
        try:
            paths = self.graph.find_paths(a, b, max_depth=3)
        except Exception:  # noqa: BLE001
            return []
        idx = []
        for p in paths:
            for x, y in zip(p, p[1:]):
                for nb, eid, _t in self.graph.get_node_neighbors(x):
                    if nb == y:
                        i = (getattr(self.graph.get_edge(eid), "properties", None) or {}).get("idx")
                        if i is not None and i not in idx:
                            idx.append(i)
        return idx

    def path_semantic(self, a: str, b: str) -> list:
        parent, frontier = {a: None}, [a]
        for _ in range(3):
            nxt = []
            for x in frontier:
                for rel in self.sem.get_relations_by_source(x):
                    if rel.target_concept_id not in parent:
                        parent[rel.target_concept_id] = (x, rel.properties.get("idx"))
                        nxt.append(rel.target_concept_id)
            frontier = nxt
        out, cur = [], b if b in parent else None
        while cur is not None and parent[cur] is not None:
            cur, i = parent[cur]
            out.insert(0, self.items[i])
        return out

    # ---- "live" questions
    def live_trivial(self, a: str) -> list:
        vals = [v for s, v in self.live_log if s == a]
        if not vals:
            return []
        cur = vals[-1]
        return [("fact", f"live({a},{cur})")] + [("fact", f"not live({a},{v})") for v in dict.fromkeys(vals) if v != cur]

    def live_episodic(self, goal: str) -> list:
        return [("fact", e.content) for e in self.live_events(goal)]

    def live_events(self, goal: str) -> list:
        """The events live_episodic reads (one retrieval: it updates activations, so call it once per question)."""
        return self.epi.retrieve_events(text=goal, max_results=4)

    def event_items(self, e) -> list:
        """Logbook 130: the item indices that explain an event: its own told fact, or, for the derived negation of a
        former value, the superseded fact and the fact that superseded it. Read from the stored events, no retrieval."""
        return explain_event(self.epi, e, "idx")


READ_QUERY = "(none: write the statements of the text only, no question line)"
ONTOLOGY = """ONTOLOGY OF THE MEMORY YOU WRITE INTO (follow it; it is shared by every reading):
- People, places and things are lowercase constants (bob, alice, lyon).
- A role, a class or a property is a unary predicate named by its singular noun or its adjective, lowercase with
  underscores: chess_player(bob). thinker(bob). calm(bob). A general statement about a role or class is a rule:
  chess_player(V) => thinker(V).   chess_player(V) => not calm(V).
- Residence is lives_in(person, city), and a person lives in one city at a time: whatever words the text uses for
  living somewhere or moving there, write lives_in(person, city).
- Prefer a name already in memory when the text says the same thing in other words (an activity and the role of the
  people who do it, a plural, a synonym); create a new name only for something new."""
ONTOLOGY_V1 = ONTOLOGY
ONTOLOGY_V2 = ONTOLOGY_V1 + """
- A person described by what they do belongs to the role named by the noun for the people who do it: someone who sings
  is a singer(..), someone who runs marathons is a marathon_runner(..). A broader category is not that role: a singer
  is not written performer(..) unless the text says performer."""
ONTOLOGY_V3 = ONTOLOGY_V2 + """
- Having a home, a house or a flat where the person lives in a city, or being a resident of it, is residence too:
  lives_in(person, city). A postal, mailing, work or business address is not residence and does not change where the
  person lives: never write lives_in for it (use another name, such as has_address_in(person, city)). A question
  about residence (still, now, any wording) is asked with lives_in(person, city)."""
ONTOLOGY_V4 = ONTOLOGY_V3 + """
- A place where the person lived BEFORE and no longer lives (grew up in, was born and raised in, lived there until,
  used to live in, came from, left, before moving or settling elsewhere) is a former residence: lived_in(person, city).
  Write it as well as the current residence, which stays lives_in. Living somewhere now, even for many years ("has
  lived there for nine years", "still lives"), is lives_in, never lived_in. Never put the time in the name
  (no lived_in_before, grew_up_in, born_in for a former residence).
- A person is named by their first name when the text gives only that, and by first_last when the text gives the full
  name (tariq_aziz for Tariq Aziz). A later mention of the same person (first name, surname, title, pronoun) reuses that
  same name, also from memory. Two different people who share a first name or a surname keep two different names
  (anna_berg, anna_lund)."""
ONTOLOGY_V5 = ONTOLOGY_V3 + """
- A place where the person lived BEFORE and the text says or implies they no longer live there (lived there until,
  used to live in, left, came from it to another city, before moving or settling elsewhere) is a former residence:
  lived_in(person, city). Write it as well as the current residence, which stays lives_in. Living somewhere now, even
  for many years ("has lived there for nine years", "still lives", "came back to"), is lives_in, never lived_in.
- Where a person grew up, was born or spent their childhood is NOT a residence by itself: write it as
  grew_up_in(person, city) (or born_in) and nothing else, unless the text also says they left it (then add lived_in)
  or still live there / came back to it (then add lives_in). Never put the time in a residence name (no
  lived_in_before).
- A person is named by their first name when the text gives only that, and by first_last when the text gives the full
  name (tariq_aziz for Tariq Aziz). A later mention of the same person (first name, surname, title, pronoun) reuses that
  same name, also from memory. Two different people who share a first name or a surname keep two different names
  (anna_berg, anna_lund)."""
ONTOLOGY_V6 = ONTOLOGY_V5 + """
- A pronoun (she, he, they) stands for a person named in the same text when one is. When the text names nobody it can
  stand for, reuse a name from memory only if exactly ONE person in memory can be meant; if several could be meant
  (two women for 'she'), do not guess: write no statement for it, only a line # cannot express: "<the sentence>"
  (who is meant is unclear)."""
ONTOLOGIES = {1: ONTOLOGY_V1, 2: ONTOLOGY_V2, 3: ONTOLOGY_V3,   # 3: logbook 120 (the n°119 diagnosis)
              4: ONTOLOGY_V4,                                   # 4: logbook 176 (sandbox: former residences, names)
              5: ONTOLOGY_V5,                                   # 5: logbook 178 (childhood is not a former residence)
              6: ONTOLOGY_V6}                                   # 6: logbook 184 (a lone pronoun with several candidates)


def _line_key(line: str) -> str:
    """A statement as a key: no spaces, no final dot (logbook 130)."""
    return line.replace(" ", "").rstrip(".")


def explain_event(epi, e, field: str) -> list:
    """Logbook 130: what explains an episodic event, as the value of metadata[field] (an item index or a source) of
    the told events: its own for a told event; for the derived negation of a former value, the superseded event's and
    the superseding event's, in that order. Missing links give []."""
    md = e.metadata or {}
    if not md.get("derived") or md.get("former"):            # a told event, or a told former residence (logbook 176)
        return [md[field]] if md.get(field) is not None else []
    old = epi.events.get(md.get("superseded_event"))
    new = epi.events.get((old.metadata or {}).get("superseded_by")) if old is not None else None
    out = [x.metadata.get(field) for x in (old, new) if x is not None and (x.metadata or {}).get(field) is not None]
    return out if len(out) == 2 else []


RESIDENCE_PREDS = ("lives_in", "lived_in", "grew_up_in", "born_in")   # logbook 176-178: the person's places


def _rename(lit, rn: dict):
    """Logbook 176: a literal with its constants renamed (rn: old -> new)."""
    if not rn or not any(a in rn for a in lit.atom.args):
        return lit
    return replace(lit, atom=replace(lit.atom, args=tuple(rn.get(a, a) for a in lit.atom.args)))


def node(x: str) -> str:
    return x.lower().replace(" ", "_")


def goal_of(question: str) -> tuple | None:
    """Canonical question -> (goal literal, start constant, end name)."""
    m = re.match(r"Does (\w+) live in (\w+)\?$", question)
    if m:
        p, c = node(m.group(1)), node(m.group(2))
        return f"lives_in({p}, {c})", p, "lives_in"
    m = re.match(r"Is (\w+) (?:an? )?(.+)\?$", question)
    if m:
        p, x = node(m.group(1)), node(m.group(2))
        return f"{x}({p})", p, x
    return None


def template_fits(mem: "Memory", question: str) -> bool:
    """Logbook 120: the template takes a question only when the name it builds is one the memory can know. "Is X a
    <words>?" made one predicate of every word after the person (living_in_brest, resident_of_metz,
    where_marc_lives_now: n°119), a name no fact reading writes, so the memory abstained; such a question now goes to
    the translator's question line. A one-word name, or a several-word name already in memory, stays on the template."""
    g = goal_of(question)
    if g is None:
        return False
    if g[2] == "lives_in":
        return True
    m = re.match(r"Is (\w+) (?:an? )?(.+)\?$", question)
    words = m.group(2).split() if m else []
    return len(words) <= 1 or (g[2], 1) in mem.preds


def lexicon_block(mem: "Memory", with_lexicon: bool, ontology: int = 1) -> str:
    """ontology 1: logbook 82-87 (default, reproduces them); 2: logbook 88 (practitioner-noun convention)."""
    if not with_lexicon:
        return ""
    preds = sorted(f"{p}/{n}" for p, n in mem.preds)
    consts = sorted(mem.consts)
    return (ONTOLOGIES[ontology] + "\nNAMES ALREADY IN MEMORY: predicates " + (", ".join(preds) or "(none yet)")
            + "; constants " + (", ".join(consts) or "(none yet)") + ".\n\n")


# ---- questions asked alone, in free language (logbook 91) ---------------------------------------------------------
QUESTION_TEXT = "(none: there is no text here, only a question asked to the memory; write its question line and nothing else)"
QUESTION_NOTE = "A QUESTION IS ASKED TO THIS MEMORY: write its question line with the conventions above"
QUESTION_NOTES_NAMES = {
    # logbook 91
    1: QUESTION_NOTE + ", and when the question says in other words what a name already in memory says, use that name",
    # logbook 94: n°93 saw the reader replace a quality absent from memory by a neighbouring one present in it
    2: QUESTION_NOTE + ". Use a name already in memory only when the question asks exactly what that name says, in other "
       "words (a synonym, or a role named by what the person does). When the question asks about something that no name "
       "in memory says, keep the question's own word, even if a name in memory is close to it: a related but different "
       "quality is a different name (quiet is not shy, polite is not kind). The memory will then answer that it does not "
       "know, which is right",
}
QUESTION_NOTE_NAMES = QUESTION_NOTES_NAMES[1]


def question_block(mem: "Memory", with_names: bool, ontology: int = 2, note: int = 1) -> str:
    """The block the translator receives before a question asked alone: the ontology's conventions, the names in memory
    (with_names) and the question note (note 1: logbook 91; note 2: logbook 94). Without names: the control free_nonames."""
    if with_names:
        return lexicon_block(mem, True, ontology).rstrip("\n") + "\n" + QUESTION_NOTES_NAMES[note] + ".\n\n"
    return ONTOLOGIES[ontology] + "\n" + QUESTION_NOTE + ".\n\n"


def _formula_text(f) -> str:
    if not isinstance(f, tuple):
        return str(f)
    if f[0] == "not":
        return "not (" + _formula_text(f[1]) + ")"
    return "(" + _formula_text(f[1]) + (" & " if f[0] == "and" else " | ") + _formula_text(f[2]) + ")"


def _formula_literals(f) -> list:
    return [f] if not isinstance(f, tuple) else [l for x in f[1:] for l in _formula_literals(x)]


def goal_of_program(prog) -> tuple | None:
    """First question of a parsed program -> (its text without the '?', its literals, is it universal), or None."""
    if not prog.questions:
        return None
    q = prog.questions[0]
    if q and q[0] == "universal":
        r = prog.universal_questions[q[1]]
        return str(r), list(r.body) + [r.head], True
    if q and q[0] == "formula":
        return _formula_text(q[1]), _formula_literals(q[1]), False
    return " & ".join(str(l) for l in q), list(q), False


class Memory:
    """Structured memory fed by nx programs: graph engine for categories and rules, repaired episodic memory for
    residence (succession), and the plain structures of the trivial control."""

    def __init__(self, reach: bool = False, former: bool = False, names: bool = False) -> None:
        """reach (logbook 120): a rule with several conditions also links each condition's name to its conclusion's,
        and a question about a person retrieves everything reachable from that person in the graph (up to REACH_DEPTH
        links) instead of the paths of at most 3 links to the name asked. n°119: a chain of 4 links (lucas, pilot,
        traveler, curious, not lazy) and a rule with two conditions (patient & person => not rude) were never
        retrieved. False: the retrieval of logbook 82-119, unchanged.
        former (logbook 176, sandbox): lived_in(person, city) is a told former residence, stored as an episodic event
        "not lives_in(person, city)" that answers "Where did X live before?" and cites its own sentence; a later
        lives_in(person, city) for that city closes it (back to an old value, logbook 77).
        names (logbook 176, sandbox): a bare one-word person name (tariq) that is one word of exactly one stored
        person's full name (tariq_aziz) is that person, when stored and when asked; two or more such persons: the name
        is ambiguous (never merged when stored; a question about it is not decided)."""
        from grandnexus.graph.graph_engine import InMemoryGraphEngine
        from grandnexus.memory.episodic import EpisodicMemory, EpisodicMemoryConfig
        self.reach, self.former, self.names = reach, former, names
        self.persons: set = set()                  # logbook 176: constants used as a person (subject of a residence or a role)
        self.roles_of: dict = defaultdict(set)     # logbook 180: constant -> its unary predicates (things())
        self.residents: set = set()                # logbook 178: subjects of a residence (now, former, childhood): the
                                                   # only full names a bare name can resolve to (n°178: priya_agency)
        self.graph = InMemoryGraphEngine()
        self.epi = EpisodicMemory(EpisodicMemoryConfig(single_valued_relations={"lives_in": "not lives_in({subject}, {value})"}))
        self.episode = None
        self.items: list = []
        self.adj: dict = defaultdict(list)
        self.live_log: list = []
        self.global_rules: list = []
        self.preds: set = set()
        self.consts: set = set()
        self.line_src: dict = defaultdict(list)    # logbook 130: normalised statement -> its sources, in telling order

    def new_session(self) -> None:
        if self.episode is not None:
            self.epi.close_episode(self.episode)
        self.episode = self.epi.create_episode("session").episode_id

    def _edge(self, a: str, b: str, line: str, src=None) -> None:
        i = len(self.items)
        self.items.append(line)
        if src is not None and src not in self.line_src[_line_key(line)]:
            self.line_src[_line_key(line)].append(src)
        self.adj[a].append((b, i))
        for x in (a, b):
            try:
                self.graph.get_node(x)
            except Exception:  # noqa: BLE001  (NodeNotFoundError)
                self.graph.add_node(node_id=x, label="Concept")
        self.graph.add_edge(a, b, "rel", properties={"idx": i})

    def add_program(self, prog, source=None) -> None:
        """source (logbook 130): the id of the told text the program was read from; each statement keeps
        (source, its anchored quote) so that a verdict can cite the sentence and its session. None: no provenance."""
        def src(sid):
            return None if source is None else (source, prog.anchors.get(sid))
        rn = self._renaming(prog) if self.names else {}
        here_now = {tuple(rn.get(x, x) for x in l.atom.args) for l, _s, k in prog.facts     # logbook 178: a former
                    if not k and not l.neg and l.atom.pred == "lives_in" and len(l.atom.args) == 2}  # residence that the
        for lit, sid, knowledge in prog.facts:
            if knowledge:
                continue
            lit = _rename(lit, rn)
            a = lit.atom
            self.preds.add((a.pred, len(a.args)))
            self.consts.update(x for x in a.args if not x[:1].isupper())
            if a.args and (len(a.args) == 1 or a.pred in RESIDENCE_PREDS) and not a.args[0][:1].isupper():
                self.persons.add(a.args[0])
            if len(a.args) == 2 and a.pred in RESIDENCE_PREDS and not a.args[0][:1].isupper():
                self.residents.add(a.args[0])
            if len(a.args) == 1:
                self.roles_of[a.args[0]].add(a.pred)
            if self.former and a.pred == "lived_in" and len(a.args) == 2 and not lit.neg:
                if tuple(a.args) not in here_now:            # same text gives as current (came back) is not stored
                    self.add_former(a.args[0], a.args[1], src(sid))
            elif a.pred == "lives_in" and len(a.args) == 2 and not lit.neg:
                self.live_log.append((a.args[0], a.args[1]))
                self.epi.add_event(self.episode, str(lit), metadata={"subject": a.args[0], "relation": "lives_in", "value": a.args[1],
                                                                     "src": src(sid)})
            elif len(a.args) == 1:
                self._edge(a.args[0], a.pred, str(lit), src(sid))
            elif len(a.args) == 2:
                self._edge(a.args[0], a.args[1], str(lit), src(sid))
        for r in prog.rules:
            if r.knowledge:
                continue
            if rn:
                r = replace(r, body=tuple(_rename(b, rn) for b in r.body), head=_rename(r.head, rn))
            for x in list(r.body) + [r.head]:
                self.preds.add((x.atom.pred, len(x.atom.args)))
            if len(r.body) == 1 and len(r.body[0].atom.args) == 1 and len(r.head.atom.args) == 1 and not r.body[0].neg:
                self._edge(r.body[0].atom.pred, r.head.atom.pred, str(r), src(r.sid))
            else:
                self.global_rules.append(str(r))
                if src(r.sid) is not None and src(r.sid) not in self.line_src[_line_key(str(r))]:
                    self.line_src[_line_key(str(r))].append(src(r.sid))
                if (self.reach and len(r.head.atom.args) == 1
                        and all(len(b.atom.args) == 1 and not b.neg for b in r.body)):
                    for b in dict.fromkeys(b.atom.pred for b in r.body):
                        self._edge(b, r.head.atom.pred, str(r))

    def add_former(self, person: str, city: str, src=None) -> None:
        """Logbook 176: a told former residence. Not a superseded current value (nothing closes it), so it is stored
        directly as the negation it means, marked former, with its own source."""
        self.epi.add_event(self.episode, f"not lives_in({person}, {city})",
                           metadata={"derived": "told former residence", "former": True, "negated": True,
                                     "relation": "lives_in", "subject": person, "value": city, "src": src})

    def name_candidates(self, c: str, extra=()) -> list:
        """Logbook 176: the stored persons (and extra ones) whose full name has c as one of its words. Logbook 178-180:
        a thing named after a person is not a second person (priya_agency, an agency she founded: n°178 S03 left
        undecided); a thing is a name whose other word is a word of a role it has (design_agency(priya_agency)).
        Every other person counts, with or without a told residence (n°180: Anna Berg in Oslo and Anna Lund, a lawyer
        with no residence, keep 'Anna' ambiguous)."""
        pool = (set(self.persons) | set(extra)) - self.things()
        return sorted(p for p in pool if p != c and "_" in p and c in p.split("_"))

    def things(self) -> set:
        """Logbook 180: constants named after something they are (priya_agency is a design_agency)."""
        out = set()
        for p, roles in self.roles_of.items():
            rest = set(p.split("_")[1:])
            if rest and any(rest & set(r.split("_")) for r in roles):
                out.add(p)
        return out

    def resolve(self, c: str) -> tuple:
        """Logbook 176: a person name as asked -> (name to use, candidates when ambiguous, else [])."""
        if not self.names or "_" in c or c[:1].isupper():
            return c, []
        cands = self.name_candidates(c)
        if c in self.persons:
            return c, ([c] + cands if cands else [])
        if len(cands) == 1:
            return cands[0], []
        return c, cands

    def _renaming(self, prog) -> dict:
        """Logbook 176: bare one-word persons of a told program -> the one full name they are a word of (stored or in
        the same program); left as they are when none, or when several (two people sharing a name stay apart)."""
        here, here_res = set(), set()
        for lit, _sid, k in prog.facts:
            a = lit.atom
            if not k and a.args and (len(a.args) == 1 or a.pred in RESIDENCE_PREDS):
                here.add(a.args[0])
            if not k and len(a.args) == 2 and a.pred in RESIDENCE_PREDS:
                here_res.add(a.args[0])
        here_roles = defaultdict(set)
        for lit, _sid, k in prog.facts:
            if not k and len(lit.atom.args) == 1:
                here_roles[lit.atom.args[0]].add(lit.atom.pred)
        here_things = {p for p, rs in here_roles.items()
                       if set(p.split("_")[1:]) & {w for r in rs for w in r.split("_")}}
        rn = {}
        for c in here:
            if "_" in c or c[:1].isupper() or c in self.persons:
                continue
            cands = self.name_candidates(c, extra=[x for x in here if x != c and x not in here_things])
            if len(cands) == 1:
                rn[c] = cands[0]
        return rn

    def explain(self, line: str) -> list:
        """Logbook 130: the sources that explain one statement given to the engine. A told statement: its latest
        source. The derived negation of a former residence: the superseded residence and the one that superseded it.
        The "one city at a time" negation (logbook 123): the current residence it comes from. [] if none is known.
        Read from the stored structures and events, never through a retrieval (retrievals update activations)."""
        key = _line_key(line)
        if self.line_src.get(key):
            return [self.line_src[key][-1]]
        evs = list(self.epi.events.values())
        told = [e for e in evs if not (e.metadata or {}).get("derived") and _line_key(e.content) == key
                and (e.metadata or {}).get("src") is not None]
        if told:                                   # a told residence: its current event, else its latest
            cur = [e for e in told if not e.metadata.get("superseded_by")] or told
            return [cur[-1].metadata["src"]]
        m = re.fullmatch(r"notlives_in\((\w+),(\w+)\)", key)
        if not m:
            return []
        s, c = m.groups()
        neg = [e for e in evs if (e.metadata or {}).get("derived") and _line_key(e.content) == key]
        live = [e for e in neg if not (e.metadata or {}).get("superseded_by")] or neg
        if live:
            return explain_event(self.epi, live[-1], "src")
        cur = [e for e in evs if (e.metadata or {}).get("relation") == "lives_in" and (e.metadata or {}).get("subject") == s
               and not (e.metadata or {}).get("derived") and not (e.metadata or {}).get("superseded_by")
               and (e.metadata or {}).get("value") != c]
        return [cur[-1].metadata.get("src")] if cur and cur[-1].metadata.get("src") is not None else []

    def path(self, a: str, b: str, trivial: bool) -> list:
        if trivial:
            parent, frontier = {a: None}, [a]
            for _ in range(3):
                nxt = []
                for x in frontier:
                    for y, i in self.adj.get(x, []):
                        if y not in parent:
                            parent[y] = (x, i)
                            nxt.append(y)
                frontier = nxt
            out, cur = [], b if b in parent else None
            while cur is not None and parent[cur] is not None:
                cur, i = parent[cur]
                out.insert(0, self.items[i])
            return out
        if self.reach:
            return self.reachable(a)
        try:
            paths = self.graph.find_paths(a, b, max_depth=3)
        except Exception:  # noqa: BLE001
            return []
        idx = []
        for p in paths:
            for x, y in zip(p, p[1:]):
                for nb, eid, _t in self.graph.get_node_neighbors(x):
                    if nb == y:
                        i = (getattr(self.graph.get_edge(eid), "properties", None) or {}).get("idx")
                        if i is not None and i not in idx:
                            idx.append(i)
        return [self.items[i] for i in idx]

    REACH_DEPTH = 6

    def reachable(self, a: str) -> list:
        """The statements on every outgoing link reachable from a, breadth first, through the graph engine (logbook 120)."""
        seen, frontier, idx = {a}, [a], []
        for _ in range(self.REACH_DEPTH):
            nxt = []
            for x in frontier:
                try:
                    nbs = self.graph.get_node_neighbors(x, direction="outgoing")
                except Exception:  # noqa: BLE001  (NodeNotFoundError: a name never stored)
                    continue
                for nb, eid, _t in nbs:
                    i = (getattr(self.graph.get_edge(eid), "properties", None) or {}).get("idx")
                    if i is not None and i not in idx:
                        idx.append(i)
                    if nb not in seen:
                        seen.add(nb)
                        nxt.append(nb)
            frontier = nxt
        return list(dict.fromkeys(self.items[i] for i in idx))

    def residence(self, goal: str, subject: str, trivial: bool) -> list:
        if trivial:
            vals = [v for s, v in self.live_log if s == subject]
            if not vals:
                return []
            return [f"lives_in({subject}, {vals[-1]})"] + [f"not lives_in({subject}, {v})" for v in dict.fromkeys(vals) if v != vals[-1]]
        found = [e.content for e in self.epi.retrieve_events(text=goal, max_results=4)]
        m = re.match(r"lives_in\((\w+),\s*(\w+)\)$", goal.strip())
        if self.reach and m:
            # Logbook 123: one city at a time. A current residence elsewhere, and nothing said of the city asked,
            # settles "no" (n°122: a work address in Paris left "Does Maya live in Paris?" unknown).
            s, c = m.groups()
            said = {x.replace(" ", "") for x in found}
            cur = [x for x in said if re.fullmatch(rf"lives_in\({s},(\w+)\)\.?", x)]
            if cur and f"lives_in({s},{c})" not in {x.rstrip(".") for x in said} \
                    and f"notlives_in({s},{c})" not in {x.rstrip(".") for x in said}:
                found.append(f"not lives_in({s}, {c})")
        return found

    def decide(self, question: str, trivial: bool = False, detail: bool = False) -> tuple:
        """(strict verdict, number of statements used); with detail=True also the goal and the statements (logbook 86)."""
        from grandnexus.nexus_logic import decide, parse
        g = goal_of(question)
        if g is None:
            return ("unknown", 0, "", []) if detail else ("unknown", 0)
        goal, start, end = g
        if self.names:                                       # logbook 176: the person as stored, or not decided
            who, amb = self.resolve(start)
            if amb:
                return ("unknown", 0, goal, []) if detail else ("unknown", 0)
            if who != start:
                goal = re.sub(rf"\b{start}\b", who, goal, count=1)
                start = who
        items = self.residence(goal, start, trivial) if end == "lives_in" else self.path(start, end, trivial)
        lines = list(dict.fromkeys(x if x.rstrip().endswith(".") else x + "." for x in items + self.global_rules))
        prog = parse("\n".join(lines + [f"? {goal}."]), require_anchor=False)
        ans = decide(prog, use_knowledge=False).answer
        return (ans, len(items), goal, lines) if detail else (ans, len(items))

    def decide_goal(self, prog, trivial: bool = False, detail: bool = False) -> tuple:
        """Strict verdict for the question line of a parsed program: a question read by the translator instead of the
        template (logbook 91). Same retrieval as decide(), for each literal of the question: residence through the
        episodic memory, anything else through the paths of the graph from the constant asked about to what is asked
        of it (for a universal question, from the condition's name to the conclusion's). The program's other
        statements are ignored: a question never writes into the memory."""
        from grandnexus.nexus_logic import decide, parse
        g = goal_of_program(prog)
        if g is None:
            return ("unknown", 0, "", []) if detail else ("unknown", 0)
        goal, lits, universal = g
        if self.names and not universal:                     # logbook 176: persons as stored, or not decided
            rn = {}
            for l in lits:
                if l.atom.args:
                    who, amb = self.resolve(str(l.atom.args[0]))
                    if amb:
                        return ("unknown", 0, goal, []) if detail else ("unknown", 0)
                    if who != str(l.atom.args[0]):
                        rn[str(l.atom.args[0])] = who
            if rn:
                lits = [_rename(l, rn) for l in lits]
                for a, b in rn.items():
                    goal = re.sub(rf"\b{a}\b", b, goal)
        items: list = []
        if universal:
            found = self.path(lits[0].atom.pred, lits[-1].atom.pred, trivial)
            items += [x for x in found if x not in items]
        else:
            for l in lits:
                a = l.atom
                args = [str(x) for x in a.args]
                if a.pred == "lives_in" and len(args) == 2:
                    found = self.residence(str(a), args[0], trivial)
                elif len(args) == 1:
                    found = self.path(args[0], a.pred, trivial)
                elif len(args) == 2:
                    found = self.path(args[0], args[1], trivial)
                else:
                    found = []
                items += [x for x in found if x not in items]
        lines = list(dict.fromkeys(x if x.rstrip().endswith(".") else x + "." for x in items + self.global_rules))
        ans = decide(parse("\n".join(lines + [f"? {goal}."]), require_anchor=False), use_knowledge=False).answer
        return (ans, len(items), goal, lines) if detail else (ans, len(items))
