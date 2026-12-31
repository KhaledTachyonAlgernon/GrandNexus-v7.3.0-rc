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


RESOURCE_NOTE = "fact limit"                                # nexus_logic Engine.answer's note when it overflowed


def check_state(answer: str, note) -> str:
    """Logbook 249 (S0): a consistency check's tri-state reading of the engine's verdict. The engine answers 'unknown'
    with the note 'fact limit ... reached' BEFORE looking at contradictions: such a check is undetermined, never a
    certificate of consistency (the production cap is not changed)."""
    if answer == "contradictory":
        return "contradictory"
    return "undetermined" if RESOURCE_NOTE in (note or "") else "consistent"


def unknown_reason(answer: str, note) -> str | None:
    """Logbook 249 (S0): 'resource_limit' for an unknown caused by the engine's fact limit; None for a logical one."""
    return "resource_limit" if answer == "unknown" and RESOURCE_NOTE in (note or "") else None


def verdict_note(items: list, goal: str) -> tuple:
    """verdict() with the engine's note: (answer, note) (logbook 249)."""
    from grandnexus.nexus_logic.bridge import verdict_from_atoms
    facts = [it[1] for it in items if it[0] == "fact"]
    univs = [it for it in items if it[0] == "univ"]
    inds = []
    for a in facts + [goal]:
        m = ATOM.match(a)
        if m and m.group(3) not in inds:
            inds.append(m.group(3))
    rules = [{"if": f"is({i},{u[1]})", "then": u[3].proposition(i)} for i in inds for u in univs]
    v = verdict_from_atoms(facts, rules, [goal], use_knowledge=False)
    return v.answer, v.note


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


def path_idx(graph, a: str, b: str, depth: int = 3) -> list:
    """Logbook 197: the graph retrieval shared by both memories. The item indices (edge property idx) on the paths of
    at most `depth` links from a to b, in path order, deduplicated (Structured.path_graph_idx and Memory.path before
    logbook 197, unchanged)."""
    try:
        paths = graph.find_paths(a, b, max_depth=depth)
    except Exception:  # noqa: BLE001
        return []
    idx = []
    for p in paths:
        for x, y in zip(p, p[1:]):
            for nb, eid, _t in graph.get_node_neighbors(x):
                if nb == y:
                    i = (getattr(graph.get_edge(eid), "properties", None) or {}).get("idx")
                    if i is not None and i not in idx:
                        idx.append(i)
    return idx


def reach_idx(graph, a: str, depth: int) -> list:
    """Logbook 197: retrieval by reach, shared by both memories (Memory.reachable of logbook 120, unchanged): the
    item indices on every outgoing link reachable from a, breadth first, at most `depth` links."""
    seen, frontier, idx = {a}, [a], []
    for _ in range(depth):
        nxt = []
        for x in frontier:
            try:
                nbs = graph.get_node_neighbors(x, direction="outgoing")
            except Exception:  # noqa: BLE001  (NodeNotFoundError: a name never stored)
                continue
            for nb, eid, _t in nbs:
                i = (getattr(graph.get_edge(eid), "properties", None) or {}).get("idx")
                if i is not None and i not in idx:
                    idx.append(i)
                if nb not in seen:
                    seen.add(nb)
                    nxt.append(nb)
        frontier = nxt
    return idx


REBUILD_MODES = ("per_write", "grouped")       # logbook 254


def _rebuild_mode(mode: str) -> str:
    if mode not in REBUILD_MODES:
        raise ValueError(f"premise_rebuild must be one of {REBUILD_MODES}, not {mode!r}")
    return mode


class PremiseIndex:
    """Logbook 236-237 (experimental, opt-in): premise selection for a closed category question, directed by the
    question and by the signs, plus a consistency registry kept at write time.

    Premises are clauses. A fact is a ground literal (pos, pred, args); a rule of the fragment is a clause of unary
    literals on one variable [(pos, pred), ...] ("Every a is b" = [(False, a), (True, b)], "No a is b" =
    [(False, a), (False, b)], "a & b => c" = [(False, a), (False, b), (True, c)], NX "not b => c" = [(True, b),
    (True, c)]). A rule outside the fragment (several variables, binary atoms) is kept as a key and its predicates are
    marked: a selection that touches one of them falls back to every active premise (route fallback_fragment).

    select(person, category): the connection closure from {q(p)} and {not q(p)}: for each literal to process, one
    index access returns the premises that hold its complement (the person's facts, the rules grounded on the
    person); each one is kept and its other literals are processed in turn; cycles end on processed literals. When the
    premises are consistent, a linear refutation with set of support {not q(p)} (or {q(p)}) only uses premises of this
    closure (completeness of SOS linear resolution when the rest is satisfiable), so the engine decides the same yes /
    no on the closure as on everything.

    Consistency registry: when a premise C is added (and no witness is held yet), the closure from C's own literals
    (for a rule: on every known individual and on one fresh individual) is given to the reference engine through
    `check(keys, goal)`, unless it is trivially satisfiable (every clause has a positive literal, or every clause a
    negative one). If the engine finds it contradictory, its keys are the witness: every later selection forwards
    them, so the engine itself answers 'contradictory' and cites (global contradiction kept, logbook 236 R1). The
    registry depends on the premises only, never on a question. Retraction and load replay the journal, so the index
    is rebuilt."""

    FRESH = "zz_fresh_individual"

    def __init__(self, check, fresh: bool = True) -> None:
        self.check, self.fresh = check, fresh
        self.lits: dict = {}                      # key -> ("fact", [ground literal]) or ("rule", [(pos, pred)])
        self.facts: dict = defaultdict(list)       # ground literal -> fact keys
        self.rules: dict = defaultdict(list)       # (pos, pred) -> rule keys
        self.order: list = []                      # keys in telling order
        self.individuals: list = []
        self.out_preds: set = set()                # predicates of rules outside the fragment
        self.witness: list = []                    # keys of a contradictory closure, [] if none found
        self.witness_kind = None                   # "closure" or "exhaustive" (logbook 238)
        self.undetermined: list = []               # logbook 249 (S0): (key, reason) of every incomplete check, sticky
        self.synced = 0                            # logbook 249 (S0g): premises of the memory this index has seen
        self.write = {"adds": 0, "engine_checks": 0, "premises_checked": 0, "index_accesses": 0,
                      "exhaustive_checks": 0, "undetermined_checks": 0, "seconds": 0.0}
        self.rebuilding = False                    # logbook 254 (step 3): per-add checks suspended until final_check
        self.merge_risk: set = set()               # logbook 257 (F3): reasons the engine may merge stored constants
        self.final = None                          # logbook 254: the last final check (route, reason, checks, outcome)

    # ---- logbook 249 (S0): three-state registry
    @property
    def state(self) -> str:
        """contradiction_established (a witness the engine verified contradictory) > undetermined (a check was
        incomplete: never certified, and no later write clears it; only a rebuild from the journal re-checks
        everything) > consistent_verified."""
        if self.witness:
            return "contradiction_established"
        return "undetermined" if self.undetermined else "consistent_verified"

    def _check(self, keys, lit) -> str:
        """The check's tri-state answer; a legacy boolean check (True = contradictory) is read as before."""
        r = self.check(keys, lit)
        if r is True or r == "contradictory":
            return "contradictory"
        if r is False or r == "consistent":
            return "consistent"
        return "undetermined"

    # ---- writes
    @staticmethod
    def merge_reason(arg: str):
        """Logbook 257 (F3): a stored constant the index cannot treat as its own individual. The engine unions every
        typical_x with x (core.Engine._build, merge_typical); a variable-looking constant is not an individual."""
        if arg.startswith("typical_"):
            return "typical_constant"
        if arg[:1].isupper() or arg[:1] == "_":
            return "variable_in_fact"
        return None

    def add_fact(self, key, lit: tuple) -> None:
        self._new(key, ("fact", [lit]))
        for a in lit[2]:
            r = self.merge_reason(a)
            if r:
                self.merge_risk.add(r)
        self.facts[lit].append(key)
        if len(lit[2]) == 1 and lit[2][0] not in self.individuals:
            self.individuals.append(lit[2][0])
        self._consistency(key)

    def add_rule(self, key, lits: list) -> None:
        self._new(key, ("rule", list(lits)))
        for l in dict.fromkeys(lits):
            self.rules[l].append(key)
        self._consistency(key)

    def forget(self, key) -> bool:
        """Logbook 355: a fact that no longer holds (a replaced residence) leaves the index. Removing a premise from a
        verified consistent set keeps it consistent; with a witness or an incomplete check the registry says nothing
        about what is left: False, the caller rebuilds the index. `synced` still counts the fact as seen."""
        if self.witness or self.undetermined:
            return False
        kind, lits = self.lits.get(key, (None, None))
        if kind == "fact":
            self.facts[lits[0]] = [k for k in self.facts[lits[0]] if k != key]
            self.order.remove(key)
            del self.lits[key]
        return True

    def add_other(self, key, preds) -> None:
        """A rule outside the fragment: its predicates make a selection fall back to every premise."""
        self._new(key, ("other", []))
        self.out_preds.update(preds)
        self._consistency(key)

    def _new(self, key, entry) -> None:
        if key not in self.lits:
            self.order.append(key)
        self.lits[key] = entry

    # ---- logbook 254 (step 3): grouped rebuild (opt-in, Memory.rebuild / Structured.rebuild = "grouped")
    def begin_rebuild(self) -> None:
        """Every premise is re-indexed with its per-add check suspended; until final_check() completes the registry is
        'undetermined' (a selection then takes the full route), so nothing is certified from an unchecked state."""
        self.rebuilding = True
        self.undetermined.append((None, "rebuild_in_progress"))

    def final_route(self) -> tuple:
        """("closure", None) when the fragment's coverage is established, else ("exhaustive_fallback", reason)."""
        if self.out_preds:
            return "exhaustive_fallback", "out_of_fragment"
        if self.merge_risk:                                    # logbook 257 (F3)
            return "exhaustive_fallback", sorted(self.merge_risk)[0]
        for key in self.order:
            kind, lits = self.lits[key]
            if kind != "fact":
                continue
            for a in lits[0][2]:
                if a.startswith("typical_"):
                    return "exhaustive_fallback", "typical_constant"      # engine merge_typical: x and typical_x merge
                if a[:1].isupper() or a[:1] == "_":
                    return "exhaustive_fallback", "variable_in_fact"
        return "closure", None

    def final_check(self) -> dict:
        """ONE global check of the rebuilt index (logbook 254). Closure route: (1) the rules alone on the fresh
        individual, (2) for every individual the connection closure from all its unary facts, (3) every non-unary fact
        whose complement is stored. With one-variable unary rules the ground clauses split by individual into sets with
        disjoint atoms (plus the non-unary facts, which no fragment rule touches); when the rules alone are satisfiable a
        refutation with set of support = an individual's facts only uses premises of their connection closure (n°236),
        so the closure route is exact; every check is sound (monotone engine). Exhaustive fallback (labelled): the same
        checks, then one engine check on every active premise if no witness was found. An incomplete check leaves the
        registry 'undetermined' (S0); 'rebuild_in_progress' is removed only here."""
        import time
        t = time.perf_counter()
        route, reason = self.final_route()
        out = {"route": route, "reason": reason, "engine_checks": 0, "trivial": 0, "parts": 0}

        def run(keys, lit, label):
            out["engine_checks"] += 1
            self.write["engine_checks"] += 1
            self.write["premises_checked"] += len(keys)
            if label == "exhaustive":
                self.write["exhaustive_checks"] += 1
            r = self._check(keys, lit)
            if r == "contradictory":
                self.witness, self.witness_kind = list(keys), "exhaustive" if label == "exhaustive" else "closure"
            elif r == "undetermined":
                self.write["undetermined_checks"] += 1
                self.undetermined.append((None, f"{label}_check_incomplete"))
            return r

        def trivial(clauses):
            return all(any(l[0] for l in c) for c in clauses) or all(any(not l[0] for l in c) for c in clauses)

        def reduce(inst):
            """Pure-literal elimination (satisfiability-preserving): drop every instance holding a literal whose
            complement no remaining instance holds; what is left is checked (or is trivially satisfiable)."""
            cl = {x: self._ground(*x) for x in inst}
            while True:
                held = {l for c in cl.values() for l in c}
                drop = [x for x, c in cl.items() if any((not l[0], l[1], l[2]) not in held for l in c)]
                if not drop:
                    return [x for x in inst if x in cl]
                for x in drop:
                    del cl[x]

        if not self.witness:
            inst = reduce([(k, self.FRESH) for k in self.order if self.lits[k][0] == "rule"])
            clauses = [self._ground(k, i) for k, i in inst]
            out["parts"] += 1
            if inst and not trivial(clauses):
                run([k for k, _i in inst], clauses[0][0], "closure")
            else:
                out["trivial"] += 1
        if not self.witness:
            by_ind, other = {}, []
            for k in self.order:
                kind, lits = self.lits[k]
                if kind != "fact":
                    continue
                lit = lits[0]
                if len(lit[2]) == 1:
                    by_ind.setdefault(lit[2][0], []).append((k, lit))
                elif lit[0]:
                    other.append((k, lit))
            for ind, fs in by_ind.items():
                out["parts"] += 1
                st = self._stats()
                start = list(dict.fromkeys(l for _k, l in fs))
                inst = [(k, None) for k, _l in fs]
                seen = set(inst)
                for x in self._closure(start, st):
                    if x not in seen:
                        seen.add(x)
                        inst.append(x)
                self.write["index_accesses"] += st["index_accesses"]
                inst = reduce(inst)
                clauses = [self._ground(k, i) for k, i in inst]
                if not inst or trivial(clauses):
                    out["trivial"] += 1
                    continue
                goal = next((c[0] for c in clauses if len(c) == 1), clauses[0][0])
                if run(list(dict.fromkeys(k for k, _i in inst)), goal, "closure") == "contradictory":
                    break
            if not self.witness:
                for k, lit in other:
                    comp = self.facts.get((False, lit[1], lit[2]), [])
                    if comp:
                        out["parts"] += 1
                        if run([k] + list(comp), lit, "closure") == "contradictory":
                            break
        if not self.witness and route == "exhaustive_fallback":
            run(list(self.order), (True, "zz_probe", (self.FRESH,)), "exhaustive")
        self.rebuilding = False
        self.undetermined = [u for u in self.undetermined if u[1] != "rebuild_in_progress"]
        out["outcome"] = self.state
        out["seconds"] = time.perf_counter() - t
        self.write["seconds"] += out["seconds"]
        self.final = out
        return out

    def _consistency(self, key) -> None:
        import time
        t = time.perf_counter()
        self.write["adds"] += 1
        if self.rebuilding:                                    # logbook 254: grouped rebuild, checked once at the end
            self.write["seconds"] += time.perf_counter() - t
            return
        kind, lits = self.lits[key]
        if not self.witness and kind != "other":
            if kind == "fact":
                starts = [(lits, None)]
            else:
                inds = self.individuals + ([self.FRESH] if self.fresh else [])
                starts = [([(p, q, (i,)) for p, q in lits], i) for i in inds]
            for ground, ind in starts:
                st = self._stats()
                inst = self._closure(ground, st, first=(key, ind))
                self.write["index_accesses"] += st["index_accesses"]
                clauses = [self._ground(k, i) for k, i in inst]
                if all(any(l[0] for l in c) for c in clauses) or all(any(not l[0] for l in c) for c in clauses):
                    continue                                   # trivially satisfiable: no engine call
                keys = list(dict.fromkeys(k for k, _i in inst))
                g = ground[0]
                self.write["engine_checks"] += 1
                self.write["premises_checked"] += len(keys)
                r = self._check(keys, g)
                if r == "contradictory":
                    self.witness, self.witness_kind = keys, "closure"
                    break
                if r == "undetermined":                        # logbook 249 (S0): an incomplete check certifies nothing
                    self.write["undetermined_checks"] += 1
                    self.undetermined.append((key, "closure_check_incomplete"))
        if not self.witness and (self.out_preds or self.merge_risk):
            # Logbook 257 (F3): also while a stored constant may be merged by the engine (typical_x / x).
            # Logbook 238 (Dot's counterexample): a rule outside the fragment (binary atoms, several variables) can make
            # a component independent of the question contradictory, and the closure cannot follow it. Conservative
            # and labelled: while such a rule is stored, every write checks ALL active premises with the engine; a
            # contradiction makes every premise the witness (kind "exhaustive"), so a selection forwards everything.
            keys = list(self.order)
            self.write["engine_checks"] += 1
            self.write["exhaustive_checks"] += 1
            self.write["premises_checked"] += len(keys)
            r = self._check(keys, (True, "zz_probe", (self.FRESH,)))
            if r == "contradictory":
                self.witness, self.witness_kind = keys, "exhaustive"
            elif r == "undetermined":                          # logbook 249 (S0)
                self.write["undetermined_checks"] += 1
                self.undetermined.append((key, "exhaustive_check_incomplete"))
        self.write["seconds"] += time.perf_counter() - t

    # ---- reads
    def _ground(self, key, ind) -> list:
        kind, lits = self.lits[key]
        return lits if kind == "fact" else [(p, q, (ind,)) for p, q in lits]

    @staticmethod
    def _stats() -> dict:
        return {"index_accesses": 0, "visits": 0, "examined": set(), "fragment": False, "budget": False}

    def _closure(self, start: list, st: dict, first=None, budget=None) -> list:
        """Premise instances (key, individual or None) reached from the literals `start` (see the class docstring)."""
        inst = [first] if first is not None else []
        seen_inst = set(inst)
        done, todo = set(), list(start)
        while todo:
            lit = todo.pop(0)
            if lit in done:
                continue
            done.add(lit)
            pos, pred, args = lit
            if pred in self.out_preds:
                st["fragment"] = True
            comp = (not pos, pred, args)
            st["index_accesses"] += 1
            for k in self.facts.get(comp, ()):
                st["visits"] += 1
                st["examined"].add(k)
                if (k, None) not in seen_inst:
                    seen_inst.add((k, None))
                    inst.append((k, None))
            if len(args) != 1:
                continue
            st["index_accesses"] += 1
            for k in self.rules.get((not pos, pred), ()):
                st["visits"] += 1
                st["examined"].add(k)
                if (k, args[0]) not in seen_inst:
                    seen_inst.add((k, args[0]))
                    inst.append((k, args[0]))
                # Logbook 352: a premise reached again through another of its literals is resolved on that one, so the
                # literal it was first reached by is now left to process (skipping it lost the reasoning by cases, and
                # could hide a contradiction from the write check); `done` ends the cycles
                for p2, q2 in self.lits[k][1]:
                    if (p2, q2) != (not pos, pred):
                        todo.append((p2, q2, args))
            if budget is not None and len(st["examined"]) > budget:
                st["budget"] = True
                break
        return inst

    def select(self, person: str, pred: str, budget=None, stored=None, everything=None, consts=None) -> tuple:
        """(keys to forward to the engine, route, counters) for the question pred(person). stored (logbook 249, S0g):
        the number of premises the memory holds now; if the index has not seen exactly them, nothing is certified.
        everything (logbook 257, F1): the keys of EVERY premise the memory holds, read from the memory's own store; every
        full route forwards them, never the index's own keys (which miss what the index has not seen). Desync is detected
        by count: the supported mutations of a store are append and reset + journal replay (retract, load).
        Logbook 259 (E1): everything may be a callable, evaluated only on a full route, so that an ordinary selection
        neither traverses nor materialises the store ('store_traversed' counts the store keys enumerated, apart from
        'forwarded'). (E2) consts: the question's constants (default: the person); one the engine may merge (typical_x)
        sends THIS question to the full route, without writing merge_risk or the registry."""
        st = self._stats()
        inst = self._closure([(True, pred, (person,)), (False, pred, (person,))], st, budget=budget)
        keys = list(dict.fromkeys(k for k, _i in inst))
        route = "selection"
        state = self.state
        if stored is not None and stored != self.synced and state != "contradiction_established":
            state = "undetermined"
            if not any(r == "index_out_of_sync" for _k, r in self.undetermined):
                self.undetermined.append((None, "index_out_of_sync"))
        def full():                                            # logbook 257 (F1), 259 (E1): evaluated on a full route only
            ev = everything() if callable(everything) else everything
            return list(ev) if ev is not None else list(self.order)

        qmerge = sorted({r for c in (consts if consts is not None else (person,)) for r in [self.merge_reason(c)] if r})
        if state == "undetermined":
            # logbook 249 (S0): no yes / no of the selection's own while a check is incomplete: every active premise
            # goes to the engine (the full route), whose own limit, if hit, is reported as resource_limit
            keys, route = full(), "fallback_undetermined"
        elif self.merge_risk or qmerge:                        # logbook 257 (F3), 259 (E2): the engine may merge constants
            keys, route = full(), "fallback_constant_merge"
        elif st["fragment"]:
            keys, route = full(), "fallback_fragment"
        elif st["budget"]:
            keys, route = full(), "budget_exhausted_full"
        elif self.witness_kind == "exhaustive":
            keys, route = full(), "contradiction_exhaustive"
        else:
            keys += [k for k in self.witness if k not in keys]
        traversed = 0 if route == "selection" else len(keys)
        for k in keys:                     # logbook 238 (C2): everything forwarded is read, so counted as examined
            if k not in st["examined"]:
                st["examined"].add(k)
                st["visits"] += 1
        return keys, route, {"route": route, "corpus": len(self.order), "forwarded": len(keys),
                             "store_traversed": traversed, "question_merge": qmerge,
                             "examined": len(st["examined"]), "visits": st["visits"],
                             "index_accesses": st["index_accesses"], "consistency_reads": 1,
                             "witness": len(self.witness), "witness_kind": self.witness_kind,
                             "registry_state": state,
                             "undetermined_reasons": sorted({r for _k, r in self.undetermined}),
                             "merge_risk": sorted(self.merge_risk),
                             "global_rules": sum(1 for k in keys if k in self.lits and self.lits[k][0] == "rule"
                                                 and not (len(self.lits[k][1]) == 2 and not self.lits[k][1][0][0]))
                                             + sum(1 for k in keys if k in self.lits and self.lits[k][0] == "other")}


def _move(mem, person: str, city: str, i, key, told: bool = True, conflict=None) -> None:
    """Logbook 355-357: a residence is told (told=True) or denied, stored at position i (None: a former residence, kept
    elsewhere). One city at a time (logbook 77) and the later telling wins: the tellings it replaces stop being premises
    of the questions about the present; the journal and the episodic memory keep them. `key(position)` is the premise's
    key in the index. conflict (logbook 360): the text that starts at this position both tells and denies this city; it
    has no order of its own (program lines), so neither replaces the other."""
    old, at = mem.lives.get(person, (None, []))
    if told:
        denials = mem.denied.pop((person, city), [])
        kept = [k for k in denials if conflict is not None and k >= conflict]
        if kept:
            mem.denied[person, city] = kept
        gone = (at if old != city else []) + [k for k in denials if k not in kept] + mem.formers.pop((person, city), [])
        mem.lives[person] = (city, (at if old == city else []) + [i])
    else:
        gone = [k for k in at if conflict is None or k < conflict] if old == city else []
        if gone and conflict is None:
            del mem.lives[person]
        elif gone:
            mem.lives[person] = (city, [k for k in at if k not in gone])
        if i is not None:
            mem.denied.setdefault((person, city), []).append(i)
    _retire(mem, gone, key)


def _retire(mem, gone: list, key) -> None:
    """The statements at these positions no longer hold: they leave the premises and the index."""
    mem.replaced.update(gone)
    if not gone or mem.pindex is None:
        return
    held = {key(k) for _c, at in mem.lives.values() for k in at} | {key(k) for d in (mem.denied, mem.formers) for at in d.values() for k in at}
    keys = dict.fromkeys(key(k) for k in gone)                  # the same line can still hold from another telling
    if held & set(keys) or not all([mem.pindex.forget(k) for k in keys]):
        mem.pindex = None                                       # rebuilt from what holds at the next question


def connected(statements: list, goal: tuple) -> tuple:
    """Logbook 362: (positions of the statements connected to the goal, the names they give as second arguments: the
    cities a residence can take). A statement is the list of its
    literals (predicate, arguments), a name in capitals being a variable; the goal is one literal, "*" standing for any
    name. From what is reached, every rule that mentions it brings in its other literals, in both directions, with no
    limit on the number of links and for any subject. A selection only: the engine decides on it."""
    def var(t):
        return t[:1].isupper() or t[:1] == "_"

    def fits(args, pattern):
        """The bindings of the literal's variables when it can match the pattern, else None."""
        bind = {}
        if len(args) != len(pattern):
            return None
        for t, v in zip(args, pattern):
            if not var(t):
                if v not in ("*", t):
                    return None
            elif bind.get(t, "*") == "*":
                bind[t] = v
            elif v not in ("*", bind[t]):
                return None
        return bind
    facts, rules = {}, {}
    for i, lits in enumerate(statements):
        for l in lits:
            (facts if len(lits) == 1 else rules).setdefault(l[0], []).append((i, l[1]))
    reached, todo, used = {goal}, [goal], set()
    while todo:
        pred, pattern = todo.pop()
        used.update(i for i, args in facts.get(pred, []) if fits(args, pattern) is not None)
        for i, args in rules.get(pred, []):
            bind = fits(args, pattern)
            if bind is None:
                continue
            used.add(i)
            for p, more in statements[i]:
                k = (p, tuple(bind.get(t, "*") if var(t) else t for t in more))
                if k not in reached:
                    reached.add(k)
                    todo.append(k)
    return sorted(used), {t for i in used for _p, args in statements[i] for t in args[1:] if not var(t)}


def residence_events(epi, relation: str, person: str) -> list:
    """The residence events of one person that hold: the current told one, then the negations of the former ones."""
    evs = [e for e in epi.events.values() if (e.metadata or {}).get("relation") == relation
           and (e.metadata or {}).get("subject") == person and not e.metadata.get("superseded_by")]
    return [e for e in evs if not e.metadata.get("derived")][-1:] + [e for e in evs if e.metadata.get("derived")]


TOLD_DENIAL = "told denial of the current value"


def _close(epi, episode, relation: str, person: str, city: str, content: str, **source) -> None:
    """Logbook 357: a told denial of the current city closes it, as a new city does (EpisodicMemory._supersede): the told
    events are superseded by the denial, recorded as the negation of a former value. Nothing when the city is not current."""
    held = [e for e in epi.events.values() if (e.metadata or {}).get("relation") == relation and e.metadata.get("subject") == person
            and e.metadata.get("value") == city and not e.metadata.get("derived") and not e.metadata.get("superseded_by")]
    if held:
        n = epi.add_event(episode, content, metadata={"derived": TOLD_DENIAL, "relation": relation,
                                                      "subject": person, "value": city, "negated": True,
                                                      "superseded_event": held[-1].event_id, **source})
        for e in held:
            e.metadata["superseded_by"] = n


class Structured:
    """The three structured pipelines, fed with the same extracted items."""

    REACH_DEPTH = 6                                             # as Memory.REACH_DEPTH (logbook 120)
    rebuild = "per_write"                                       # logbook 254: "per_write" (default) or "grouped"

    def __init__(self, reach: bool = False) -> None:
        """reach (logbook 197, opt-in, off by default): an "is" question retrieves every item reachable from the person
        in the graph (Memory's retrieval by reach, logbook 120) instead of the paths of at most 3 links to the name
        asked. False: the retrieval of logbook 79-196, unchanged."""
        from grandnexus.graph.graph_engine import InMemoryGraphEngine
        from grandnexus.memory import semantic as S
        self.reach = reach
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
        self.pindex = None                                      # logbook 237: PremiseIndex, built on first use
        self.lives: dict = {}                                   # logbook 355: person -> (current city, its item indices)
        self.replaced: set = set()                              # item indices of the residences no longer true
        self.denied: dict = {}                                  # logbook 357: (person, city) -> item indices of its denials
        self.formers: dict = {}                                 # told former residences: translator reader only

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
        m = ATOM.match(item[1]) if item[0] == "fact" else None
        if m and m.group(2) == "live":
            _move(self, m.group(3), m.group(4), i, lambda k: k, told=not m.group(1))
        if self.pindex is not None:
            self._index(i)
        if item[0] == "fact":
            m = ATOM.match(item[1])
            if not m:
                return
            neg, rel, a, b = m.groups()
            if rel == "live" and not neg:
                self.live_log.append((a, b))
                self.epi.add_event(self.episode, item[1], metadata={"subject": a, "relation": "live", "value": b, "idx": i})
                return
            if rel == "live":
                _close(self.epi, self.episode, "live", a, b, item[1], idx=i)      # logbook 357
            src, dst = a, b
        else:
            src, dst = item[1], item[2]
        self.adj[src].append((dst, i))
        self._node(src)
        self._node(dst)
        self.graph.add_edge(src, dst, "rel", properties={"idx": i})
        self.sem.add_relation(self.S.Relation(relation_id=str(uuid.uuid4()), source_concept_id=src,
                                              relation_type=self.S.RelationType.RELATED_TO, target_concept_id=dst, properties={"idx": i}))

    # ---- logbook 237: premise selection (opt-in, LivingMemory.premise_selection)
    def _index(self, i: int, idx=None) -> None:
        it = self.items[i]
        idx = self.pindex if idx is None else idx
        # logbook 355: every statement of this reader is about one subject, so a fact or a conclusion that is not a
        # category is the unary predicate "relation:object" of its subject ("can:swim", "live:in_riga", "sleep:")
        if it[0] == "fact":
            m = re.match(r"^(not )?(\w+)\((\w+)(?:,(\w+))?\)$", it[1])
            if m:
                neg, rel, a, b = m.groups()
                self._merge_risk(idx, (b,))                     # logbook 259 (E2): the category is an engine constant
                idx.add_fact(i, (not neg, b if rel == "is" else f"{rel}:{b or ''}", (a,)))
        elif it[0] == "univ":
            self._merge_risk(idx, (it[1], it[2]))               # logbook 259 (E2): both categories are constants
            c = it[3]
            head = it[2] if c.kind == "is" else f"{c.verb if c.kind == 'verb' else c.kind}:{it[2]}"
            idx.add_rule(i, [(False, it[1]), (not c.negated, head)])
        idx.synced += 1                     # logbook 249 (S0g); 259 (E3): counted only once indexed and checked

    @staticmethod
    def _merge_risk(idx, consts) -> None:
        """Logbook 259 (E2): a grammar category is an engine constant (bridge.lit), merged with x when it is typical_x;
        marked before the add, so that this very write already takes the labelled exhaustive check."""
        for c in consts:
            r = PremiseIndex.merge_reason(c) if isinstance(c, str) else None
            if r:
                idx.merge_risk.add(r)

    def _inconsistent(self, keys: list, lit: tuple) -> bool:
        return self._check_state(keys, lit) == "contradictory"

    def _check_state(self, keys: list, lit: tuple) -> str:
        """Logbook 249 (S0): contradictory / consistent / undetermined (the engine hit its fact limit)."""
        pos, pred, args = lit
        # a contradiction is reported whatever the goal: "zz_probe" only names the individual (logbook 355)
        goal = f"is({args[0]},{'zz_probe' if ':' in pred else pred})"
        ans, note = verdict_note([self.items[k] for k in keys], goal)
        return check_state(ans, note)

    def premise_index(self) -> "PremiseIndex":
        """The premise index, built from every stored item on first use (its cost is reported apart)."""
        if self.pindex is None:
            # logbook 257 (F2): built aside, installed only when complete (an interrupted build leaves no index)
            grouped = _rebuild_mode(self.rebuild) == "grouped"
            idx = PremiseIndex(self._check_state, fresh=False)            # grammar rules: a positive body only
            if grouped:
                idx.begin_rebuild()
            for i in range(len(self.items)):
                if i in self.replaced:
                    idx.synced += 1                             # logbook 355: seen, no longer a premise
                else:
                    self._index(i, idx)
            if grouped:
                idx.final_check()
            self.pindex = idx
        return self.pindex

    def premises(self) -> list:
        """Logbook 355: the item indices that still hold (every item but the residences a move replaced)."""
        return [i for i in range(len(self.items)) if i not in self.replaced]

    def select_idx(self, a: str, b: str, budget=None) -> tuple:
        """(item indices to give the engine, counters) for the question is(a,b)."""
        keys, _route, stats = self.premise_index().select(a, b, budget, stored=len(self.items),     # logbook 257 (F1),
                                                          everything=self.premises,       # 259 (E1: lazy,
                                                          consts=(a, b))                  # E2: category)
        return sorted(keys), stats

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
        """The indices of the items path_graph returns, in the same order (logbook 130); shared retrieval (logbook 197),
        by reach when the option is on."""
        idx = reach_idx(self.graph, a, self.REACH_DEPTH) if self.reach else path_idx(self.graph, a, b)
        return [i for i in idx if i not in self.replaced]       # logbook 357: a denial taken back is not a premise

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

    def _literals(self, i: int) -> list:
        """An item as connected() reads it: a category is the predicate "is:category" of its subject."""
        it = self.items[i]

        def lit(rel, a, b):
            return (rel, (a, b)) if rel == "live" else (f"{rel}:{b or ''}", (a,))
        if it[0] == "univ":
            c = it[3]
            return [(f"is:{it[1]}", ("X",)), lit(c.verb if c.kind == "verb" else c.kind, "X", it[2])]
        m = re.match(r"^(?:not )?(\w+)\((\w+)(?:,(\w+))?\)$", it[1])
        return [lit(*m.groups())] if m else []

    def residence_proof(self, person: str, events=()) -> tuple:
        """Logbook 360-362: (items, their explanations, the cities they establish) for every question about where the
        person lives: the residence events, and every active statement connected to it. Two established cities meet "one
        city at a time" (logbook 77): the items then hold the conflict, whatever the city asked."""
        keep = self.premises()
        used, names = connected([self._literals(i) for i in keep], ("live", (person, "*")))
        out = {}
        for i in (keep[k] for k in used):
            out[self.items[i] if self.items[i][0] == "fact" else i] = (self.items[i], [i])
        for e in [*(e for e in events if (e.metadata or {}).get("subject") == person), *residence_events(self.epi, "live", person)]:
            out.setdefault(("fact", e.content), (("fact", e.content), self.event_items(e)))
        items, expl = [x for x, _e in out.values()], [e for _x, e in out.values()]
        now = self.lives.get(person)
        cities = sorted(names | ({now[0]} if now else set()))
        found = [c for c in cities if verdict(items, f"live({person},{c})") == "yes"]
        if len(found) > 1:
            why = [i for k in verdict_support(items, f"live({person},{found[0]})")[1] for i in expl[k]]
            items, expl = items + [("fact", f"not live({person},{found[1]})")], expl + [why]
        return items, expl, found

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

    rebuild = "per_write"                          # logbook 254: "per_write" (default) or "grouped"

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
        self.statements: list = []                 # logbook 237: (line, literal or rule) of every stored statement
        self.pindex = None                         # logbook 237: PremiseIndex, built on first use
        self.lives: dict = {}                      # logbook 355: person -> (current city, its positions in statements)
        self.replaced: set = set()                 # positions in statements of the residences no longer true
        self.denied: dict = {}                     # logbook 357: (person, city) -> positions of its denials
        self.because: dict = {}                    # logbook 362: a "one city at a time" line -> the proof it comes from
        self.formers: dict = {}                    # logbook 360: (person, city) -> positions of its told former residences
        self.last_note = None                      # logbook 249 (S0): the engine's note of the last selected decision
        self.selection, self.budget = False, None  # logbook 237: set by LivingMemory.premise_selection (opt-in)
        self.last_selection = None                 # counters of the last selection (logbook 236 R3)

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
        start, said = len(self.statements), {(l.neg, tuple(rn.get(x, x) for x in l.atom.args)) for l, _s, k in prog.facts
                                             if not k and l.atom.pred == "lives_in"}
        for lit, sid, knowledge in prog.facts:
            if knowledge:
                continue
            lit = _rename(lit, rn)
            a = lit.atom
            both = a.pred == "lives_in" and {(True, tuple(a.args)), (False, tuple(a.args))} <= said    # logbook 360
            self._statement(str(lit), lit, start if both else None)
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
                    self.formers.setdefault(tuple(a.args), []).append(len(self.statements) - 1)
                else:                                        # logbook 360: nor is it a premise about the present
                    _retire(self, [len(self.statements) - 1], self._line)
            elif a.pred == "lives_in" and len(a.args) == 2 and not lit.neg:
                self.live_log.append((a.args[0], a.args[1]))
                self.epi.add_event(self.episode, str(lit), metadata={"subject": a.args[0], "relation": "lives_in", "value": a.args[1],
                                                                     "src": src(sid)})
            elif len(a.args) == 1:
                self._edge(a.args[0], a.pred, str(lit), src(sid))
            elif len(a.args) == 2:
                if a.pred == "lives_in" and not both and not lit.vars():      # logbook 357: a told denial closes the current city
                    _close(self.epi, self.episode, "lives_in", a.args[0], a.args[1], str(lit), src=src(sid))
                self._edge(a.args[0], a.args[1], str(lit), src(sid))
        for r in prog.rules:
            if r.knowledge:
                continue
            if rn:
                r = replace(r, body=tuple(_rename(b, rn) for b in r.body), head=_rename(r.head, rn))
            self._statement(str(r), r)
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

    # ---- logbook 237: premise selection (opt-in, LivingMemory.premise_selection)
    def _line(self, k: int) -> str:
        return self.statements[k][0]

    def _statement(self, line: str, x, conflict=None) -> None:
        line = line if line.rstrip().endswith(".") else line + "."
        self.statements.append((line, x))
        if hasattr(x, "atom") and x.atom.pred == "lives_in" and len(x.atom.args) == 2 and not x.vars():
            _move(self, str(x.atom.args[0]), str(x.atom.args[1]), len(self.statements) - 1, self._line, told=not x.neg,
                  conflict=conflict)
        if self.pindex is not None:
            self._index(line, x)

    def _index(self, line: str, x, idx=None) -> None:
        idx = self.pindex if idx is None else idx
        self._index_one(line, x, idx)
        idx.synced += 1                     # logbook 249 (S0g); 259 (E3): counted only once indexed and checked

    def _index_one(self, line: str, x, idx) -> None:
        if hasattr(x, "atom"):                                # a fact
            idx.add_fact(line, (not x.neg, x.atom.pred, tuple(str(a) for a in x.atom.args)))
            return
        lits = list(x.body) + [x.head]
        var = {str(l.atom.args[0]) for l in lits if len(l.atom.args) == 1}
        if all(len(l.atom.args) == 1 and str(l.atom.args[0])[:1].isupper() for l in lits) and len(var) == 1:
            idx.add_rule(line, [(b.neg, b.atom.pred) for b in x.body]
                         + [(not x.head.neg, x.head.atom.pred)])
        else:
            idx.add_other(line, {l.atom.pred for l in lits})
            for a in (str(t) for l in lits for t in l.atom.args):    # logbook 257 (F3): a constant the engine may merge
                if a.startswith("typical_"):
                    idx.merge_risk.add("typical_constant")

    def _inconsistent(self, keys: list, lit: tuple) -> bool:
        return self._check_state(keys, lit) == "contradictory"

    def _check_state(self, keys: list, lit: tuple) -> str:
        """Logbook 249 (S0): contradictory / consistent / undetermined (the engine hit its fact limit)."""
        from grandnexus.nexus_logic import decide, parse
        pos, pred, args = lit
        goal = f"{pred}({', '.join(args)})"
        prog = parse("\n".join(list(keys) + [f"? {goal}."]), require_anchor=False)
        v = decide(prog, use_knowledge=False)
        return check_state(v.answer, v.note)

    def premise_index(self) -> "PremiseIndex":
        """The premise index, built from every stored statement on first use (its cost is reported apart)."""
        if self.pindex is None:
            # logbook 257 (F2): built aside, installed only when complete (an interrupted build leaves no index)
            grouped = _rebuild_mode(self.rebuild) == "grouped"
            idx = PremiseIndex(self._check_state, fresh=True)
            if grouped:
                idx.begin_rebuild()
            for k, (line, x) in enumerate(self.statements):
                if k in self.replaced:
                    idx.synced += 1                # logbook 355: seen, no longer a premise
                else:
                    self._index(line, x, idx)
            if grouped:
                idx.final_check()
            self.pindex = idx
        return self.pindex

    def premises(self) -> list:
        """Logbook 355: the stored lines that still hold (every statement but the residences a move replaced)."""
        return [l for k, (l, _x) in enumerate(self.statements) if k not in self.replaced]

    def _select_lines(self, goal: str):
        """The lines to give the engine for a ground unary goal (pred(person) or not pred(person)) when the option is
        on, else None (the retrieval of logbook 82-236)."""
        m = re.fullmatch(r"\s*(not\s+)?(\w+)\(\s*([a-z0-9_]\w*)\s*\)\s*", goal)
        if not self.selection or not m or m.group(2) in RESIDENCE_PREDS:
            self.last_selection = None
            return None
        keys, _route, stats = self.premise_index().select(m.group(3), m.group(2), self.budget,
                                                         stored=len(self.statements),      # logbook 257 (F1); 259
                                                         everything=lambda: dict.fromkeys(self.premises()))
        self.last_selection = stats
        return list(keys)

    def add_former(self, person: str, city: str, src=None) -> None:
        """Logbook 176: a told former residence. Not a superseded current value (nothing closes it), so it is stored
        directly as the negation it means, marked former, with its own source."""
        n = self.epi.add_event(self.episode, f"not lives_in({person}, {city})",
                               metadata={"derived": "told former residence", "former": True, "negated": True,
                                         "relation": "lives_in", "subject": person, "value": city, "src": src})
        for e in self.epi.events.values():                   # logbook 357: told as current before, left since
            md = e.metadata or {}
            if (md.get("relation"), md.get("subject"), md.get("value")) == ("lives_in", person, city) \
                    and not md.get("derived") and not md.get("superseded_by"):
                md["superseded_by"] = n
        _move(self, person, city, None, self._line, told=False)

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
        A told denial that still stands (logbook 357, 360): itself, not the residence it ended.
        Read from the stored structures and events, never through a retrieval (retrievals update activations)."""
        key = _line_key(line)
        if key in self.because:
            return [s for x in self.because[key] for s in self.explain(x)]
        evs = list(self.epi.events.values())
        m = re.fullmatch(r"notlives_in\((\w+),(\w+)\)", key)
        now = [e for e in evs if m and not self.denied.get(m.groups()) and (e.metadata or {}).get("derived")
               and not e.metadata.get("superseded_by") and _line_key(e.content) == key]
        if now:                                    # logbook 357: why it is so now, not an earlier denial since taken back
            return explain_event(self.epi, now[-1], "src")
        if self.line_src.get(key):
            return [self.line_src[key][-1]]
        told = [e for e in evs if not (e.metadata or {}).get("derived") and _line_key(e.content) == key
                and (e.metadata or {}).get("src") is not None]
        if told:                                   # a told residence: its current event, else its latest
            cur = [e for e in told if not e.metadata.get("superseded_by")] or told
            return [cur[-1].metadata["src"]]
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
        found = self.reachable(a) if self.reach else [self.items[i] for i in path_idx(self.graph, a, b)]   # logbook 197
        dead = {_line_key(self._line(k)) for k in self.replaced} - {_line_key(self._line(k)) for ks in self.denied.values() for k in ks}
        return [x for x in found if _line_key(x) not in dead] if dead else found     # logbook 357: a denial taken back

    def residence_proof(self, person: str, lines=()) -> tuple:
        """Logbook 360-362: (lines, the cities they establish) for every question about where the person lives: the lines
        given, the residence events, and every active statement connected to it, the rules without a selection of their own
        (global_rules) included. Two established cities meet "one city at a time" (logbook 77): the lines then hold the
        conflict, whatever the city asked."""
        from grandnexus.nexus_logic import decide, parse
        live = [x for k, x in enumerate(self.statements) if k not in self.replaced]
        used, names = connected([[(l.atom.pred, tuple(l.atom.args)) for l in ([*x.body, x.head] if hasattr(x, "head") else [x])]
                                   for _line, x in live], ("lives_in", (person, "*")))
        out = {}
        for x in [*lines, *(e.content for e in residence_events(self.epi, "lives_in", person)),
                  *(live[k][0] for k in used), *self.global_rules]:
            out.setdefault(_line_key(x), x.rstrip().rstrip(".") + ".")
        out, now = list(out.values()), self.lives.get(person)
        cities = sorted(names | ({now[0]} if now else set()))
        proofs = {c: decide(parse("\n".join(out + [f"? lives_in({person}, {c})."]), require_anchor=False), use_knowledge=False)
                  for c in cities}
        found = [c for c in cities if proofs[c].answer == "yes"]
        if len(found) > 1:
            self._one_city(out, person, found[1], proofs[found[0]])
        return out, found, proofs

    def _one_city(self, lines: list, person: str, city: str, proof) -> None:
        """Adds "not in this city", because of the proof of another one, which explain() then cites."""
        new = f"not lives_in({person}, {city})."
        self.because[_line_key(new)] = [lines[int(sid[1:]) - 1] for sid in proof.used if sid[1:].isdigit() and int(sid[1:]) <= len(lines)]
        lines.append(new)

    REACH_DEPTH = 6

    def reachable(self, a: str) -> list:
        """The statements on every outgoing link reachable from a, breadth first, through the graph engine (logbook 120);
        shared retrieval (logbook 197)."""
        return list(dict.fromkeys(self.items[i] for i in reach_idx(self.graph, a, self.REACH_DEPTH)))

    def residence(self, goal: str, subject: str, trivial: bool) -> list:
        if trivial:
            vals = [v for s, v in self.live_log if s == subject]
            if not vals:
                return []
            return [f"lives_in({subject}, {vals[-1]})"] + [f"not lives_in({subject}, {v})" for v in dict.fromkeys(vals) if v != vals[-1]]
        found = [e.content for e in self.epi.retrieve_events(text=goal, max_results=4)]
        m = re.match(r"lives_in\((\w+),\s*(\w+)\)$", goal.strip())
        own = [x for x in found if m and _line_key(x).removeprefix("not").startswith(f"lives_in({m.group(1)},")]
        return self.residence_lines(*m.groups(), own) if m else found        # other people's events are not evidence here

    def residence_lines(self, person: str, city: str, found=()) -> list:
        """What the engine reads for "does the person live in the city" (logbook 362). Logbook 123: once one other city is
        established, a city nothing settles is "no" (n°122: a work address in Paris left "Does Maya live in Paris?"
        unknown)."""
        from grandnexus.nexus_logic import decide, parse
        lines, cities, proofs = self.residence_proof(person, found)
        if self.reach and len(cities) == 1 and city not in cities and decide(
                parse("\n".join(lines + [f"? lives_in({person}, {city})."]), require_anchor=False), use_knowledge=False).answer == "unknown":
            self._one_city(lines, person, city, proofs[cities[0]])
        return lines

    def decide(self, question: str, trivial: bool = False, detail: bool = False) -> tuple:
        """(strict verdict, number of statements used); with detail=True also the goal and the statements (logbook 86)."""
        from grandnexus.nexus_logic import decide, parse
        g = goal_of(question)
        if g is None:
            return ("unknown", 0, "", []) if detail else ("unknown", 0)
        goal, start, end = g
        self.because = {}
        if self.names:                                       # logbook 176: the person as stored, or not decided
            who, amb = self.resolve(start)
            if amb:
                return ("unknown", 0, goal, []) if detail else ("unknown", 0)
            if who != start:
                goal = re.sub(rf"\b{start}\b", who, goal, count=1)
                start = who
        sel = None if trivial else self._select_lines(goal)
        if sel is not None:                                  # logbook 237: premise selection (opt-in)
            items, lines = sel, sel
        else:
            items = self.residence(goal, start, trivial) if end == "lives_in" else self.path(start, end, trivial)
            lines = list(dict.fromkeys(x if x.rstrip().endswith(".") else x + "." for x in items + self.global_rules))
        prog = parse("\n".join(lines + [f"? {goal}."]), require_anchor=False)
        v = decide(prog, use_knowledge=False)
        ans = v.answer
        self.last_note = v.note if sel is not None else None     # logbook 249 (S0): kept for unknown_reason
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
        self.because = {}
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
        sel = None if (trivial or universal or len(lits) != 1) else self._select_lines(goal)
        if sel is not None:                                  # logbook 237: premise selection (opt-in)
            v = decide(parse("\n".join(sel + [f"? {goal}."]), require_anchor=False), use_knowledge=False)
            ans, self.last_note = v.answer, v.note            # logbook 249 (S0): kept for unknown_reason
            return (ans, len(sel), goal, sel) if detail else (ans, len(sel))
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
