"""
nexus_logic - formal language, parser and reference deduction engine (the core of GrandNexus since v7.0;
the former in-house engine is kept as a differential control).

What the logbook showed: most failures came (a) from a gap between what the prompt asked and what the parser
accepted (arity, relations, propositions, conjunctions), (b) from engine properties rediscovered case by case
(R32 depth/contraposition, R37 safety, R38 conjunctions, same(), time). Here the language is defined ONCE
(LANGUAGE_SPEC, shown as is to the translator, applied as is by the parser) and the engine semantics is
explicit, hence testable and comparable to clingo (asp.py).

Semantics
- Closed signed facts; rules with a conjunctive body and a single conclusion; no function symbol
  => finite Herbrand base => naive forward chaining always terminates.
- Classical and EXPLICIT negation: `not p(a)` is a stored literal. A negative literal in a condition only
  matches a stored negative literal (no negation as failure). Absence == unknown.
- Safety (R37): every variable of a rule's conclusion appears in a condition.
- Contrapositives (R32) added automatically when safe; otherwise kept for a goal-directed step on the
  question asked (likes(X,Y) => happy(X). not happy(john). ? likes(john, mary) -> no).
- same(a, b) merges two constants (union-find); typical_x == x as an option (prompt v4 convention).
- let c = expr binds a numeric constant (arithmetic evaluated without eval()).
- Disjunctions (ref-2.0): ground `a | b` and disjunctive conclusions `body => a | b`, decided by case split:
  a verdict holds only if every consistent branch gives it (entailment).
- Questions: a literal (possibly with a variable: bindings, "how many"), a universal `? body => head`
  (counterexample -> no, fresh-constant introduction -> yes), or any ground propositional formula,
  decided by refutation (ref-2.2): yes if KB + not f is inconsistent, no if KB + f is.
- Reductio ad absurdum (ref-1.1) for literal goals; universal questions (ref-1.2).
- Verdict: contradictory if the closure contains p and not p; yes if the goal is derived; no if its
  negation is; unknown otherwise.
- Every derived literal keeps its justification: printable proof, statements used, dependence on
  background knowledge (statements marked *), without a second pass.
"""
from __future__ import annotations

import ast
import itertools
import operator
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple, Union

ENGINE_VERSION = "ref-2.3"  # 2.2: formula questions by refutation ; 2.3: literal questions complete w.r.t. the case split
MAX_ARITY = 4  # ternary relation + moment; the logbook lost an item on a limit of 2, then 3 arguments

# verdict tokens (English since v7.1.0; frozen test sets written with the French labels are mapped at load time)
YES, NO, UNKNOWN, CONTRADICTORY = "yes", "no", "unknown", "contradictory"
LABEL_ALIASES = {"oui": YES, "non": NO, "inconnu": UNKNOWN, "contradictoire": CONTRADICTORY,
                 "true": YES, "false": NO, "uncertain": UNKNOWN, "faits enregistrés": "facts recorded"}


def normalise_label(x) -> str:
    """Map a French / FOLIO label to the English verdict token; numbers and unknown strings pass through."""
    t = str(x).strip().lower()
    return LABEL_ALIASES.get(t, t)

LANGUAGE_SPEC = """\
program   := { line }                         one statement per line; a line ends with "."
line      := [ "*" ] statement [ @ "span" ]   "*" = background knowledge (not in the text)
                                              span = exact quote of the text words justifying the statement
statement := fact, disjunction, rule, drule, same, let, or question
fact      := literal "."
disjunction := literal " | " literal { " | " literal } "."     at least one of them holds (A or B)
rule      := literal { " & " literal } " => " literal "."
             every variable of the conclusion must appear in a condition
drule     := literal { " & " literal } " => " literal " | " literal { " | " literal } "."
             disjunctive conclusion: "all X are Y or Z"  ->  x(V) => y(V) | z(V).
same      := "same(" const ", " const ")."    two names for one entity
let       := "let " const " = " expr "."      expr: numbers, + - * / ( ), earlier let-constants
question  := "? " formula "."                              exactly one per program
             "? " literal { " & " literal } " => " literal "."   universal question ("all/no X are Y")
formula   := literal | "not (" formula ")" | "(" formula ")" | formula " & " formula | formula " | " formula
             e.g.  ? (a(x) & b(x)) | (not a(x) & not b(x)).     a single literal may carry a variable: ? has(john, apples, N).
literal   := [ "not " ] atom
atom      := pred [ "(" term { ", " term } ")" ]   0 to 4 terms; a bare word w means prop(w)
term      := const | var | number
pred      := [a-z][a-z0-9_]*                  lowercase ascii, no accents
const     := [a-z][a-z0-9_]*                  lowercase ascii, no accents, no spaces
var       := [A-Z][A-Za-z0-9_]*               starts with an uppercase letter
number    := integer or decimal
comment   := "#" to end of line (own line)
"""

Term = Union[str, int, float]


def is_var(t: Term) -> bool:
    return isinstance(t, str) and t[:1].isupper()


# ----------------------------------------------------------------------------- terms and literals
@dataclass(frozen=True)
class Atom:
    pred: str
    args: Tuple[Term, ...] = ()

    def __str__(self) -> str:
        return f"{self.pred}({', '.join(str(a) for a in self.args)})" if self.args else self.pred


@dataclass(frozen=True)
class Lit:
    atom: Atom
    neg: bool = False

    def flip(self) -> "Lit":
        return Lit(self.atom, not self.neg)

    @property
    def key(self) -> Tuple[bool, str, int]:
        return (self.neg, self.atom.pred, len(self.atom.args))

    def vars(self) -> Set[str]:
        return {a for a in self.atom.args if is_var(a)}

    def __str__(self) -> str:
        return ("not " if self.neg else "") + str(self.atom)


@dataclass(frozen=True)
class Rule:
    body: Tuple[Lit, ...]
    head: Lit
    sid: str
    knowledge: bool = False
    derived: bool = False  # contrapositive

    def is_safe(self) -> bool:
        return self.head.vars() <= set().union(*(b.vars() for b in self.body))

    def __str__(self) -> str:
        return " & ".join(str(b) for b in self.body) + " => " + str(self.head)


@dataclass(frozen=True)
class DRule:
    """Rule with a disjunctive conclusion: body => h1 | h2 | ... (case split at solving time)."""
    body: Tuple[Lit, ...]
    heads: Tuple[Lit, ...]
    sid: str
    knowledge: bool = False

    def is_safe(self) -> bool:
        bv = set().union(*(b.vars() for b in self.body))
        return all(h.vars() <= bv for h in self.heads)

    def __str__(self) -> str:
        return " & ".join(str(b) for b in self.body) + " => " + " | ".join(str(h) for h in self.heads)


def subst_lit(lit: Lit, s: Dict[str, Term]) -> Lit:
    return Lit(Atom(lit.atom.pred, tuple(s.get(a, a) if is_var(a) else a for a in lit.atom.args)), lit.neg)


def match(pat: Lit, ground: Lit, subst: Dict[str, Term]) -> Optional[Dict[str, Term]]:
    """Match a pattern against a ground literal; returns the extended substitution or None."""
    if pat.key != ground.key:
        return None
    s = dict(subst)
    for p, g in zip(pat.atom.args, ground.atom.args):
        if is_var(p):
            if s.setdefault(p, g) != g:
                return None
        elif p != g:
            return None
    return s


def contrapositives(r: Rule) -> List[Rule]:
    """c1 & ... & cn => h  donne, pour chaque i :  (autres cj) & not h => not ci."""
    return [Rule(r.body[:i] + r.body[i + 1:] + (r.head.flip(),), c.flip(), r.sid, r.knowledge, derived=True)
            for i, c in enumerate(r.body)]


# ----------------------------------------------------------------------------- safe arithmetic
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def _norm_num(v: Union[int, float]) -> Union[int, float]:
    return int(v) if isinstance(v, float) and v.is_integer() else v


def safe_eval(expr: str, env: Dict[str, Union[int, float]]) -> Union[int, float]:
    """Evaluates + - * / // % ** and parentheses over numbers and `let` constants; never eval()."""
    def ev(n: ast.AST) -> Union[int, float]:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in env:
                return env[n.id]
            raise ValueError(f"unknown constant in expression: {n.id}")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 64:
                raise ValueError("exponent too large")
            return _OPS[type(n.op)](a, b)
        raise ValueError("unsupported expression")
    try:
        return _norm_num(ev(ast.parse(expr.strip(), mode="eval").body))
    except (SyntaxError, ZeroDivisionError, OverflowError) as e:
        raise ValueError(f"bad expression: {e}") from None


# ----------------------------------------------------------------------------- formulas (compound questions)
_TOK = re.compile(r"\s*(not\b|&|\||\(|\)|[a-z][a-z0-9_]*(?:\([^()]*\))?)\s*")


def _has_grouping(q: str) -> bool:
    """True if the question uses parentheses for grouping (not only inside atoms)."""
    return bool(re.search(r"(^|[\s&|(])\(", q.strip()))


def _tokens(q: str) -> List[str]:
    out, i, q = [], 0, q.strip()
    while i < len(q):
        m = _TOK.match(q, i)
        if not m or m.end() == i:
            raise ValueError(f"bad formula near '{q[i:i + 15]}'")
        out.append(m.group(1))
        i = m.end()
    return out


def parse_formula(q: str):
    """Formula AST: Lit | ("not", f) | ("and", f, g) | ("or", f, g)."""
    toks, pos = _tokens(q), [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take(t=None):
        tok = peek()
        if tok is None or (t is not None and tok != t):
            raise ValueError(f"bad formula: expected {t or 'token'}")
        pos[0] += 1
        return tok

    def expr():
        f = term()
        while peek() == "|":
            take(); f = ("or", f, term())
        return f

    def term():
        f = factor()
        while peek() == "&":
            take(); f = ("and", f, factor())
        return f

    def factor():
        tok = peek()
        if tok == "not":
            take()
            if peek() == "(":
                return ("not", factor())
            return parse_literal("not " + take())
        if tok == "(":
            take(); f = expr(); take(")"); return f
        return parse_literal(take())
    f = expr()
    if pos[0] != len(toks):
        raise ValueError("bad formula: trailing tokens")
    return f


def _formula_vars(f) -> Set[str]:
    if isinstance(f, Lit):
        return f.vars()
    return set().union(*(_formula_vars(x) for x in f[1:]))


def _map_formula(f, fn):
    if isinstance(f, Lit):
        return fn(f)
    return (f[0],) + tuple(_map_formula(x, fn) for x in f[1:])


def _nnf(f, neg: bool = False):
    if isinstance(f, Lit):
        return f.flip() if neg else f
    op = f[0]
    if op == "not":
        return _nnf(f[1], not neg)
    if op == "and":
        return ("or" if neg else "and", _nnf(f[1], neg), _nnf(f[2], neg))
    return ("and" if neg else "or", _nnf(f[1], neg), _nnf(f[2], neg))


def cnf(f, negate: bool = False) -> List[Tuple[Lit, ...]]:
    """Clauses (disjunctions of literals) equivalent to f (or to not f)."""
    def go(g) -> List[Tuple[Lit, ...]]:
        if isinstance(g, Lit):
            return [(g,)]
        if g[0] == "and":
            return go(g[1]) + go(g[2])
        a, b = go(g[1]), go(g[2])
        if len(a) * len(b) > 4096:
            raise ValueError("formula too large")
        return [tuple(dict.fromkeys(x + y)) for x in a for y in b]
    return go(_nnf(f, negate))


# ----------------------------------------------------------------------------- analyseur
_IDENT = r"[a-z][a-z0-9_]*"
_VAR = r"[A-Z][A-Za-z0-9_]*"
_NUM = r"-?\d+(?:\.\d+)?"
_ATOM_RE = re.compile(rf"^({_IDENT})\s*(?:\((.*)\))?$")
_TERM_RE = re.compile(rf"^(?:{_IDENT}|{_VAR}|{_NUM})$")
_ANCHOR_RE = re.compile(r'\s*@\s*"([^"]*)"\s*$')
_LET_RE = re.compile(rf"^let\s+({_IDENT})\s*=\s*(.+)$")
_SAME_RE = re.compile(rf"^same\s*\(\s*({_IDENT})\s*,\s*({_IDENT})\s*\)$")
_RESERVED = {"not", "let", "same"}


@dataclass
class Rejection:
    line: int
    text: str
    reason: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.reason} :: {self.text.strip()}"


@dataclass
class Program:
    facts: List[Tuple[Lit, str, bool]] = field(default_factory=list)      # (literal, id, knowledge?)
    rules: List[Rule] = field(default_factory=list)
    sames: List[Tuple[str, str]] = field(default_factory=list)
    lets: Dict[str, Union[int, float]] = field(default_factory=dict)
    questions: List[Tuple] = field(default_factory=list)                 # conjunction of literals, or ("universal", i) / ("formula", f)
    universal_questions: List["Rule"] = field(default_factory=list)       # ? body => head
    disjunctions: List[Tuple[Tuple[Lit, ...], str, bool]] = field(default_factory=list)   # a | b.  (ground)
    drules: List["DRule"] = field(default_factory=list)                   # body => a | b
    rejections: List[Rejection] = field(default_factory=list)
    anchors: Dict[str, str] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)                       # lignes "# cannot express"

    @property
    def n_statements(self) -> int:
        return len(self.facts) + len(self.rules) + len(self.sames) + len(self.lets) + len(self.disjunctions) + len(self.drules)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", s.lower()).split())


def parse_term(s: str) -> Term:
    s = s.strip()
    if not _TERM_RE.match(s):
        raise ValueError(f"bad term '{s}'")
    if re.fullmatch(_NUM, s):
        return _norm_num(float(s) if "." in s else int(s))
    return s


def parse_literal(s: str) -> Lit:
    s = s.strip()
    neg = False
    if s.startswith("not "):
        neg, s = True, s[4:].strip()
    elif s.startswith("-"):
        neg, s = True, s[1:].strip()
    m = _ATOM_RE.match(s)
    if not m:
        raise ValueError(f"bad atom '{s}'")
    pred, inner = m.group(1), m.group(2)
    if pred in _RESERVED:
        raise ValueError(f"'{pred}' is reserved")
    args = tuple(parse_term(a) for a in inner.split(",")) if inner and inner.strip() else ()
    if len(args) > MAX_ARITY:
        raise ValueError(f"arity {len(args)} > {MAX_ARITY}")
    if not args:                      # bare word -> prop(word)  (v6.7.0: bare atoms normalised)
        pred, args = "prop", (pred,)
    return Lit(Atom(pred, args), neg)


def _split_line(line: str) -> List[str]:
    """Split a line into statements: '.' outside quotes followed by a blank/end, anchor @ "..." attached."""
    out, buf, inq, i, n = [], [], False, 0, len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            inq = not inq
        buf.append(ch)
        if ch == "." and not inq and (i + 1 == n or line[i + 1].isspace()):
            j = i + 1
            while j < n and line[j].isspace():
                j += 1
            if j < n and line[j] == "@":
                k = line.find('"', j)
                k2 = line.find('"', k + 1) if k != -1 else -1
                if k2 != -1:
                    buf.append(line[i + 1:k2 + 1])
                    i = k2
            out.append("".join(buf).strip())
            buf = []
        i += 1
    rest = "".join(buf).strip()
    if rest:
        out.append(rest)
    return out


def _parse_statement(prog: Program, seg: str, lineno: int, sid: str, src: Optional[str], require_anchor: bool) -> None:
    knowledge = seg.startswith("*")
    line = seg[1:].strip() if knowledge else seg
    anchor = None
    m = _ANCHOR_RE.search(line)
    if m:
        anchor, line = (m.group(1).strip() or None), line[: m.start()].rstrip()
    if not line.endswith("."):
        prog.rejections.append(Rejection(lineno, seg, "missing final '.'"))
        return
    body = line[:-1].strip()
    try:
        if body.startswith("?"):
            q = body[1:]
            if "=>" not in q and ("|" in q or "(" in q.replace("(", "", 0) and _has_grouping(q) or "&" in q):
                f = parse_formula(q)
                if _formula_vars(f):
                    if "&" in q and "|" not in q and not _has_grouping(q):   # conjunction with variables: bindings
                        prog.questions.append(tuple(parse_literal(c) for c in q.split("&")))
                        return
                    raise ValueError("a compound question must be ground (no variable)")
                prog.questions.append(("formula", f))
                return
            if "=>" in q:                                     # universal question: ? body => head
                lhs, rhs = q.split("=>", 1)
                conds = tuple(parse_literal(c) for c in lhs.split("&"))
                head = parse_literal(rhs)
                if not head.vars() <= set().union(*(c.vars() for c in conds)):
                    raise ValueError("universal question: every variable of the conclusion must appear in a condition")
                prog.universal_questions.append(Rule(conds, head, sid))
                prog.questions.append(("universal", len(prog.universal_questions) - 1))
            else:
                prog.questions.append(tuple(parse_literal(c) for c in q.split("&")))
            return
        if body.startswith("let "):
            mm = _LET_RE.match(body)
            if not mm:
                raise ValueError("bad let (expected: let name = expression)")
            prog.lets[mm.group(1)] = safe_eval(mm.group(2), prog.lets)
            return
        if body.startswith("same"):
            mm = _SAME_RE.match(body)
            if not mm:
                raise ValueError("bad same (expected: same(a, b))")
            prog.sames.append((mm.group(1), mm.group(2)))
            return
        if src is not None and not knowledge:            # anchoring: the statement must quote the text
            if anchor is None:
                if require_anchor:
                    raise ValueError('unanchored statement: quote the text span with @ "..."')
            elif _norm(anchor) not in src:
                raise ValueError("anchor not found in the text")
        if anchor:
            prog.anchors[sid] = anchor
        if "=>" in body:
            lhs, rhs = body.split("=>", 1)
            conds = tuple(parse_literal(c) for c in lhs.split("&"))
            if "|" in rhs:                                    # disjunctive conclusion
                heads = tuple(parse_literal(h) for h in rhs.split("|"))
                drule = DRule(conds, heads, sid, knowledge)
                if not drule.is_safe():
                    raise ValueError("unsafe rule: every variable of the conclusion must appear in a condition (R37)")
                prog.drules.append(drule)
                return
            head = parse_literal(rhs)
            if head in conds:
                raise ValueError("rule concludes one of its own conditions")
            rule = Rule(conds, head, sid, knowledge)
            if not rule.is_safe():
                raise ValueError("unsafe rule: every variable of the conclusion must appear in a condition (R37)")
            prog.rules.append(rule)
        elif "|" in body:                                     # ground disjunction
            lits = tuple(parse_literal(x) for x in body.split("|"))
            if any(l.vars() for l in lits):
                raise ValueError("disjunction with a variable: use constants, or a rule with a disjunctive conclusion")
            prog.disjunctions.append((lits, sid, knowledge))
        else:
            lit = parse_literal(body)
            if lit.vars():
                raise ValueError("fact with a variable: use a constant, or a rule")
            prog.facts.append((lit, sid, knowledge))
    except ValueError as e:
        prog.rejections.append(Rejection(lineno, seg, str(e)))


def parse(text: str, source_text: Optional[str] = None, require_anchor: bool = False) -> Program:
    """Parse a program; rejected statements go to prog.rejections with the reason (for the corrective round)."""
    prog = Program()
    src = _norm(source_text) if source_text else None
    n = 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("```"):
            continue
        if stripped.startswith("#"):
            prog.notes.append(stripped)
            continue
        for seg in _split_line(stripped):
            n += 1
            _parse_statement(prog, seg, lineno, f"s{n}", src, require_anchor)
    return prog


# ----------------------------------------------------------------------------- moteur
class _UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if (len(rb), rb) < (len(ra), ra):   # representative = shortest name (readable in proofs)
                ra, rb = rb, ra
            self.parent[rb] = ra


@dataclass
class Verdict:
    answer: str                                   # yes | no | unknown | contradictory
    bindings: List[Dict[str, Term]] = field(default_factory=list)
    proof: List[str] = field(default_factory=list)
    used: List[str] = field(default_factory=list)  # ids of the statements used
    depends_on_knowledge: bool = False
    contradictions: List[str] = field(default_factory=list)
    note: str = ""

    def short(self) -> str:
        """Short answer: the bound value for "how many / who", else the verdict."""
        if self.answer == "yes" and self.bindings and all(len(b) == 1 for b in self.bindings):
            return ", ".join(sorted({str(next(iter(b.values()))) for b in self.bindings}))
        return self.answer


class Engine:
    def __init__(self, prog: Program, use_knowledge: bool = True, contrapositives: bool = True,
                 merge_typical: bool = True, max_facts: int = 50_000, reductio: bool = True,
                 extra_facts: Optional[Sequence[Lit]] = None,
                 extra_clauses: Optional[Sequence[Tuple[Lit, ...]]] = None) -> None:
        self.prog, self.use_knowledge, self.merge_typical, self.max_facts = prog, use_knowledge, merge_typical, max_facts
        self.reductio, self.extra_facts = reductio, list(extra_facts or [])
        self.extra_clauses = list(extra_clauses or [])        # hypothetical disjunctions (refutation of a formula)
        self.uf = _UnionFind()
        self.value: Dict[str, Term] = {}
        self.kb: Set[Lit] = set()
        self.index: Dict[Tuple[bool, str, int], List[Lit]] = {}
        self.why: Dict[Lit, Tuple[Optional[Rule], Tuple[Lit, ...], str]] = {}
        self.knowledge_sids: Set[str] = set()
        self.rules: List[Rule] = []
        self.goal_rules: List[Rule] = []      # unsafe contrapositives: goal-directed step only
        self.facts0: List[Lit] = []
        self.overflow = False
        self.rounds = 0
        self._build(contrapositives)
        self._chase()
        self.contradictions: List[Lit] = sorted((l for l in self.kb if not l.neg and l.flip() in self.kb), key=str)
        self.pending: List[Tuple[Tuple[Lit, ...], str]] = []       # ground disjunctions not yet decided
        self.refuted_disjunction: Optional[Tuple[Lit, ...]] = None  # a disjunction with every disjunct refuted
        self._collect_disjunctions()

    @property
    def inconsistent(self) -> bool:
        return bool(self.contradictions) or self.refuted_disjunction is not None

    def _collect_disjunctions(self) -> None:
        cands: List[Tuple[Tuple[Lit, ...], str]] = [(tuple(self.canon(l) for l in c), "hypothesis") for c in self.extra_clauses]
        for lits, sid, kn in self.prog.disjunctions:
            if kn and not self.use_knowledge:
                continue
            cands.append((tuple(self.canon(l) for l in lits), sid))
        for r in self.prog.drules:
            if r.knowledge and not self.use_knowledge:
                continue
            body = tuple(self.canon(b) for b in r.body)
            for sub in self._matches(body, {}):
                cands.append((tuple(subst_lit(self.canon(h), sub) for h in r.heads), r.sid))
        seen = set()
        for lits, sid in cands:
            if lits in seen:
                continue
            seen.add(lits)
            if any(l in self.kb for l in lits):
                continue                                           # already satisfied
            if all(l.flip() in self.kb for l in lits):
                self.refuted_disjunction = lits                    # branch inconsistent
                return
            self.pending.append((lits, sid))

    # --- construction
    def _all_terms(self) -> Iterator[Term]:
        for lit, _, _ in self.prog.facts:
            yield from lit.atom.args
        for r in self.prog.rules:
            for l in r.body + (r.head,):
                yield from l.atom.args
        for lits in [d for d, _, _ in self.prog.disjunctions] + [r.body + r.heads for r in self.prog.drules]:
            for l in lits:
                yield from l.atom.args
        for q in self.prog.questions:
            if q and q[0] == "universal":
                u = self.prog.universal_questions[q[1]]
                for l in u.body + (u.head,):
                    yield from l.atom.args
                continue
            if q and q[0] == "formula":
                for l in itertools.chain.from_iterable(cnf(q[1])):
                    yield from l.atom.args
                continue
            for l in (q[1] if q and q[0] == "disjunctive" else q):
                yield from l.atom.args

    def canon(self, lit: Lit) -> Lit:
        """Substitute `let` constants and the same()/typical_ representatives."""
        def ct(t: Term) -> Term:
            if isinstance(t, str) and not is_var(t):
                if t in self.prog.lets:
                    return self.prog.lets[t]
                t = self.uf.find(t)
                return self.value.get(t, t)
            return t
        return Lit(Atom(lit.atom.pred, tuple(ct(a) for a in lit.atom.args)), lit.neg)

    def _build(self, with_contrapositives: bool) -> None:
        for a, b in self.prog.sames:
            self.uf.union(a, b)
        if self.merge_typical:
            for t in list(self._all_terms()):
                if isinstance(t, str) and not is_var(t) and t.startswith("typical_") and len(t) > 8:
                    self.uf.union(t, t[8:])
        for name, value in self.prog.lets.items():       # a name united with a let constant has its value
            self.value.setdefault(self.uf.find(name), value)
        for lit, sid, kn in self.prog.facts:
            if kn and not self.use_knowledge:
                continue
            if kn:
                self.knowledge_sids.add(sid)
            c = self.canon(lit)
            self.facts0.append(c)
            self._add(c, None, (), sid)
        for h in self.extra_facts:                       # hypotheses of a reductio trial
            self._add(self.canon(h), None, (), "hypothesis")
        for r in self.prog.rules:
            if r.knowledge and not self.use_knowledge:
                continue
            if r.knowledge:
                self.knowledge_sids.add(r.sid)
            cr = Rule(tuple(self.canon(b) for b in r.body), self.canon(r.head), r.sid, r.knowledge)
            self.rules.append(cr)
            if with_contrapositives:
                for c in contrapositives(cr):
                    (self.rules if c.is_safe() else self.goal_rules).append(c)

    def _add(self, lit: Lit, rule: Optional[Rule], prem: Tuple[Lit, ...], sid: str) -> bool:
        if lit in self.kb:
            return False
        if len(self.kb) >= self.max_facts:
            self.overflow = True
            return False
        self.kb.add(lit)
        self.index.setdefault(lit.key, []).append(lit)
        self.why[lit] = (rule, prem, sid)
        return True

    # --- chaining
    def _matches(self, body: Sequence[Lit], subst: Dict[str, Term], i: int = 0) -> Iterator[Dict[str, Term]]:
        if i == len(body):
            yield subst
            return
        for g in self.index.get(body[i].key, ()):
            s = match(body[i], g, subst)
            if s is not None:
                yield from self._matches(body, s, i + 1)

    def _chase(self) -> None:
        changed = True
        while changed and not self.overflow:
            changed = False
            self.rounds += 1
            new: List[Tuple[Lit, Rule, Tuple[Lit, ...]]] = []
            for r in self.rules:
                for s in self._matches(r.body, {}):
                    h = subst_lit(r.head, s)
                    if h not in self.kb:
                        new.append((h, r, tuple(subst_lit(b, s) for b in r.body)))
            for h, r, prem in new:
                if self._add(h, r, prem, r.sid):
                    changed = True

    def _goal_directed(self, goal: Lit) -> bool:
        for r in self.goal_rules:
            s = match(r.head, goal, {})
            if s is None:
                continue
            for s2 in self._matches(r.body, s):
                return self._add(goal, r, tuple(subst_lit(b, s2) for b in r.body), r.sid)
        return False

    # --- preuves
    def _proof(self, lit: Lit, depth: int = 0, seen: frozenset = frozenset()) -> List[str]:
        rule, prem, sid = self.why[lit]
        pad = "  " * depth
        if rule is None:
            return [f"{pad}{lit}   [{'knowledge' if sid in self.knowledge_sids else 'text'} {sid}]"]
        head = f"{pad}{lit}   [{sid}{' contrapositive' if rule.derived else ''}: {rule}]"
        if lit in seen:
            return [head + " ..."]
        out = [head]
        for p in prem:
            out += self._proof(p, depth + 1, seen | {lit})
        return out

    def _used(self, lit: Lit) -> Set[str]:
        out: Set[str] = set()
        seen: Set[Lit] = set()
        stack = [lit]
        while stack:
            l = stack.pop()
            if l in seen:
                continue
            seen.add(l)
            rule, prem, sid = self.why[l]
            out.add(sid)
            stack.extend(prem)
        return out

    def _verdict(self, ans: str, lits: List[Lit], bindings: Optional[List[Dict[str, Term]]] = None) -> Verdict:
        used: Set[str] = set().union(*(self._used(l) for l in lits))
        via_goal = any(self.why[l][0] is not None and self.why[l][0] in self.goal_rules for l in lits)
        return Verdict(ans, bindings=bindings or [], proof=sum((self._proof(l) for l in lits), []),
                       used=sorted(used), depends_on_knowledge=bool(used & self.knowledge_sids),
                       note="goal-directed contrapositive (not exported to ASP)" if via_goal else "")

    # --- answer
    def answer(self, goal: Optional[Sequence[Lit]] = None) -> Verdict:
        if goal is None:
            if not self.prog.questions:
                return Verdict("unknown", note="no question formalised")   # never 'facts recorded'
            goal = self.prog.questions[0]
        if goal and goal[0] == "universal":
            return self._answer_universal(self.prog.universal_questions[goal[1]])
        if goal and goal[0] == "disjunctive":
            return self._answer_disjunctive(tuple(self.canon(l) for l in goal[1]))
        if goal and goal[0] == "formula":
            return Verdict("unknown", note="formula questions are decided by decide()")
        gs = tuple(self.canon(l) for l in goal)
        if self.overflow:
            return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
        if self.refuted_disjunction is not None and not self.contradictions:
            d = self.refuted_disjunction
            return Verdict("contradictory", contradictions=[" | ".join(str(l) for l in d)],
                           proof=[f"CONTRADICTION: every disjunct of {' | '.join(str(l) for l in d)} is refuted"]
                           + sum((self._proof(l.flip()) for l in d), []))
        if self.contradictions:
            c = self.contradictions[0]
            used = self._used(c) | self._used(c.flip())
            return Verdict("contradictory", contradictions=[f"{l} / {l.flip()}" for l in self.contradictions],
                           proof=[f"CONTRADICTION {c} / {c.flip()}"] + self._proof(c) + self._proof(c.flip()),
                           used=sorted(used), depends_on_knowledge=bool(used & self.knowledge_sids))
        if any(l.vars() for l in gs):
            binds = list(self._matches(gs, {}))
            if not binds:
                return Verdict("unknown", note="no instance derivable")
            return self._verdict("yes", [subst_lit(l, binds[0]) for l in gs], bindings=binds)
        if all(l in self.kb or self._goal_directed(l) for l in gs):
            return self._verdict("yes", list(gs))
        for l in gs:
            if self.overflow:                               # a goal-directed step had no room left: unfinished
                break
            if l.flip() in self.kb or self._goal_directed(l.flip()):
                return self._verdict("no", [l.flip()])
        if self.overflow:
            return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
        # Reductio (classical refutation, FOLIO run of 2026-10-25: 10 of 16 "no" items were missed).
        # The knowledge base is consistent here. If assuming the goal makes it inconsistent, the
        # goal is false; if assuming its negation does, the goal is true. Sound: the rules only
        # derive classical consequences, so KB + g inconsistent means KB entails not g.
        if self.reductio and len(gs) == 1:
            g = gs[0]
            for hyp, ans in ((g, "no"), (g.flip(), "yes")):
                trial = Engine(self.prog, self.use_knowledge, True, self.merge_typical, self.max_facts,
                               reductio=False, extra_facts=self.extra_facts + [hyp])
                if trial.overflow:                          # never let the other trial decide alone (Codex G, PR 119)
                    return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
                if trial.inconsistent:
                    c = trial.contradictions[0] if trial.contradictions else None
                    if c is None:                               # a disjunction with every disjunct refuted
                        return Verdict(ans, proof=[f"REDUCTIO: assume {hyp}: a disjunction has all its disjuncts refuted"],
                                       note="by refutation (reductio ad absurdum)")
                    used = (trial._used(c) | trial._used(c.flip())) - {"hypothesis"}
                    return Verdict(ans, proof=[f"REDUCTIO: assume {hyp}"] + trial._proof(c) + trial._proof(c.flip()),
                                   used=sorted(used), depends_on_knowledge=bool(used & trial.knowledge_sids),
                                   note="by refutation (reductio ad absurdum)")
        return Verdict("unknown")

    def _answer_disjunctive(self, lits: Tuple[Lit, ...]) -> Verdict:
        """? a | b : oui if some disjunct is derived (or assuming all their negations is inconsistent);
        non if every disjunct is refuted; inconnu otherwise."""
        if self.overflow:
            return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
        if self.inconsistent:
            return self.answer(())
        if any(l.vars() for l in lits):
            return Verdict("unknown", note="disjunctive question with a variable: not supported")
        for l in lits:
            if l in self.kb or self._goal_directed(l):
                return self._verdict("yes", [l])
        if all(l.flip() in self.kb for l in lits):
            return self._verdict("no", [l.flip() for l in lits])
        if self.overflow:
            return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
        if self.reductio:
            trial = Engine(self.prog, self.use_knowledge, True, self.merge_typical, self.max_facts,
                           reductio=False, extra_facts=self.extra_facts + [l.flip() for l in lits])
            if trial.overflow:
                return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
            if trial.inconsistent:
                return Verdict("yes", proof=[f"REDUCTIO: assuming {' and '.join(str(l.flip()) for l in lits)} is inconsistent"],
                               note="by refutation (reductio ad absurdum)")
        return Verdict("unknown")

    def _answer_universal(self, q: Rule) -> Verdict:
        """? body => head  ("all X are Y", "no X is Y" with a negated head).
        non : a counterexample among the known constants (body derived, head refuted);
        oui : universal introduction — fresh constants for the variables, body assumed, head derived;
        inconnu otherwise. (FOLIO 2026-10-25: items 306 and 325 were universal negatives that the
        translator could only approximate by an existential question, which produced two false "yes".)"""
        if self.overflow:
            return Verdict("unknown", note=f"fact limit {self.max_facts} reached")
        if self.contradictions:
            return self.answer(())                      # reports "contradictory" as usual
        body = tuple(self.canon(b) for b in q.body)
        head = self.canon(q.head)
        limited = ""                                    # set by any search below that stopped before its end
        for s in self._matches(body, {}):               # counterexample search
            h = subst_lit(head, s)
            if h.flip() in self.kb:
                return self._verdict("no", [h.flip()] + [subst_lit(b, s) for b in body])
            if self.reductio:
                trial = Engine(self.prog, self.use_knowledge, True, self.merge_typical, self.max_facts,
                               reductio=False, extra_facts=self.extra_facts + [h])
                if trial.inconsistent and not trial.overflow:   # a finished counterexample is enough
                    return Verdict("no", proof=[f"COUNTEREXAMPLE {s}: assuming {h} is inconsistent"],
                                   note="universal refuted by a counterexample (reductio)")
                if trial.overflow:
                    limited = f"fact limit {self.max_facts} reached"
        if limited:                                     # a counterexample may have been missed
            return Verdict("unknown", note=limited)
        fresh = _fresh_vars(self.prog, (v for b in body for v in b.vars()))
        hyp = [subst_lit(b, fresh) for b in body]
        trial = Engine(self.prog, self.use_knowledge, True, self.merge_typical, self.max_facts,
                       reductio=False, extra_facts=self.extra_facts + hyp)
        target = subst_lit(head, fresh)
        # an exhausted trial proves nothing here: the contradiction that would void the introduction may be missing
        limited = f"fact limit {self.max_facts} reached" if trial.overflow else ""
        if target in trial.kb and not trial.contradictions and not trial.overflow:
            used = trial._used(target) - {"hypothesis"}
            return Verdict("yes", proof=[f"UNIVERSAL: for a fresh {fresh}, assume {' & '.join(str(h) for h in hyp)}"]
                           + trial._proof(target), used=sorted(used),
                           depends_on_knowledge=bool(used & trial.knowledge_sids), note="universal introduction")
        if self.reductio:                                # head's negation inconsistent under the assumption
            trial2 = Engine(self.prog, self.use_knowledge, True, self.merge_typical, self.max_facts,
                            reductio=False, extra_facts=self.extra_facts + hyp + [target.flip()])
            if trial2.inconsistent and not trial2.overflow and not trial.inconsistent and not trial.overflow:
                return Verdict("yes", proof=[f"UNIVERSAL by refutation: assume {' & '.join(str(h) for h in hyp)} and {target.flip()}"],
                               note="universal introduction (reductio)")
            if trial2.overflow:
                limited = f"fact limit {self.max_facts} reached"
        return Verdict("unknown", note=limited or "universal question: no counterexample, no derivation")

    def answers(self) -> List[Verdict]:
        return [self.answer(q) for q in self.prog.questions] or [self.answer()]


def _fresh_vars(prog: Program, variables: Iterable[str]) -> Dict[str, str]:
    """One witness per variable, distinct from each other and from every constant of the program ('typical_' stems
    included: they merge). Without this, 'fresh_x' could be a constant of the text, and Id / ID shared one witness.
    Idea from Antigravity's local v2-v5, after counterexamples by Codex G and a Claude review."""
    used = set(prog.lets) | {c for pair in prog.sames for c in pair}
    lits = [l for l, _, _ in prog.facts] + [l for ls, _, _ in prog.disjunctions for l in ls]
    for r in list(prog.rules) + list(prog.universal_questions):
        lits += list(r.body) + [r.head]
    for d in prog.drules:
        lits += list(d.body) + list(d.heads)
    used |= {a for l in lits for a in l.atom.args if isinstance(a, str)}
    used |= {re.sub(r"^(typical_)+", "", a) for a in used}
    out: Dict[str, str] = {}
    for v in dict.fromkeys(variables):
        name, k = f"fresh_{v.lower()}", 0
        while name in used:
            k += 1
            name = f"fresh_{v.lower()}_{k}"
        used.add(name)
        out[v] = name
    return out


MAX_BRANCHES = 256


class LimitReached(RuntimeError):
    """The search stopped on a resource limit: it is unfinished and proves nothing (neither a model nor a conflict)."""


def leaves(prog: Program, use_knowledge: bool = True, extra: Optional[List[Lit]] = None,
           budget: Optional[List[int]] = None, extra_clauses: Optional[List[Tuple[Lit, ...]]] = None, **kw) -> List[Engine]:
    """Case split on the pending disjunctions: every consistent complete branch (a 'leaf').
    Raises LimitReached when a branch exceeds max_facts or the split exceeds MAX_BRANCHES: an unfinished branch is not
    a contradictory one, and dropping it gave false yes / no / contradictory verdicts."""
    budget = budget if budget is not None else [MAX_BRANCHES]
    eng = Engine(prog, use_knowledge=use_knowledge, extra_facts=extra or [], extra_clauses=extra_clauses or [], **kw)
    if eng.overflow:
        raise LimitReached(f"fact limit {eng.max_facts} reached")
    if eng.inconsistent:
        return []
    if not eng.pending:
        return [eng]
    lits, _ = eng.pending[0]
    out: List[Engine] = []
    for l in lits:
        budget[0] -= 1
        if budget[0] < 0:
            raise LimitReached("too many disjunction branches")
        out += leaves(prog, use_knowledge, (extra or []) + [l], budget, extra_clauses, **kw)
    return out


def _sat_state(prog: Program, use_knowledge: bool, clauses: List[Tuple[Lit, ...]], **kw) -> Tuple[str, str]:
    """(state, note) of KB + clauses: 'unsat' (every branch closed), 'sat' (a finished open branch) or 'limit'."""
    units = [c[0] for c in clauses if len(c) == 1]
    multi = [c for c in clauses if len(c) > 1]
    try:
        return ("sat" if leaves(prog, use_knowledge, units, None, multi, reductio=False, **kw) else "unsat"), ""
    except RuntimeError as e:                                # LimitReached, or Python's own recursion limit
        return "limit", str(e)


def _unsat(prog: Program, use_knowledge: bool, clauses: List[Tuple[Lit, ...]], **kw) -> bool:
    return _sat_state(prog, use_knowledge, clauses, **kw)[0] == "unsat"


def decide_formula(prog: Program, f, use_knowledge: bool = True, **kw) -> Verdict:
    """Entailment of a ground propositional formula by refutation:
    oui if KB + not f is inconsistent in every branch, non if KB + f is, contradictoire if KB itself is.
    A verdict needs the three searches to be finished; otherwise 'unknown' with the limit in the note."""
    kw.pop("reductio", None)
    base, note = _sat_state(prog, use_knowledge, [], **kw)
    if base == "unsat":
        return Verdict("contradictory", note="the premises are inconsistent")
    if base == "limit":
        return Verdict("unknown", note=note)
    neg, neg_note = _sat_state(prog, use_knowledge, cnf(f, negate=True), **kw)
    pos, pos_note = _sat_state(prog, use_knowledge, cnf(f), **kw)
    if "limit" in (neg, pos):
        return Verdict("unknown", note=" | ".join(dict.fromkeys(n for n in (neg_note, pos_note) if n)))
    if neg == "unsat" and pos == "sat":
        return Verdict("yes", note="formula entailed (refutation of its negation)")
    if pos == "unsat" and neg == "sat":
        return Verdict("no", note="formula refuted (assuming it is inconsistent)")
    return Verdict("unknown")


# --- do the premises have a model? (logbook 376)
# A finished propagation is a model when every undecided atom is taken as false, unless a rule has a negated condition:
# 'aa => not aa. not aa => aa.' propagates nothing and has no model. Only programs with such rules are examined.
_Clause = Tuple[Tuple[Lit, ...], Tuple[Lit, ...], str]      # broken when the first atoms are true and the second false


def _clause_key(l: Lit, coarse: bool) -> Tuple:
    return ("prop", l.atom.args[0]) if l.atom.pred == "prop" and not coarse else (l.atom.pred, len(l.atom.args))


def _hard_core(prog: Program, use_knowledge: bool) -> List[Tuple[Tuple[Lit, ...], str, bool]]:
    """(clause, statement, rule with a negated condition?) left by _eliminate, comparing predicates only: names are not
    united yet (same, let, typical_), and no alias can change a predicate."""
    def on(k: bool) -> bool:
        return use_knowledge or not k
    if not any(on(r.knowledge) and any(b.neg for b in r.body) for r in list(prog.rules) + list(prog.drules)):
        return []
    rows = [((l,), sid, False) for l, sid, k in prog.facts if on(k)]
    rows += [(tuple(ls), sid, False) for ls, sid, k in prog.disjunctions if on(k)]
    rows += [(tuple(b.flip() for b in r.body) + (r.head,), r.sid, any(b.neg for b in r.body)) for r in prog.rules if on(r.knowledge)]
    rows += [(tuple(b.flip() for b in r.body) + tuple(r.heads), r.sid, any(b.neg for b in r.body)) for r in prog.drules if on(r.knowledge)]
    return _eliminate(rows, True)


def _eliminate(rows: List[Tuple[Tuple[Lit, ...], str, bool]], coarse: bool) -> List[Tuple[Tuple[Lit, ...], str, bool]]:
    """Remove again and again the clauses with a literal that nothing contradicts (they can always be satisfied). Empty
    when none of the rest is a rule with a negated condition: propagation and the case split are then enough.
    Pure-literal elimination, idea from Antigravity's local v4-v5. coarse=False also tells propositions apart: only after
    their names are united, and not when a variable ranges over them."""
    coarse = coarse or any(l.atom.pred == "prop" and is_var(l.atom.args[0]) for ls, _, _ in rows for l in ls)
    keyed = [(row, {(l.neg, _clause_key(l, coarse)) for l in row[0]}) for row in rows]
    while True:
        if not any(row[2] for row, _ in keyed):
            return []
        present = set().union(*(k for _, k in keyed))
        kept = [(row, keys) for row, keys in keyed if all((not n, k) in present for n, k in keys)]
        if len(kept) == len(keyed):
            return [row for row, _ in kept]
        keyed = kept


def _join(lits: Sequence[Lit], index: Dict[Tuple[bool, str, int], List[Lit]], subst: Dict[str, Term]) -> Iterator[Dict[str, Term]]:
    if not lits:
        yield subst
        return
    for g in index.get(lits[0].key, ()):
        s = match(lits[0], g, subst)
        if s is not None:
            yield from _join(lits[1:], index, s)


def _solve_group(clauses: List[Tuple[Lit, ...]], budget: List[int]) -> Optional[Dict[Atom, bool]]:
    """A truth assignment satisfying the ground clauses, None when there is none. budget counts the failed guesses."""
    occurs: Dict[Atom, List[int]] = {}
    for i, c in enumerate(clauses):
        for l in c:
            occurs.setdefault(l.atom, []).append(i)
    value: Dict[Atom, bool] = {}
    trail: List[Atom] = []
    guesses: List[Tuple[int, Lit]] = []                     # (trail length before the guess, guessed literal)

    def assign(l: Lit) -> bool:                             # False on a conflict
        todo = [l]
        while todo:
            x = todo.pop()
            if x.atom in value:
                if value[x.atom] == x.neg:
                    return False
                continue
            value[x.atom] = not x.neg
            trail.append(x.atom)
            for i in occurs[x.atom]:
                free = None
                for y in clauses[i]:
                    v = value.get(y.atom)
                    if v is None:
                        if free is not None:
                            break
                        free = y
                    elif v != y.neg:
                        break
                else:
                    if free is None:
                        return False
                    todo.append(free)
        return True

    ok = all(assign(c[0]) for c in clauses if len(c) == 1)
    first = 0
    while True:
        while not ok:
            if not guesses:
                return None
            budget[0] -= 1
            if budget[0] < 0:
                raise LimitReached("too many disjunction branches")
            size, l = guesses.pop()
            for a in trail[size:]:
                del value[a]
            del trail[size:]
            first = 0
            ok = assign(l.flip())                           # the guess failed: its opposite holds at this level
        while first < len(clauses) and any(value.get(l.atom) == (not l.neg) for l in clauses[first]):
            first += 1
        if first == len(clauses):
            return value
        free = [l for l in clauses[first] if l.atom not in value]
        l = next((x for x in free if x.neg), free[-1])      # false by default, else the conclusion of the rule
        guesses.append((len(trail), l))
        ok = assign(l)


def _premises_state(prog: Program, use_knowledge: bool = True, keep: Optional[List[Engine]] = None,
                    **kw) -> Tuple[str, str, Set[str], bool]:
    """(state, note, statements, knowledge used) of the premises alone: 'sat', 'unsat' (the statements suffice) or 'limit'.
    The derived facts are kept; every other atom is false until a broken rule instance says otherwise. Broken instances are
    collected and solved by independent groups until nothing is broken. Every clause is an instance of a statement, so
    'unsat' is a proof; 'sat' is a checked model over all the constants of the program. The engine built goes to keep."""
    core = _hard_core(prog, use_knowledge)
    if not core:
        return "sat", "", set(), False
    eng = Engine(prog, use_knowledge=use_knowledge, **kw)
    if keep is not None:
        keep.append(eng)
    core = _eliminate([(tuple(eng.canon(l) for l in lits), sid, neg) for lits, sid, neg in core], False)
    if not core:
        return "sat", "", set(), False
    if eng.overflow:
        return "limit", f"fact limit {eng.max_facts} reached", set(), False
    if eng.inconsistent:
        return "sat", "", set(), False                      # already visible: the usual path reports it with its proof
    limit = f"fact limit {eng.max_facts} reached"
    starred = {sid for _, sid, k in list(prog.facts) + list(prog.disjunctions) if k}
    starred |= {r.sid for r in list(prog.rules) + list(prog.drules) if r.knowledge}
    rules: List[_Clause] = []
    terms: Dict[Term, None] = {}
    for cl, sid, _ in core:
        rules.append((tuple(l.flip() for l in cl if l.neg), tuple(l for l in cl if not l.neg), sid))
        terms.update((t, None) for l in cl if l.atom.pred != "prop" or is_var(l.atom.args[0]) for t in l.atom.args if not is_var(t))
    open_prop = any(l.atom.pred == "prop" and is_var(l.atom.args[0]) for t, f, _ in rules for l in t + f)
    terms.update((t, None) for l in eng.kb if open_prop or l.atom.pred != "prop" for t in l.atom.args)
    if open_prop:
        terms.update((l.atom.args[0], None) for t, f, _ in rules for l in t + f if l.atom.pred == "prop" and not is_var(l.atom.args[0]))
    domain = list(terms) or ["some_individual"]
    steps = 20 * eng.max_facts + 1_000
    found: Dict[frozenset, Tuple[Tuple[Lit, ...], Set[str]]] = {}
    budget, solved, true = [MAX_BRANCHES], {}, set()        # true: atoms set to true beyond the derived facts
    while True:
        index = {k: list(v) for k, v in eng.index.items() if not k[0]} if true else eng.index
        for a in true:
            index.setdefault(Lit(a).key, []).append(Lit(a))
        fresh = 0
        for need, avoid, sid in rules:
            for s in _join(need, index, {}):
                free = list(dict.fromkeys(v for l in avoid for v in l.atom.args if is_var(v) and v not in s))
                for values in itertools.product(domain, repeat=len(free)):
                    steps -= 1
                    if steps < 0:
                        return "limit", limit, set(), False
                    full = {**s, **dict(zip(free, values))} if free else s
                    no = [subst_lit(l, full) for l in avoid]
                    if any(l in eng.kb or l.atom in true for l in no):
                        continue
                    lits = [subst_lit(l, full).flip() for l in need] + no
                    left = tuple(dict.fromkeys(l for l in lits if l.flip() not in eng.kb))
                    name = frozenset(left)
                    if name in found:
                        continue
                    why = {sid}.union(*(eng._used(l.flip()) for l in lits if l.flip() in eng.kb))
                    if not left:
                        return "unsat", "", why, bool(why & starred)
                    found[name] = (left, why)
                    fresh += 1
                    if len(eng.kb) + len(found) > eng.max_facts:
                        return "limit", limit, set(), False
        if not fresh:
            return "sat", "", set(), False
        parent: Dict[Atom, Atom] = {}

        def root(a: Atom) -> Atom:
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for left, _ in found.values():
            for l in left[1:]:
                parent[root(l.atom)] = root(left[0].atom)
        groups: Dict[Atom, List[frozenset]] = {}
        for name, (left, _) in found.items():
            groups.setdefault(root(left[0].atom), []).append(name)
        before, solved, true = solved, {}, set()
        for names in groups.values():
            key = (names[0], len(names))                    # clauses are only added: same first and size, same group
            if key in before:
                value = before[key]
            else:
                try:
                    value = _solve_group([found[n][0] for n in names], budget)
                except LimitReached as e:
                    return "limit", str(e), set(), False
                if value is None:
                    why = set().union(*(found[n][1] for n in names))
                    return "unsat", "", why, bool(why & starred)
            solved[key] = value
            true.update(a for a, v in value.items() if v)


def decide(prog: Program, use_knowledge: bool = True, **kw) -> Verdict:
    """Entailment of the question. The premises must have a model before yes or no is asserted (_premises_state)."""
    built: List[Engine] = []                                # reused below: the propagation is the main cost
    state, note, used, known = _premises_state(prog, use_knowledge, built, **kw)
    if state == "limit":
        return Verdict("unknown", note=note)
    if state == "unsat":
        return Verdict("contradictory", proof=["CONTRADICTION: the cited statements have no model"], used=sorted(used),
                       depends_on_knowledge=known, note="the premises have no model (rules with a negated condition)")
    return _decide(prog, use_knowledge, built, **kw)


def _decide(prog: Program, use_knowledge: bool = True, built: Sequence[Engine] = (), **kw) -> Verdict:
    """Entailment under all case splits: a verdict holds only if every consistent branch gives it.
    Without disjunctions this is exactly Engine(prog).answer()."""
    if prog.questions and prog.questions[0] and prog.questions[0][0] == "formula":
        return decide_formula(prog, prog.questions[0][1], use_knowledge, **kw)
    if not prog.disjunctions and not prog.drules:
        return (built[0] if built else Engine(prog, use_knowledge=use_knowledge, **kw)).answer()   # no disjunction anywhere: single engine
    try:
        ls = leaves(prog, use_knowledge, **kw)
    except RuntimeError as e:
        return Verdict("unknown", note=str(e))
    if not ls:
        root = Engine(prog, use_knowledge=use_knowledge, **kw)
        v = root.answer()
        return v if v.answer == "contradictory" else Verdict("contradictory", note="every disjunction branch is inconsistent")
    vs = [leaf.answer() for leaf in ls]
    answers = {v.answer for v in vs}
    if len(answers) == 1 and vs[0].answer != "unknown":
        v = vs[0]
        v.note = (v.note + " | " if v.note else "") + f"holds in all {len(ls)} disjunction branches"
        return v
    # ref-2.3: a ground literal (or conjunction) left "unknown" by the branches is decided by refutation with the
    # full case split, including the disjunctions that the hypothesis itself triggers (FOLIO 203x3, 2026-11-02:
    # clingo answered 11 programs the reference engine left unknown, e.g. a hypothesis whose disjunctive
    # consequences all lead to a contradiction)
    q = prog.questions[0] if prog.questions else None
    if q and q[0] not in ("universal", "disjunctive", "formula") and not any(l.vars() for l in q):
        f = q[0]
        for l in q[1:]:
            f = ("and", f, l)
        v = decide_formula(prog, f, use_knowledge, **kw)
        if v.answer != "unknown" or v.note:                  # a note here is a resource limit: keep it visible
            return v
    limit = next((v.note for v in vs if v.answer == "unknown" and "fact limit" in v.note), "")   # from any branch
    if len(answers) == 1:
        return Verdict("unknown", note=limit) if limit else vs[0]
    return Verdict("unknown", note=(f"{limit} | " if limit else "")
                   + f"disjunction: {len(ls)} branches disagree ({', '.join(sorted(answers))})")


def run(program_text: str, source_text: Optional[str] = None, **engine_kw) -> Tuple[Program, Verdict]:
    prog = parse(program_text, source_text=source_text)
    return prog, decide(prog, **engine_kw)
