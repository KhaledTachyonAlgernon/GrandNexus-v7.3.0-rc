"""Offline tests of the obligation schema (grandnexus/llm_interface/duty_schema.py): off by default and then exactly the
translator as it was; on, the instruction reaches every reading and the clauses reach only programs that use it."""
import sys
sys.path.insert(0, ".")
from grandnexus.llm_interface.translator_v5 import PROMPT_VERSION, SYSTEM_TRANSLATE, FakeClient, Translator
from grandnexus.llm_interface.duty_schema import CLAUSES, SCHEMA, add_clauses, uses_vocabulary, with_duties
from grandnexus.nexus_logic import decide, parse


class Spy(FakeClient):
    def __init__(self, replies):
        super().__init__(replies)
        self.systems = []

    def create(self, **kw):
        self.systems.append("".join(b["text"] for b in kw["system"]))
        return super().create(**kw)


def reply(p):
    return f"```nx\n{p}\n```"


TEXT = "Members must sign the register. Ana is a member. Ana did not sign the register."
RULE = 'member(V) => required(V, sign_register). @ "Members must sign the register"\nmember(ana). @ "Ana is a member"\n'
NOT_DONE = 'not done(ana, sign_register). @ "Ana did not sign the register"\n'

# 1. off by default: same system prompt, no clause, same version
spy = Spy([reply(RULE + NOT_DONE + "? breach(ana, sign_register).")])
out = Translator(client=spy).answer(TEXT, "Has Ana broken the rule?")
assert spy.systems == [SYSTEM_TRANSLATE] and out["verdict_strict"] == "unknown" and out["prompt_version"] == PROMPT_VERSION

# 2. on: the six basic conclusions
for facts, want in ((NOT_DONE, "yes"), ("", "unknown"), ('done(ana, sign_register). @ "Ana"\n', "no")):
    spy = Spy([reply(RULE + facts + "? breach(ana, sign_register).")])
    out = Translator(client=spy, duties=True).answer(TEXT, "Has Ana broken the rule?")
    assert out["verdict_strict"] == want and not out["rejections"], (facts, out)
    assert spy.systems == [with_duties(SYSTEM_TRANSLATE)] and out["prompt_version"] != PROMPT_VERSION
for facts, q, want in (("done(ana, smoke, h). ", "breach", "yes"), ("not done(ana, smoke, h). ", "breach", "no"), ("", "allowed", "no")):
    p = parse(f"forbidden(ana, smoke, h). {facts}? {q}(ana, smoke, h).")
    assert add_clauses(p) and decide(p, use_knowledge=False).answer == want, (facts, q)
p = parse("required(ana, sign). ? done(ana, sign).")
assert add_clauses(p) and decide(p, use_knowledge=False).answer == "unknown", "a duty is never a fact"

# 3. the corrective round and the reflection keep the instruction; direct() never gets it
spy = Spy([reply("member(ana).\n? member(ana)."), reply('member(ana). @ "Ana is a member"\n? member(ana).'),
           reply('member(ana). @ "Ana is a member"\n? member(ana).'), "yes"])
tr = Translator(client=spy, duties=True)
assert tr.translate(TEXT, "q")["corrective_rounds"] == 1
tr.reflect_correction(TEXT, "q", "x", "no", "yes")
assert all("required(W, A)" in s for s in spy.systems) and len(spy.systems) == 3
tr.direct(TEXT, "q")
assert "required(W, A)" not in spy.systems[3]

# translate() itself adds nothing: the living memory stores what it returns
r = Translator(client=FakeClient([reply(RULE + "? breach(ana, sign_register).")]), duties=True).translate(TEXT, "q")
assert len(r["parsed"].rules) == 1

# 4. the clauses come only with the vocabulary, wherever it stands; ids never collide
for s, want in (("cat(tom). ? cat(tom).", False), ("done(tom, run). ? done(tom, run).", False),
                ("cat(tom). ? cat(tom) & breach(tom, run).", True), ("cat(V) => allowed(V, run) | big(V). ? big(t).", True),
                ("cat(t) | forbidden(t, run). ? cat(t).", True), ("cat(t). ? cat(V) => required(V, run).", True),
                ("cat(t) & breach(t, run) => sad(t). ? sad(t).", True), ("cat(t). ? not (cat(t) | allowed(t, run)).", True)):
    p = parse(s)
    n = len(p.rules)
    assert not p.rejections and uses_vocabulary(p) is want and add_clauses(p) is want, s
    assert len(p.rules) == n + (len(CLAUSES) if want else 0)
    sids = [x[1] for x in p.facts + p.disjunctions] + [r.sid for r in p.rules + p.drules]
    assert len(sids) == len(set(sids)), (s, sids)
assert SCHEMA.startswith("11. ") and len(CLAUSES) == 10
print("PASS: obligation schema, off by default, conditional clauses")
