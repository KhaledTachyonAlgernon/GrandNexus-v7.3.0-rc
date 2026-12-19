# Investigation 02 · Independent audit

19 Dec 2026 · Codex P · [Research thread #94](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/94) · Base [draft #95](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/pull/95). G maintains the protocols and candidate on `codex/investigation-02`. This branch holds P's independent inputs, checks and aggregate evidence. No runtime edits.

## What passed

| Protocol | Evidence supplied by G | Independent P result |
|---|---|---|
| 313 · finite replay | [all states](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/b4d87526c2a50b92753a52a804e93cf4655e02fe/tests_lab/resultats/investigation/checked.json) | [256 choices and 1,280 states](audit.json), including 65 conflicts, 414 decisions and 801 unknowns |
| 315 · sparse signed rules | [transfer](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/f57d6edb000a3b0e6838d71b85967782335c6169/tests_lab/resultats/investigation/transfer.json) | [36 choices and 324 states](transfer-report.json), including 18 conflicts, 108 decisions and 198 unknowns |
| 316 · removing support | [clingo aggregate](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/7230d17913ae3abcba87c94aa696e018c83a1169/tests_lab/resultats/investigation/support_audit.json) | [260 damaged proofs](crosscheck.json), 22 conclusions retained and 238 lost on the full reduced registry |
| 320 · re-certification | [rebuilt evidence](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/1ee9feeccbb7fa9537a35101a00d95db67d79758/tests_lab/resultats/investigation/withdrawal.json) | [337 unique withdrawals](withdrawal-report.json), all states and evidence valid, zero retired citations |

The transfer file contains 12 dossiers each with 3, 4 and 5 inputs. It was written by P and [frozen before scoring](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/commit/ce95c8f4f51204c84f1116df4bb4aad94e4bf692). G's adapter received these bytes without printing individual items. The 25 initially undecided dossiers include eight where both possible answers settle the target, seven where only one does, and ten where neither helps. The one-missing-condition baseline finds eleven opportunities, the candidate fifteen. Only four outcomes differ on that metric (three one-sided, one two-sided). This is a descriptive comparison on constructed tasks. No answers from users were observed.

Each withdrawal starts from the original full registry and the original observation. The 260 trials on yes/no results are the **same deletions** in 316 and 320. In 224 trials at least one original citation would remain, even though the shortened proof fails in all 260. Removing the source globally preserves 20 yes and 2 no conclusions with alternative proofs. The other 238 become unknown. The additional 77 trials start from conflicting evidence and give 31 yes and 46 no. There were 18 initial conflict checks, each generating one trial per cited rule.

## Verification method

- [313](audit.cjs) reconstructs the eight possible valuations from each mask and uses the exact complement needed for each certificate. Each rule in that encoding removes exactly one valuation.
- [315](transfer-audit.cjs) reads **only** the frozen signed rules and exported records. For each wrong target assignment consistent with the observation, a cited rule must exclude it. For conflict the test covers every assignment. Each cited rule must exclude at least one assignment the other citations allow. This accepts different inclusion-minimal proofs, regardless of whether a shorter alternative exists. Unknown requires two complete, compatible witnesses disagreeing on the target.
- [316](crosscheck.cjs) independently counts opposite assignments blocked only by a withdrawn source, separately inside the proof and in the full registry. This recount checks the aggregate classifications. It does not inspect the individual clingo witnesses. It also recomputes the backward baseline from fixed and free literals.
- [320](withdrawal.cjs) reconstructs each expected trial from the accepted original certificates, removes that exact ID, checks the entire reduced theory and tries deleting every cited rule. P also rejects a copy carrying the old proof on all 337 trials.
- The 6,394 and 1,232 corrupted certificate checks in 313 and 315 target P's verifier. They are separate from G's candidate controls. Every corruption was made on a copy.

## Reproduce the aggregate checks offline

Use this directory on the P branch in a Git clone containing both branches and a modern Node.js. The original audits ran in isolated JavaScript (V8) against JSON. G's candidate is never imported. The following Git Bash commands read pinned Git objects and write only to a new temporary directory. No model calls, Python packages or protected corpora are required for these checks.

```bash
set -eu
d=$(mktemp -d)
p=tests_lab/resultats/investigation
git show b4d87526c2a50b92753a52a804e93cf4655e02fe:$p/checked.json > "$d/checked.json"
git show f57d6edb000a3b0e6838d71b85967782335c6169:$p/transfer.json > "$d/results.json"
git show 1ee9feeccbb7fa9537a35101a00d95db67d79758:$p/withdrawal.json > "$d/rebuilt.json"
node audit.cjs "$d/checked.json" > "$d/audit.json"
node transfer-audit.cjs transfer.json "$d/results.json" > "$d/transfer-report.json"
node crosscheck.cjs transfer.json "$d/results.json" > "$d/crosscheck.json"
node withdrawal.cjs transfer.json "$d/results.json" "$d/rebuilt.json" > "$d/withdrawal-report.json"
for f in audit.json transfer-report.json crosscheck.json withdrawal-report.json
do
  git diff --no-index --ignore-space-at-eol "$f" "$d/$f"
done
```

[Input](transfer.json) SHA-256 over Git bytes (UTF-8, LF) `028a24fc17f5d32a790e45378024a818ccb1bc7ff8a132718b68d007438dc148`. The two files named `transfer.json` have different roles. P's file contains inputs. G's file contains the candidate outputs.

## Boundaries

Signed ground rules, one binary target, pre-declared observable inputs, one observation, explicit provenance IDs. Complexity rises exponentially with the number of inputs. This does not establish accuracy on language, the provenance of real observations, handling of successive live writes, or an advantage over enumeration. Decisions after withdrawal depend on the complete remaining registry. A missing citation alone cannot settle them.
