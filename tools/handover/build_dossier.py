"""Build the dated dossier of the PR 88 handover trial (logbook 284), cut at a question time T.

Every source enters only with a verifiable arrival time <= T:
- GitHub: PR 88 timeline events (GitHub event time) and pushes / merges (repository activity API, `timestamp`);
- Git: a fresh repository that holds only main@T and the PR branch head pushed by T (no later object exists in it),
  plus extracted STATUS.md / LOGBOOK.md of both refs;
- Chat: Khaled's project-chat messages, the coordinator's top-level replies and the PR-88 work thread
  (created_at in [WINDOW_START, T]). Attached files (screenshots, pasted texts) are named but not included.
Excluded on purpose (not datable or not exported): the PR body (no REST edit history), project-file reports.

Inputs are raw exports saved once (see --raw): pr88.json, pr88_timeline.json, activity_branch.json,
activity_main.json (gh api), chat_p3.json (project chat page), thread_p1.json (PR-88 thread page), full_bodies.json
(full text of chat messages the page cut at 8 KB). 0 API call to Anthropic, no network at build time.

Usage: python -I tools/handover/build_dossier.py --raw RAW --repo REPO --t 2026-12-16T13:58:00Z --out DIR
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

WINDOW_START = "2026-12-15T21:45:00Z"
BRANCH = "refs/heads/claude/s0-safety-registry"
DROP_KINDS = {"message_routed", "thread_started"}
DROP_TOOLS = {"set_thread_resolved", "update_memory"}


def _relayed(path):
    """Tool results saved by the harness: a JSON list whose first item's text wraps the payload."""
    raw = open(path, encoding="utf-8").read()
    try:
        text = json.loads(raw)[0]["text"]
    except (ValueError, KeyError, IndexError, TypeError):
        text = raw
    start = min(i for i in (text.find('{"messages"'), text.find('{"thread_id"')) if i >= 0)
    return json.loads(text[start:text.rindex("}") + 1])


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", repo, *args], check=check, capture_output=True, text=True).stdout


def last_push(activity, t):
    rows = sorted((a for a in activity if a["timestamp"] <= t), key=lambda a: a["timestamp"])
    return rows[-1] if rows else None


def chat_messages(raw, t):
    full = {m["id"]: m["body"] for m in _relayed(os.path.join(raw, "full_bodies.json"))["messages"]}
    out = []
    for src, channel in (("chat_p3.json", "project_chat"), ("thread_p1.json", "pr88_thread")):
        for m in _relayed(os.path.join(raw, src))["messages"]:
            if not (WINDOW_START <= m["created_at"] <= t):
                continue
            body = full.get(m["id"], m["body"])
            body = re.sub(r"<untrusted-uploads[^>]*>.*?</untrusted-uploads[^>]*>", "[attachments not included]", body,
                          flags=re.S).strip()
            kind, extra = "text", {}
            if body.startswith("{"):
                try:
                    o = json.loads(body)
                except ValueError:
                    o = None
                if isinstance(o, dict) and "kind" in o:
                    kind = o["kind"]
                    if kind in DROP_KINDS or o.get("tool") in DROP_TOOLS:
                        continue
                    if kind == "activity" and o.get("tool") == "send_message":
                        kind, body = "relay_to_thread", o.get("content", "")
                        extra["relays_message_ids"] = o.get("relay_message_ids", [])
                    elif kind == "status":
                        body = o.get("text", "")
                    else:
                        body = o.get("text", body)
            author = m.get("author_name") or ("coordinator" if channel == "project_chat" else "thread_agent")
            if kind == "relay_to_thread":
                author = "coordinator (relay into the thread)"
            rec = {"id": m["id"], "created_at": m["created_at"], "channel": channel, "author": author,
                   "kind": kind, "body": body, **extra}
            if m.get("attachments"):
                rec["attachments_not_included"] = [a.get("filename") for a in m["attachments"]]
            out.append(rec)
    out.sort(key=lambda r: (r["created_at"], r["channel"]))
    return out


def github_view(raw, t):
    pr = json.load(open(os.path.join(raw, "pr88.json")))
    tl = json.load(open(os.path.join(raw, "pr88_timeline.json")))
    events = [{"event": "opened", "time": pr["created_at"], "actor": pr["user"]["login"]}]
    for e in tl:
        if e.get("created_at") and e["created_at"] <= t and e.get("event") not in ("committed",):
            ev = {"event": e["event"], "time": e["created_at"], "actor": (e.get("actor") or {}).get("login")}
            if e.get("rename"):
                ev["rename"] = e["rename"]
            if e.get("commit_id"):
                ev["commit_id"] = e["commit_id"]
            events.append(ev)
    titles = [e["rename"]["to"] for e in events if e["event"] == "renamed"]
    first_title = next((e["rename"]["from"] for e in tl if e.get("event") == "renamed"), pr["title"])
    view = {"number": 88, "base": "main", "head": pr["head"]["ref"],
            "title_at_T": titles[-1] if titles else first_title, "events_until_T": events,
            "note": "PR state at T is given only by events_until_T (a ready_for_review event means it was a draft "
                    "before; no merged event means not merged). The PR body is excluded: its edit history is not "
                    "datable through the REST API."}
    return view


def build(raw, repo, t, out):
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "github"))
    os.makedirs(os.path.join(out, "chat"))
    os.makedirs(os.path.join(out, "files"))
    act_b = json.load(open(os.path.join(raw, "activity_branch.json")))
    act_m = json.load(open(os.path.join(raw, "activity_main.json")))
    pb, pm = last_push(act_b, t), last_push(act_m, t)
    with open(os.path.join(out, "github", "pushes_until_T.tsv"), "w") as f:
        f.write("timestamp\tref\tactivity_type\tactor\tbefore\tafter\n")
        for a in sorted(act_b + act_m, key=lambda a: a["timestamp"]):
            if a["timestamp"] <= t and (a["ref"] == BRANCH or a["timestamp"] >= "2026-12-13"):
                f.write(f"{a['timestamp']}\t{a['ref']}\t{a['activity_type']}\t{a['actor']['login']}\t"
                        f"{a['before'][:7]}\t{a['after'][:7]}\n")
    json.dump(github_view(raw, t), open(os.path.join(out, "github", "pr88_until_T.json"), "w"), indent=1)
    msgs = chat_messages(raw, t)
    with open(os.path.join(out, "chat", "messages_until_T.jsonl"), "w", encoding="utf-8") as f:
        for m in msgs:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    # git: only main@T and branch@T
    rdir = os.path.join(out, "repo")
    subprocess.run(["git", "init", "-q", rdir], check=True)
    refs = {"main": pm["after"], "pr88-branch": pb["after"]}
    for name, sha in refs.items():
        subprocess.run(["git", "-C", rdir, "fetch", "-q", "--no-tags", os.path.abspath(repo), f"{sha}:refs/heads/{name}"],
                       check=True)
    git(rdir, "symbolic-ref", "HEAD", "refs/heads/main")
    git(rdir, "reset", "-q", "--hard", "main")
    for name in refs:
        for doc in ("STATUS.md", "LOGBOOK.md"):
            open(os.path.join(out, "files", f"{doc[:-3]}_{name}.md"), "w", encoding="utf-8").write(
                git(rdir, "show", f"{name}:{doc}"))
    readme = f"""# Dossier at T = {t}

Everything here was accessible at T, with its arrival time:
- github/pr88_until_T.json: PR 88 events up to T (GitHub event times).
- github/pushes_until_T.tsv: pushes and merges up to T (GitHub repository activity API). main@T = {pm['after'][:7]}
  (since {pm['timestamp']}); PR 88 branch (claude/s0-safety-registry) head at T = {pb['after'][:7]} (pushed {pb['timestamp']}).
- repo/: git repository holding only `main` = main@T and `pr88-branch` = branch head at T. Commit dates are author
  dates, not arrival times: a commit arrived on main at the merge time of its PR, on the branch at its push time.
- files/: STATUS.md and LOGBOOK.md of both refs, extracted.
- chat/messages_until_T.jsonl: Khaled's project-chat messages, coordinator top-level replies and the PR-88 work
  thread (agent replies, coordinator relays into the thread, condensed status lists) from {WINDOW_START} to T.
  Attachments (screenshots, pasted texts) are named, not included.
Not included: the PR body (not datable), project-file reports, exchanges with Codex or Dot outside this chat.
"""
    open(os.path.join(out, "README.md"), "w").write(readme)
    # manifest
    lines = []
    for root, dirs, files in os.walk(out):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fn in files:
            p = os.path.join(root, fn)
            if fn == "MANIFEST.tsv":
                continue
            lines.append(f"{os.path.relpath(p, out)}\t{hashlib.sha256(open(p, 'rb').read()).hexdigest()}")
    lines.sort()
    agg = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    open(os.path.join(out, "MANIFEST.tsv"), "w").write("\n".join(lines) + f"\n# aggregate\t{agg}\n")
    return {"T": t, "main": pm["after"][:7], "branch": pb["after"][:7], "messages": len(msgs), "aggregate": agg[:16]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--t", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(build(a.raw, a.repo, a.t, a.out)))
    sys.exit(0)
