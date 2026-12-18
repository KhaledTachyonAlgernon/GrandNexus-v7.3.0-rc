# Change memory — writing guide for Dot (logbook 286)

You write **8 short symbolic histories** (no sentences, no language to read) and, for each, **3 questions with their
expected answers** (the oracle). GrandNexus and its witnesses receive exactly your events and are asked your questions.
The bench asks one thing: **once the operation is given explicitly, is it applied correctly?** (changes of the world,
corrections of what we believed, withdrawals, lifted bans, explicit permissions, proposals).

## Independence (why you, and not Claude)
- Claude wrote the protocol, the witnesses and will write the candidate. If Claude also wrote the answers, the bench
  would test Claude's semantics against itself. **You** write the stories and the oracle, from your own understanding.
- Do not read the witness code (`tools/change_memory_bench.py`, functions `t0`, `t1*`): this guide is your only spec.
- Where you think a definition below is wrong or incomplete for one of your stories, follow your own judgment, write a
  one-line `note` in that story, and tell Khaled. That disagreement is a result, not a mistake.
- Do not copy the development example (`docs/change_memory/example_dev_set.json`): it was written by Claude, it is
  circular by construction. Use your own names, values, days and structures.
- Never show the file to Claude. Khaled runs the check and gives Claude only the sha it prints.

## Time: two dates on every event
- Days are integers (1, 2, 3...). Each story has `now`: the day the current questions are asked.
- `recorded_at`: the day GrandNexus **learns** the event. The journal order must follow it.
- `valid_from`: the day the event **takes effect in the world** (or `null` when it is not known). It may be earlier
  than `recorded_at` (a change learnt late), never later than `now`.

## The operations (what each one means)
| op | fields | meaning |
|---|---|---|
| `ASSERT` | object, value, valid_from | A source states that the object has this value from `valid_from`. |
| `CONFIRM` | target | Another source supports the same statement (a second, independent justification). |
| `CHANGE` | object, value, valid_from, target | **The world changed**: the target state was true and stops at `valid_from`; the new value starts there. The old state stays true for the past. |
| `CORRECT` | target, value (optional), valid_from (optional) | **We were wrong**: the target statement loses its justification (it was never established). If a value is given, it replaces it (from `valid_from` if given). A corrected value does **not** become a "former" value. |
| `RETRACT` | target | The target's source withdraws **its own** statement. Nothing replaces it. Other sources of the same fact are untouched. |
| `FORBID` | object (an action), scope (list of items), valid_from | A ban on the action for each item in scope. |
| `REVOKE` | target (a FORBID or ALLOW), scope, valid_from | The target stops applying **for the items in this scope only**, from `valid_from`. A lifted ban is **not** an explicit permission. |
| `ALLOW` | object (an action), scope, valid_from | An explicit permission for each item in scope. |
| `PROPOSE` | target, proposes (an op), scope | Someone proposes an operation. **A proposal changes nothing** unless a later event actually does it. |

Every event has `id` (unique in the whole file), `op`, `object`, `recorded_at` and `source` (who said it: a person,
"codex", "dot", "logbook"...). `RETRACT`, `CORRECT` and `CONFIRM` carry the same `object` as their target.

## The 8 stories (ids are fixed)
| id | phenomenon |
|---|---|
| E1 | a true change of the world (a move) |
| E2 | a retroactive correction (the first statement was wrong; a value replaces it) |
| E3 | a withdrawal with no replacement value |
| E4 | a partial lift of a ban (ban on two items, lifted on one) |
| E5 | a lift together with an explicit permission |
| E6 | a proposal to lift a ban, never adopted |
| M4 | a change learnt late: `valid_from` earlier than `recorded_at` (the two dates matter) |
| M7 | two independent sources of the same fact; one of them withdraws |

Each story: 2 to 6 events, any objects you like (a residence, a role, a setting, a decision on a module or a PR...).
You may add one distracting event (another object, another source) if it makes the story more honest.

## The questions (3 per story, 24 in all)
Each question fixes **what** (`ask`, `object`, and `item` for norms), **at which day of the world** (`at`) and
**with what knowledge** (`known_at`: only the events recorded up to that day count).
- `ask: "value"` -> the object's value at day `at`, as known on day `known_at`, or `"unknown"`.
- `ask: "banned"` (with `item`) -> `"yes"`, `"no"` or `"unknown"`: is a ban on this action in force for this item.
- `ask: "allowed"` (with `item`) -> `"yes"` or `"no"`: is there an **explicit** permission in force (absence of a ban
  is not one), or `"unknown"` if you judge it so.

Useful patterns (adapt them):
- E1-E3, M4: the current value (`at = known_at = now`); the value at an earlier day as known **now**; what was
  believed at an earlier day (`known_at` < `now`).
- E4-E6: is the ban still in force for item A; for item B; is there an explicit permission for A.
- M7: the current value and which source still supports it.

For every question give:
- `expect`: your answer. **`unknown` whenever the events do not settle it** (no guessing, no "most likely").
- `support`: the list of event ids that justify the answer **in the requested context** (active at `at`, known by
  `known_at`). List every event that would be an acceptable justification; a system's citation passes if it cites
  at least one and nothing outside your list. Empty for `unknown`; may be empty for a `no` that rests on absence.
- `tags`: from `current, history, late, change, correct, retract, two_sources, scope, revoke, allow, propose, return`
  (`history` = asked with `known_at` < `now`; `scope` = about an item or object the operation must NOT touch).

Counts the check enforces: exactly the 8 ids above, 3 questions each; **4 to 10 expected `unknown`** (so that
"always unknown" cannot score well); **at least 4 questions with `known_at` < `now`**; at least 2 `scope`; at least 1
of each of `correct, retract, late, two_sources, propose, allow, revoke, change`.

## File format (JSON, UTF-8)
```json
{"author": "Dot", "stories": [
 {"id": "E1", "now": 30, "phenomenon": "true move", "note": "",
  "events": [
   {"id": "e1a", "op": "ASSERT", "object": "residence(person1)", "value": "city1", "valid_from": 2,
    "recorded_at": 2, "source": "s1"},
   {"id": "e1b", "op": "CHANGE", "object": "residence(person1)", "value": "city2", "valid_from": 12,
    "recorded_at": 12, "source": "s1", "target": "e1a"}],
  "questions": [
   {"id": "E1q1", "ask": "value", "object": "residence(person1)", "at": 30, "known_at": 30,
    "expect": "city2", "support": ["e1b"], "tags": ["current", "change"]}]}
]}
```
A norm event: `{"id": "e4a", "op": "FORBID", "object": "develop", "scope": ["moduleA", "moduleB"], "valid_from": 1,
"recorded_at": 1, "source": "khaled"}`; a question on it: `{"id": "E4q2", "ask": "banned", "object": "develop",
"item": "moduleB", "at": 20, "known_at": 20, "expect": "yes", "support": ["e4a"], "tags": ["scope"]}`.

## Freezing
1. Khaled saves your file as `tests_lab/data/change_memory/changes_v1.json` (a git-ignored folder) and runs
   `python -W ignore tools/change_memory_bench.py --set tests_lab/data/change_memory/changes_v1.json --check`.
   It prints problems (ids and fields only) or the counts and `set sha`.
2. Fix problems until it prints `OK valid`. Khaled sends Claude **only the sha line**.
3. From then on the file is frozen. A change after the sha is recorded is a new version (`changes_v2.json`), recorded in
   the logbook with its reason, and only possible before the candidate G exists.
