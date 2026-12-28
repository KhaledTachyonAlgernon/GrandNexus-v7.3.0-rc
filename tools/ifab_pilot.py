"""Offline IFAB Law 12 development pilot. See docs/sandbox/ifab.md."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter_ns as clock

import rule_memory as gn
from audit_proof import audit, require
from conclusion_registry import canonical, digest
from ifab_sources import load_sources, read_clause, supplied_clause

ARMS = ("memory", "structured", "formal")
FIELDS = dict(publish={"op", "id", "edition"}, withdraw={"op", "id"}, reload={"op"},
              ask={"op", "id", "edition", "inside", "control", "ms"})
SCOPE = "keeper_hand_arm_before_release_this_clause_only"
POLICY = "not_exceeded_implies_no_trigger_for_this_clause_only_v1"


def validate(case, docs):
    require(isinstance(case, dict) and set(case) == {"events"} and
            isinstance(case["events"], list), "expected events")
    used, live = set(), set()
    for event in case["events"]:
        require(isinstance(event, dict) and isinstance(event.get("op"), str) and
                set(event) == FIELDS.get(event["op"]), "invalid event")
        op = event["op"]
        if op == "reload":
            continue
        key = gn.occurrence(event["id"])
        require(key.isascii() and key.isprintable(), "invalid id")
        if op == "withdraw":
            require(key in live, "inactive publication")
            live.remove(key)
            continue
        require(isinstance(event["edition"], str) and event["edition"] in docs, "edition")
        require(key not in used, "reused id")
        used.add(key)
        if op == "publish":
            live.add(key)
            continue
        require(all(event[k] is None or type(event[k]) is bool for k in ("inside", "control")),
                "expected boolean or null")
        ms = event["ms"]
        require(ms is None or (type(ms) is int and ms >= 0), "expected nonnegative integer ms or null")


def active(journal):
    # Reuse #111's occurrence projection. An edition identifies one immutable,
    # hash-checked excerpt in this pilot. IDs and content are different objects.
    edits = (dict(op="tell", id=e["id"], text=e["edition"]) if e["op"] == "publish"
             else dict(op="retract", id=e["id"]) for e in journal)
    return {edition: key for key, edition in gn.project(edits, False).items()}


def premises(rule, exceeded):
    target = "trigger_" + rule["restart"]
    # The second implication is our explicit, local decision convention.
    facts = {"inside": "inside.", "control": "control.",
             "guard": "exceeded." if exceeded else "not exceeded.",
             "excerpt": f"inside & control & exceeded => {target}.",
             "policy": f"not exceeded => not {target}."}
    return facts, target


def decide(arm, docs, journal, q, cache, cost):
    edition = q["edition"]
    source = active(journal).get(edition)
    row = dict(id=q["id"], edition=edition, source=source, answer="abstain",
               reason=None, exceeded=None, proof=None)
    if source is None:
        return dict(row, reason="missing_source")
    if q["inside"] is not True or q["control"] is not True or q["ms"] is None:
        return dict(row, reason="out_of_scope")
    loc, text = docs[edition]
    key = edition, loc["article"], loc["excerpt_sha256"]
    if key in cache:
        cost["hits"] += 1
    elif arm == "formal":
        cache[key] = supplied_clause(edition)
        cost["supplied"] += 1
    else:
        cache[key] = read_clause(text)
        cost["reads"] += 1
    rule = cache[key]
    if rule is None:
        return dict(row, reason="unreadable")
    require(rule["comparator"] == ">", "unsupported comparator")
    exceeded = q["ms"] > rule["limit_ms"]
    proof = dict(scope=SCOPE, question=q, source=source, locator=loc,
                 journal_sha256=digest(journal), rule=rule, policy=POLICY,
                 origin="supplied" if arm == "formal" else "reader",
                 guard=dict(ms=q["ms"], comparator=">", limit_ms=rule["limit_ms"],
                            exceeded=exceeded, computed_by="integer_adapter"),
                 packet=None)
    if arm == "structured":
        trigger = exceeded
    else:
        facts, target = premises(rule, exceeded)
        start = clock()
        result, packet = gn.infer({k: gn.Reading(v, v) for k, v in facts.items()}, target)
        cost["nx_ns"] += clock() - start
        cost["nx_calls"] += 1
        if result["answer"] not in ("yes", "no"):
            return dict(row, reason="inconclusive")
        trigger = result["answer"] == "yes"
        proof["packet"] = packet
    answer = rule["restart"] if trigger else "none"
    return dict(row, answer=answer, exceeded=exceeded, proof=dict(proof, answer=answer))


def run_segment(events, journal, docs):
    """Cold content caches, never cache a decision or a publication ID."""
    results = {}
    for arm in ARMS:
        start = clock()
        log, rows, cache = list(journal), [], {}
        cost = dict(reads=0, hits=0, supplied=0, nx_calls=0, nx_ns=0)
        active(log)
        for event in events:
            if event["op"] == "ask":
                rows.append(decide(arm, docs, log, event, cache, cost))
            else:
                log.append(event)
        cost["arm_ns"] = clock() - start
        results[arm] = dict(rows=rows, cost=cost)
    return results, log


def checkpoint(path, journal):
    data = canonical(dict(format="ifab-1", journal=journal, sha256=digest(journal))).encode()
    path.write_bytes(data)
    return len(data)


def restore(path, docs, expected):
    state = json.loads(path.read_bytes())
    require(state.get("format") == "ifab-1" and
            digest(state["journal"]) == state["sha256"] == expected, "snapshot mismatch")
    journal = state["journal"]
    validate(dict(events=journal), docs)
    require(all(e["op"] in ("publish", "withdraw") for e in journal), "non-edit in journal")
    return journal


def resume(folder, events, journal):
    with tempfile.TemporaryDirectory(prefix="gn-ifab-") as directory:
        path = Path(directory) / "journal.json"
        size = checkpoint(path, journal)
        # Only the checkpoint carries the publications into a fresh interpreter.
        cmd = [sys.executable, "-B", str(Path(__file__).resolve()), "--pdf-dir", str(folder),
               "--resume", str(path), digest(journal)]
        child = subprocess.run(cmd, input=canonical(events).encode(), stdout=subprocess.PIPE,
                               check=True)
        result = json.loads(child.stdout)
        require(result["pid"] != os.getpid(), "restart failed")
        return result, size


def run(case, docs, folder, load_ns=0):
    start = clock()
    validate(case, docs)
    segments = [[]]
    for event in case["events"]:
        if event["op"] == "reload":
            segments.append([])
        else:
            segments[-1].append(event)
    combined = {arm: dict(rows=[], cost={}) for arm in ARMS}
    journal = []
    restarts = []
    for index, events in enumerate(segments):
        if not index:
            partial, journal = run_segment(events, journal, docs)
        else:
            before = clock()
            loaded, size = resume(folder, events, journal)
            restarts.append(dict(pid=loaded["pid"], journal_sha256=digest(journal),
                                 bytes=size, segment_wall_ns=clock() - before,
                                 pdf_load_ns=loaded["pdf_load_ns"]))
            partial, journal = loaded["result"], loaded["journal"]
        for arm, part in partial.items():
            combined[arm]["rows"].extend(part["rows"])
            cost = combined[arm]["cost"]
            for field, value in part["cost"].items():
                cost[field] = cost.get(field, 0) + value
    combined["shared"] = dict(pid=os.getpid(), reloads=restarts, pdf_load_ns=load_ns,
                              history_ns=clock() - start)
    return combined


def verify(case, result, docs):
    """Check rows against the original input and pinned manual encoding, without read_clause."""
    validate(case, docs)
    log, live, index = [], {}, 0
    for q in case["events"]:
        op = q["op"]
        if op == "reload":
            continue
        if op != "ask":
            log.append(q)
            if op == "publish":
                live[q["id"]] = q["edition"]
            else:
                del live[q["id"]]
            continue
        edition = q["edition"]
        source = next((k for k in reversed(live) if live[k] == edition), None)
        reason = None
        if source is None:
            reason = "missing_source"
        elif not (q["inside"] and q["control"]) or q["ms"] is None:
            reason = "out_of_scope"
        rule = supplied_clause(edition)
        above = None if reason else q["ms"] >= rule["limit_ms"] + 1
        answer = "abstain" if reason else (rule["restart"] if above else "none")
        for arm in ARMS:
            row = result[arm]["rows"][index]
            expected = dict(id=q["id"], edition=edition, source=source, reason=reason,
                            exceeded=above, answer=answer)
            require("proof" in row and canonical({k: v for k, v in row.items() if k != "proof"})
                    == canonical(expected), "response mismatch")
            proof = row["proof"]
            if reason:
                require(proof is None, "evidence on refusal")
                continue
            packet = proof["packet"]
            if arm == "structured":
                require(packet is None, "unexpected NX")
            else:
                facts, target = premises(rule, above)
                program = "\n".join([*facts.values(), f"? {target}."])
                require(packet["program"] == program and
                        packet["claim"] == ("yes" if above else "no") and
                        audit(packet)["status"] == "verified", "invalid NX support")
            want = dict(scope=SCOPE, question=q, source=source, locator=docs[edition][0],
                        journal_sha256=digest(log), rule=rule, policy=POLICY,
                        origin="supplied" if arm == "formal" else "reader",
                        guard=dict(ms=q["ms"], comparator=">", limit_ms=rule["limit_ms"],
                                   exceeded=above, computed_by="integer_adapter"),
                        answer=answer, packet=packet)
            require(canonical(proof) == canonical(want), "source, facts, or guard mismatch")
        index += 1
    require(all(len(result[a]["rows"]) == index for a in ARMS), "extra rows")
    return index


def demo():
    first, second = "2024/25", "2025/26"

    def ask(key, edition, ms, control=True, inside=True):
        return dict(op="ask", id=key, edition=edition, ms=ms, control=control, inside=inside)

    return dict(events=[
        dict(op="publish", id="old", edition=first),
        ask("q1", first, 6000), ask("q2", first, 6001), ask("q3", first, 7000),
        dict(op="publish", id="new", edition=second),
        ask("q4", second, 7000), ask("q5", second, 8000), ask("q6", second, 8001),
        ask("q7", first, 7000), ask("q8", second, None),
        dict(op="publish", id="copy", edition=second),
        ask("q9", second, 9000), dict(op="withdraw", id="copy"),
        ask("q10", second, 9000), dict(op="reload"),
        ask("q11", second, 9000), ask("q12", first, 7000),
        dict(op="withdraw", id="new"), ask("q13", second, 9000),
        ask("q14", second, None, False), ask("q15", first, 6500, None),
        ask("q16", first, 7000, inside=False), ask("q17", first, 7000),
    ])


def public_summary(result, docs):
    n = verify(demo(), result, docs)
    summary = {}
    for arm in ARMS:
        rows = result[arm]["rows"]
        refusals = sum(r["answer"] == "abstain" for r in rows)
        summary[arm] = dict(checked=n, justified=n - refusals, refusals=refusals,
                            local_none=sum(r["answer"] == "none" for r in rows),
                            cost=result[arm]["cost"])
    return dict(summary=summary, shared=result["shared"],
                trace=[[r["id"], r["source"], r["answer"], r["reason"]]
                       for r in result["memory"]["rows"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--jsonl", action="store_true", help="one history per line")
    mode.add_argument("--verify", action="store_true", help="one {case, result} per line")
    mode.add_argument("--dry-run", action="store_true", help="check the two public excerpts")
    mode.add_argument("--resume", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    start = clock()
    docs = load_sources(args.pdf_dir)
    elapsed = clock() - start
    if args.resume:
        log = restore(Path(args.resume[0]), docs, args.resume[1])
        segment = json.load(sys.stdin)
        validate(dict(events=log + segment), docs)
        require(all(e["op"] != "reload" for e in segment), "nested reload")
        parts, log = run_segment(segment, log, docs)
        output = dict(pid=os.getpid(), result=parts, journal=log, pdf_load_ns=elapsed)
    elif args.dry_run:
        import pypdf

        sources = []
        for edition, (loc, text) in docs.items():
            rule = read_clause(text)
            require(rule == supplied_clause(edition), "reading differs from hand encoding")
            sources.append(dict(locator=loc, rule=rule, legacy_refusal=gn.read(text, "keeper").reason))
        files = gn.fingerprints()["sha256_lf"]
        for name in ("tools/ifab_pilot.py", "tools/ifab_sources.py"):
            data = (gn.ROOT / name).read_bytes().replace(b"\r\n", b"\n")
            files[name] = sha256(data).hexdigest()
        output = dict(sources=sources, pypdf=pypdf.__version__, engine=gn.ENGINE_VERSION,
                      python=sys.version.split()[0], pdf_load_ns=elapsed, sha256_lf=files,
                      code_sha256=digest(files), demo_sha256=digest(demo()))
    elif args.jsonl or args.verify:
        for i, line in enumerate(sys.stdin):
            try:
                item = json.loads(line)
                if args.verify:
                    output = dict(verified=True, questions=verify(item["case"], item["result"], docs))
                else:
                    output = run(item, docs, args.pdf_dir, elapsed if i == 0 else 0)
            except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                output = dict(error=str(exc))
                if args.verify:
                    output["verified"] = False
            print(canonical(output), flush=True)
        return
    else:
        output = public_summary(run(demo(), docs, args.pdf_dir, elapsed), docs)
    print(canonical(output))


if __name__ == "__main__":
    main()
