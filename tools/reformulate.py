"""Learn scoped English readings from source-attributed confirmations (LOGBOOK 333).

No access to a gold rule or an item ID at prediction time. The memory contains
operators on two signed slots, not the training words. Only the public training
file is loaded. English confirmation is a human judgment, not a theorem.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_proof import audit, require  # noqa: E402
from audit_translation import Reader, GENERIC, PRONOUNS, terms  # noqa: E402

ROOT = Path(__file__).resolve().parent
TRAIN = ROOT / "reformulation_a.json"
MODES = ("none", "raw", "validated")
MAX_EXAMPLES = 32
UNSAFE = re.compile(r"\b(?:or|nor|either|neither|except|exactly|merely|mostly|sometimes|"
                    r"possibly|rarely|most|some|almost|unlike|without|nevertheless|non|none|never|nobody|nothing|few|cannot)\b")


def clean(source):
    require(isinstance(source, str) and len(source) < 500, "input")
    s = " ".join(source.lower().split()).removesuffix(".")
    require(re.fullmatch(r"[a-z0-9_, ]+", s) and not UNSAFE.search(s), "scope")
    require(not re.search(r"\bnot (?:only|every|all|both|any)\b", s), "scope")
    return s


def atom(lit):
    return lit.removeprefix("not ")


def flip(lit):
    return atom(lit) if lit.startswith("not ") else "not " + lit


def rule(person, left, right):
    require(1 <= len(left) <= 3 and 1 <= len(right) <= 3, "arity")
    names = [atom(v) for v in (*left, *right)]
    require(len(names) == len(set(names)) and person not in names, "repeated_role")
    return {"subject": person, "if": list(left), "then": list(right)}


def direct(text):
    """The same strict reader in all three modes. One body, conjunctive heads."""
    r = Reader()
    rows = r.read(clean(text) + ".")
    require(rows and all(c.body == rows[0].body for c in rows), "one_rule")
    return rule(r.person or "*", rows[0].body, [c.head for c in rows])


@dataclass(frozen=True)
class Frame:
    cue: str
    person: str
    left: tuple
    right: tuple
    shape: str

    @property
    def key(self):
        return (self.cue, self.shape, "generic" if self.person == "*" else "named")


def predicate(s, reader):
    """Extract signed slots without assigning the direction of the arrow."""
    s = re.sub(r"^(?:being |to be |be )", "", s)
    if re.match(r"^\w+ (?:can|may|must|will) be ", s):
        require(s.split()[0] in GENERIC | PRONOUNS, "subject_agreement")
        s = re.sub(r"^\w+ (?:can|may|must|will) be ", "", s)
    if re.match(r"^(?:someone|somebody|anyone|everyone|something|anybody|everything|"
                r"one|a person|a person who|they|he|she|it) (?:is|are) ", s):
        s = re.sub(r"^.*? (?:is|are) ", "", s, count=1)
    s = re.sub(r" and (?:being |to be |be )", " and ", s)
    # The pronoun/generic forms above are already stripped. A remaining
    # plural subject is not evidence for a named individual.
    require(not re.match(r"^[a-z0-9_]+ are ", s), "plural_subject")
    if re.match(r"^[a-z0-9_]+ is ", s):
        return reader.predication(s)
    require(not re.search(r"\b(?:only|if|unless|must|then|requires|needs)\b", s), "operator")
    return terms(s)


def frame(text):
    """Surface segmentation. No trained predicate or entity is consulted."""
    s = clean(text)
    require(not re.search(r"\bno\b", s), "negative_quantifier")
    r = Reader()
    if s.startswith("only ") and not s.startswith(("only if ", "only when ")):
        # Parse a subject restriction in isolation as an ordinary universal.
        p = s[5:].replace(" can be ", " are ").replace(" may be ", " are ")
        pair = re.fullmatch(r"(\w+) and (\w+) (\w+s) are (.+)", p)
        if pair:
            x, y, plural, head = pair.groups()
            p = f"{plural} who are {x} and {y} are {head}"
        if re.match(r"those (?:who|that) ", p):
            p = re.sub(r"^those (?:who|that) ", "everyone who ", p)
        elif not p.startswith(("anyone who ", "everyone who ", "whoever ")):
            singular = re.match(r"an? ", p)
            require(singular or re.match(r"(?:\w+ )?\w+s (?:are|who|that|which) ", p),
                    "focus_scope")
            p = ("every " if singular else "all ") + re.sub(r"^an? ", "", p)
        first = direct(p)
        return Frame("only", "*", tuple(first["if"]), tuple(first["then"]), "restrictor")

    # Named or generic predications on either side of a connective.
    cue = r"only if|only when|provided that|provided|as long as|unless|whenever"
    front = re.fullmatch(rf"({cue}) (.+?), (?:then )?(.+)", s)
    back = re.fullmatch(rf"(.+?) (?:, )?({cue}) (.+)", s.replace(", ", " "))
    if front or back:
        if front:
            marker, condition, matrix = front.groups()
            matrix = re.sub(r"^(is|are) (\w+) ", r"\2 \1 ", matrix)
        else:
            matrix, marker, condition = back.groups()
        a, b = predicate(matrix, r), predicate(condition, r)
        require(not (marker == "unless" and len(b) != 1), "negated_conjunction")
        return Frame(marker, r.person or "*", tuple(a), tuple(b), "modified")

    # Relation between two explicitly delimited properties.
    # The complete marker becomes the key. Even a previously unseen marker
    # can be taught, but it never borrows a neighbouring marker's direction.
    link = (r"is (?:a )?[a-z]+(?: condition)? for|is [a-z]+ to be|"
            r"requires|needs|implies|guarantees")
    rel = re.fullmatch(rf"(.+?) ({link}) (.+)", s)
    if rel:
        a, marker, b = rel.groups()
        left, right = predicate(a, r), predicate(b, r)
        return Frame(marker, r.person or "*", tuple(left), tuple(right), "relation")

    purpose = re.fullmatch(r"(?:in order )?to be (.+?), (\w+) must be (.+)", s)
    if purpose:
        goal, who, required = purpose.groups()
        if who not in GENERIC | PRONOUNS | {"one"}:
            r.subject(who)
        return Frame("to be ... must be", r.person or "*", terms(goal), terms(required), "purpose")
    raise ValueError("unrecognized_frame")


@dataclass(frozen=True)
class Operator:
    reverse: bool
    negate_right: bool = False

    def apply(self, f):
        left, right = f.left, f.right
        if self.negate_right:
            require(len(right) == 1, "negated_conjunction")
            right = (flip(right[0]),)
        return rule(f.person, right, left) if self.reverse else rule(f.person, left, right)


def first_reading(f):
    """Unconfirmed compositional proposal, fixed before reading confirmations.

    Treat modified clauses as ordinary postposed conditions and subject
    restrictors as universals. For lexical relations keep argument order.
    """
    return Operator(f.shape == "modified", f.cue == "unless").apply(f)


def role_signature(r):
    return r["subject"], frozenset(r["if"]), frozenset(r["then"])


def truth(r, world):
    def holds(v):
        return world[atom(v)] != v.startswith("not ")
    return not all(map(holds, r["if"])) or all(map(holds, r["then"]))


def entails(a, b):
    body = " & ".join(a["if"])
    clauses = [body + " => " + x + "." for x in a["then"]]
    query = "not (" + " & ".join(b["if"]) + ") | (" + " & ".join(b["then"]) + ")"
    dossier = dict(program="\n".join(clauses + ["? " + query + "."]), claim="yes",
                   used=[f"s{i+1}" for i in range(len(clauses))])
    return audit(dossier)["status"] == "verified"


def equivalent(a, b):
    if a["subject"] != b["subject"]:
        return False
    names = sorted({atom(x) for r in (a, b) for x in (*r["if"], *r["then"])})
    if len(names) > 6:
        return False
    for vals in itertools.product((False, True), repeat=len(names)):
        world = dict(zip(names, vals))
        if truth(a, world) != truth(b, world):
            return False
    return entails(a, b) and entails(b, a)


def infer(f, reading):
    matches = []
    for op in (Operator(False), Operator(True), Operator(False, True), Operator(True, True)):
        if op.negate_right and len(f.right) != 1:
            continue
        if role_signature(op.apply(f)) == role_signature(reading):
            matches.append(op)
    require(len(matches) == 1, "unidentified_operator")
    return matches[0]


@dataclass(frozen=True)
class Learned:
    op: Operator | None
    origins: tuple


def learn(samples, validated):
    """The two memories differ only in which reading supervises each update."""
    require(len(samples) <= MAX_EXAMPLES, "capacity")
    memory = {}
    seen = set()
    for sample in samples:
        origin = sample["id"]
        require(origin and origin not in seen, "origin")
        seen.add(origin)
        f = frame(sample["source"])
        initial = first_reading(f)
        reading = direct(sample["confirmed"]) if validated else initial
        op = infer(f, reading)
        if validated:
            require(equivalent(op.apply(f), reading), "audit_failed")
        previous = memory.get(f.key)
        if previous is not None and previous.op != op:
            op = None  # Disagreement quarantines this key, even after a later update.
        memory[f.key] = Learned(op, (previous.origins if previous else ()) + (origin,))
    return memory


def read(source, memory):
    try:
        try:
            f = frame(source)
        except ValueError:
            return direct(source), None
        # A labelled lesson can supply named scope for A29. At transfer,
        # "X must be" has no singular agreement. Abstain in every arm.
        if f.shape == "purpose" and f.person != "*":
            return None, None
        entry = memory.get(f.key)
        if entry is None:
            return direct(source), None
        if entry.op is None:
            return None, entry
        return entry.op.apply(f), entry
    except (ValueError, TypeError, RecursionError):
        return None, None


def load_a():
    return json.loads(TRAIN.read_text(encoding="utf-8"))


def memories(samples):
    return {"none": {}, "raw": learn(samples, False), "validated": learn(samples, True)}


def predict(source, banks):
    return {mode: read(source, banks[mode])[0] for mode in MODES}


def digest(path):
    # Git normalizes these text assets to LF, including on Windows.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()
    banks = memories(load_a())
    if args.dry_run:
        paths = [Path(__file__), TRAIN, ROOT / "audit_proof.py", ROOT / "audit_translation.py",
                 ROOT.parent / "grandnexus/nexus_logic/core.py"]
        print(json.dumps({"sha256_lf": {p.name: digest(p) for p in paths},
                          "capacity": MAX_EXAMPLES, "rules": {m: len(banks[m]) for m in MODES}},
                         indent=2))
        return
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        try:
            item = json.loads(line)
            require(isinstance(item, dict) and set(item) == {"source"}, "source_only")
            result = predict(item["source"], banks)
        except (ValueError, RecursionError):
            result = dict.fromkeys(MODES)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
