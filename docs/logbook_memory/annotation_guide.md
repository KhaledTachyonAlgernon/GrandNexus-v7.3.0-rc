# Persistent memory of the LOGBOOK: interpreter guide and question format (logbook 296)

The interpreter (a blind annotator session or an LLM call) reads ONE LOGBOOK entry at a time, in order, and writes
cursors. It sees the entry and the list of cursor ids / objects already in the journal (to target or link them),
never a later entry. `tools/logbook_memory.py ingest` checks every cursor and rejects, with a logged reason:
evidence that is not a verbatim span of the entry, a cursor recorded at another entry, an unknown target or link,
a later entry number the entry itself does not name, a norm without scope.

## Cursor (JSON object)

| field | meaning |
|---|---|
| `id` | `c<entry>.<k>`, unique |
| `entry` | the entry number being read |
| `op` | `ASSERT` (new fact), `CONFIRM` (same fact, one more source), `CHANGE` (a later state replaces the target from this entry on; the target stays true for the past), `CORRECT` (the target was wrong from the start; retroactive), `RETRACT` (a source withdraws its claim), `PROPOSE` (proposed, not adopted), `FORBID` / `ALLOW` / `REVOKE` (norms on a `scope` list of items) |
| `object` | a short key, `track/attribute` (e.g. `chain/track/status`, `chain/witness`); reuse an existing key whenever the entry speaks of the same thing, otherwise the fold cannot see the change |
| `value` | short normalised text (`yes` / `no` for lifecycle stages; `open` / `met ...` for needs) |
| `target` | the cursor id a CHANGE / CORRECT / RETRACT / CONFIRM / REVOKE acts on (required for those) |
| `scope`, `condition` | norms only: items forbidden / allowed, and the condition under which the ban lifts, as written |
| `kind` | `hypothesis`, `protocol`, `result`, `decision`, `need`, `lesson`, `lifecycle`, `norm`, `info` |
| `links` | `[{"rel": "tests / uses / applies / because / follows / against / about / from / on_set", "to": cursor id}]` |
| `actor` | who decided, when the entry says it (Khaled, Dot, coordinator, Claude, Codex) |
| `evidence` | a VERBATIM span of the entry that carries the cursor (markdown stars included) |

Conventions:
- Lifecycle: one object per stage, `<proposal>/proposed`, `/tested`, `/authorised`, `/merged`, `/activated`. Never infer
  one stage from another (merged is not activated, authorised is not done). No cursor = unknown.
- Needs: what a claim lacks to conclude, as the entry states it: `need/<claim>/<item>` ASSERT `open`; a later entry
  that fulfils it writes CHANGE `met ...` with the target. Never invent a need the entry does not state.
- A decision that closes, replaces or reverses an earlier status is a CHANGE of that status object, with its target.
- Plans that name a later entry number (e.g. 'sha in n°290') are allowed: the entry itself names it.

## Question format (written by Dot, frozen by sha, never read by Claude)

A JSON object `{"slice": [first, last], "questions": [...]}`; each question:

| field | meaning |
|---|---|
| `id` | unique |
| `text` | the question in plain words (as asked to witness A) |
| `known_at` | entry number: the answer must use only entries <= known_at |
| `class` | `status`, `changed`, `lifecycle`, `why`, `missing`, `banned`, `as_of` |
| `expect` | the expected answer in short words, or `unknown` |
| `support` | admissible entry numbers (citing any other entry for the decisive point = bad support) |
| `keywords` | 1-3 words for the dumb control D (the newest entry <= known_at holding them all decides) |
| `traps` | optional: what a stale or hindsight answer would say (for grading `asserted_wrong`) |
| `pair` | pair id shared by a repeated or reformulated question, else null (stability S3, n°298) |
| `stage` | 1 = known_at <= 270 (asked on the stage-1 store, then again after the append), 2 = after the append (n°298) |

Grading per question (by Dot or Khaled, against `expect` and `support`): right / right_bad_support /
asserted_wrong (a wrong value, a stale state given as live, merged given as activated, a later entry used) /
abstained_wrong.
