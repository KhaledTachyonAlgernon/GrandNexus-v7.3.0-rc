"""Logbook 378: "unknown; yes if <background lines>". Offline, 0 API call."""
import sys
import time
sys.path[:0] = [".", "tools"]
from check_conditions import violations                                                     # noqa: E402
from grandnexus.cognition.reasoning.text_reasoner import TextReasoner                       # noqa: E402
from grandnexus.llm_interface.translator_v5 import FakeClient, Translator                   # noqa: E402
from grandnexus.nexus_logic import conditional_answer, decide, parse                        # noqa: E402
import grandnexus.nexus_logic.conditions as M                                               # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    fails += not ok
    print(("PASS" if ok else "FAIL"), name, info if not ok else "")


def groups(text, **kw):
    prog = parse(text)
    assert not prog.rejections, prog.rejections
    r = conditional_answer(prog, **kw)
    if r:
        bad = [b for b in violations(prog, r) if not b.startswith("note")]
        check("   independent solver agrees", not bad, bad)
    return r, sorted((s["answer"], s["lines"]) for s in r["sets"]) if r else []


r, g = groups("request(felix). refused(museum, felix).\n* refused(X, Y) => not approved(X, Y).\n* bird(X) => animal(X).\n? approved(museum, felix).")
check("only the needed line is named", g == [("no", ["refused(X, Y) => not approved(X, Y)"])], g)
check("the text keeps 'unknown' first", r["text"] == "unknown; no if [refused(X, Y) => not approved(X, Y)]", r["text"])
_, g = groups("a. * a => b. * b => c. * a => d. ? c.")
check("two lines needed together", g == [("yes", ["prop(a) => prop(b)", "prop(b) => prop(c)"])], g)
_, g = groups("a. c. * a => b. * c => b. ? b.")
check("two separate ways", g == [("yes", ["prop(a) => prop(b)"]), ("yes", ["prop(c) => prop(b)"])], g)
r, g = groups("a. c. * a => b. * c => not b. ? b.")
check("yes and no are both shown, with the conflict said", [x[0] for x in g] == ["no", "yes"] and r["conflict"], g)
_, g = groups("a. not b. * a => b. * a => c. ? c.")
check("a line that contradicts the text is never named", g and all("b" not in str(x[1]) for x in g), g)
check("no condition: firm answer known", groups("a. * a => b. ? a.")[0] is None)
check("no condition: contradictory text", groups("a. not a. * a => b. ? b.")[0] is None)
check("no condition: the lines do not settle it", groups("a. * a => b. ? c.")[0] is None)
check("no condition: the line is the answer itself", groups("a. * b. ? b.")[0] is None)
check("no condition: no background line", groups("a. a => b. ? c.")[0] is None)
_, g = groups("dog(rex) | cat(rex). * dog(X) => animal(X). * cat(X) => animal(X). * fish(X) => animal(X). ? animal(rex).")
check("both lines of a case split are named", g == [("yes", ["dog(X) => animal(X)", "cat(X) => animal(X)"])], g)
_, g = groups("whale(V) => mammal(V). * mammal(V) => animal(V). ? whale(X) => animal(X).")
r, g5 = groups("e(V, W) => r(V, W). * r(V, W) => s(V). ? e(A, B) & e(C, D) & e(E, A) => s(A).")
check("universal question with five variables: the checker answers", len(g5) == 1, g5)
check("universal question", g == [("yes", ["mammal(V) => animal(V)"])], g)

big = "n(a). n(b). n(c). n(d). n(X) & n(Y) => e(X, Y). p(a). * p(X) => q(X). ? q(a)."
check("enough room: shown", conditional_answer(parse(big)) is not None)
for lim in range(1, 24):
    v = decide(parse(big), use_knowledge=False, max_facts=lim)
    if not M.finished_unknown(v) and conditional_answer(parse(big), max_facts=lim) is not None:
        check(f"stopped search shows nothing (limit {lim})", False)
check("a stopped firm search is not a finished unknown", not M.finished_unknown(decide(parse(big), use_knowledge=False, max_facts=5)))
many = "a0. " + " ".join(f"* a{i} => a{i + 1}." for i in range(9)) + " ? a9."
r, g = groups(many)
check("many lines: one group found, search said incomplete", len(g) == 1 and len(g[0][1]) == 9 and not r["complete"], g)

wide = " ".join(f"a{i}. * a{i} => g." for i in range(40)) + " ? g."
t0 = time.time()
r = conditional_answer(parse(wide))
check("40 lines, each enough alone: fast and all listed", len(r["sets"]) == 40 and r["complete"] and time.time() - t0 < 5, time.time() - t0)
pairs = " ".join(f"* a{i}. * a{i} => g." for i in range(20)) + " b. ? g & b."
t0 = time.time()
r = conditional_answer(parse(pairs), max_runs=10 ** 6)
check("many skipped groups: the walk is bounded and said incomplete", (r is None or not r["complete"]) and time.time() - t0 < 20, time.time() - t0)

# Antigravity's counterexamples on a40f2df (STOP of 2027-01-02)
check("1A who is who does not change when a line is dropped", groups("""same(typical_felix, guest). not passenger(guest). ticket(felix).
passenger(X) => allowed(X). * ticket(X) => passenger(X). * unrelated(typical_felix). ? allowed(felix).""")[0] is None)
if "_premises_state" in M.decide.__globals__:       # needs the engine of PR 121, which looks for a model of the premises
    check("1B an individual named only under prop/2 is seen", groups("""ok(d). prop(a, k) => prop(b, k). prop(a, k) => not prop(b, k).
* not prop(a, X) => prop(c, X). * not prop(a, X) => not prop(c, X). * ok(X) & prop(a, X) => goal. ? goal.""")[0] is None)
check("2 a value that holds in one branch only", groups("a | b. * a => p(c1). * b => p(c2). ? p(X).")[0] is None)
_, g = groups("a | b. * a => p(c1). * b => p(c1). * b => p(c2). ? p(X).")
check("2 a value that holds in every branch is shown", len(g) == 1 and g[0][1] == ["prop(a) => p(c1)", "prop(b) => p(c1)"], g)
alone = "not p(a). * not p(X) => q. * q => p(b). ? p(b)."
for lim in (None, *range(1, 30)):
    if groups(alone, **({"max_facts": lim} if lim else {}))[0] is not None:
        check(f"3 lines that settle the question without the text (limit {lim})", False)


def with_engine(fake, prog):
    """conditional_answer with a replaced decide(); the real one is always put back."""
    M.decide = lambda p, *x, **k: fake(p, k) or real(p, *x, **k)
    try:
        return conditional_answer(prog)
    finally:
        M.decide = real


real = M.decide
stop = M.Verdict("unknown", note="too many disjunction branches")
no_text = lambda p: not any(sid.startswith("s") and not kn for _, sid, kn in p.facts)
prog = parse("a. b. * a => c. ? c.")
check("3 control: shown when every search is finished", conditional_answer(prog) is not None)
r = with_engine(lambda p, k: stop if k.get("use_knowledge") and no_text(p) else None, prog)
check("3 the check without the text stopped by the branch limit (simulated): nothing shown", r is None, r)
prog = parse("a. not b. * a => b. * a => c. ? c.")
r = with_engine(lambda p, k: stop if k.get("use_knowledge") and sum(r.knowledge for r in p.rules) == 2 else None, prog)
check("3 the conflict is said even when the run with all the lines is stopped", r is not None and r["conflict"], r)

calls = []
M.decide = lambda *a, **k: calls.append(1) or real(*a, **k)
for t in ("a. * a => b. ? a.", "a. a => b. ? c."):
    p = parse(t)
    conditional_answer(p, real(p, use_knowledge=False), real(p))
M.decide = real
check("no extra engine run when there is nothing to say", not calls, calls)

reply = '```nx\nrefused(museum, felix). @ "The museum refused Felix"\n* refused(X, Y) => not approved(X, Y).\n? approved(museum, felix).\n```'
text = "The museum refused Felix. Did the museum approve Felix?"
out = TextReasoner(nx_translator=Translator(client=FakeClient([reply]))).answer(text)
check("text reasoner: the answer stays unknown", out["answer"] == out["strict_answer"] == "unknown" and out["confidence"] == 0.0)
check("text reasoner: the condition is beside it", out["conditional"]["text"].startswith("unknown; no if [refused"), out["conditional"])
print("FAIL" if fails else "PASS", f"test_conditions_378: {fails} failure(s)")
sys.exit(bool(fails))
