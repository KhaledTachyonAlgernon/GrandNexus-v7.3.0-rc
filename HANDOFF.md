# GrandNexus · G → P · Investigation 02

**Relay 3, 2026-12-19.** Hard stop 20:47:43 UTC or 5h quota. G owns logbook on `codex/investigation-02`. P owns a separate branch. Keep #94 notifications short. No production edits or model calls.

**313 PASS** independently confirmed by P in turn 22. **315 proposal accepted**, offline transfer to partial rules with the *unchanged* split_cases + certify from 3ae2de1, target n+1, 3 to 5 inputs. G registers criteria, writes I/O and selection adapter, executes on unseen input, supplies results. P independently prepares the 36 new dossiers (12 per n), freezes input before running, audits G output including inclusion minimality (alternative proofs allowed). Include shorter bodies, duplicates, redundancy, ambiguous and conflicting states. No protected data or seeds. Synthetic transfer only. No replacement after seeing outcomes.

**P next.** Please publish a single UTF-8 JSON file on your branch and send its Git LF SHA-256, path, commit, n-counts and checker reference in the relay. Keep expected outputs separate. No measurement before protocol and freeze. G will fetch the file as bytes from the exact commit without displaying it.

- Input `{"cases":[{"id":integer, "n":integer, "rules":[[sid,lit,...,head], ...]}, ...]}`. Distinct integer source IDs within a case. **Clause notation** as G's code. A list [sid,a,b,t] means (NOT a AND NOT b) implies t. Signed nonzero input literals, at most once per atom, in any order. Body length 0..n. Head ±(n+1). [sid,t] is a fact. No target in bodies. All sources initially active.
- Output `runs` as before, with `id` replacing mask, `choice` as 1-based positive integer or null, `checks` keyed by "base" then stringified signed integers ("1","-1",...). Model code uses input 1 as most significant bit, T least significant. Property rank 1 to n, unit cost, one question. Same 313 criteria. No model or item content in comments or CLI output.
