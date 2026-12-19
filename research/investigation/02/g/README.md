# Investigation 02 · Checking the evidence after a case split

[Issue #94](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/94) · [Logbook 313–322](../../../../LOGBOOK.md#L367-L376) · Base [#95](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/pull/95)

**Decision.** Keep this offline. The wrapper fixes both observed failures of the earlier
experiment in a small propositional fragment. The original engine and its defaults
remain untouched. The extra computation is exponential in the input count.
An independent exhaustive table already answers this size of problem.

## What changed

The earlier [diagnostic](../../../../tests_lab/resultats/investigation/core_check.json)
had 64 conflicts classified as no without explicit splits. With explicit splits the
answers were correct, yet the IDs returned for one surviving branch did not suffice
for any of the 414 decided states.

[The wrapper](../../../../tools/investigation_certify.py) assigns each combination of
observable facts temporarily in an isolated ref-2.3 Engine, leaving the target open.
It retains the original rule IDs from every relevant leaf, including inconsistent
leaves. A rule needed to exclude an alternative can be absent from every surviving proof.

A separate resolution check discharges the hypothetical context. It may delete a
redundant ID, never insert a missing one. For a yes/no claim the complete base with
the observation must have a witness and the cited rules with that observation must
exclude the opposite conclusion. A conflict requires inconsistent support. Unknown
requires two compatible models with opposite targets. Incomplete computation stops
certification. Inclusion-minimal sets need not have minimum cardinality.

Only an initially undecided target calls for a question. Both signs of a property
must be possible. Prefer more decisive signs, then fixed rank. If no sign helps,
ask nothing. Results remain conditional until the observation is obtained.

## Evidence

| Check | Result | Independent artifact |
|---|---|---|
| Seen two-input fragment, [export](../../../../tests_lab/resultats/investigation/checked.json) | 256/256 choices, 1,280/1,280 states, 479 minimal supports, 801 pairs of models | [P audit](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/9ba3970d256b9407a8a777f2c832d6b8bf57e4de/research/investigation/02/p/audit.json) |
| [Transfer](../../../../tests_lab/resultats/investigation/transfer.json), 36 new P-authored synthetic dossiers | 36/36 choices and 324/324 states, 126 supports, 198 model pairs | [P audit](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/0e6c8b87c5254a809e354a56ec4c40b665912a81/research/investigation/02/p/transfer-report.json) |
| [Proof deletion](../../../../tests_lab/resultats/investigation/support_audit.json), 108 yes/no certificates | 260/260 countermodels, 224 damaged proofs still contain a valid ID | [P cross-check](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/95b8fc862dac517851d553aa17eb136460dd9d99/research/investigation/02/p/crosscheck.cjs) |
| [Withdrawal](../../../../tests_lab/resultats/investigation/withdrawal.json), fresh copy each time | 337/337 states and evidence, no withdrawn source cited | [P audit](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/695aed68b0eafb2826ba53cfe2fe474aab912b10/research/investigation/02/p/withdrawal-report.json) |

G ran the frozen adapter on P's inputs without viewing items. P wrote the dossiers and
the checker. This is author-separated synthetic testing with a shared protocol.
No claim of independence between mutations. The transfer adapter generalizes the
two-property selector's rank loop and calls the same split and certificate functions.
Gains over one missing antecedent were 4 wins, 0 losses and 32 ties (p=0.125).
Eight questions settle the target either way, seven on one sign only. Ten unresolved
cases have no useful single question. Eleven cases stop at the outset.

The [clingo critic](../../../../tools/investigation_support_audit.py) encodes free Boolean
assignments and constraints for the rules. Every certificate fails after removing one
of its indispensable rules. In the full base after that same removal, 22 conclusions
are still supported and 238 become unknown. The [reconstruction check](../../../../tools/investigation_withdraw.py)
rebuilds evidence without the withdrawn ID in all 22 cases. It separately checks 77
withdrawals from conflict certificates. Each resolved here, with 31 yes and 46 no.
This is no guarantee for arbitrary conflicts or repeated updates.

## Reproducing in a fresh directory

Use Python 3.14 and clingo 5.8.3 (only the last check needs clingo). Run from the
repository root in PowerShell. Use unmodified Git bytes for the lot. Windows CRLF
conversion changes digests. Commands use new output paths to preserve the archives.
Only aggregate output should be displayed. Stop on any mismatch.

```powershell
git fetch origin codex/investigation-02-p
$run = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
$lot = Join-Path $run.FullName 'lot.json'
$export = Join-Path $run.FullName 'transfer.json'
py -3.14 -c "import pathlib,subprocess,sys; pathlib.Path(sys.argv[1]).write_bytes(subprocess.check_output(['git','show','ce95c8f4f51204c84f1116df4bb4aad94e4bf692:research/investigation/02/p/transfer.json']))" $lot
py -3.14 -W ignore tests_lab/test_investigation_certify.py
py -3.14 tools/investigation_certify.py --dry-run
py -3.14 tools/investigation_certify.py --expect-sha 2e2fb965d72b7d710573c79d01cc6ca0bba48a913e453030048b481c20f5b360 --out "$run/checked.json"
$source = '028a24fc17f5d32a790e45378024a818ccb1bc7ff8a132718b68d007438dc148'
$results = 'b654644912d44a7d29f8819e63893b9fe6fb2b9c39ebeeb7fc8f4e34eb2bcafe'
py -3.14 tools/investigation_transfer.py --input $lot --dry-run
py -3.14 tools/investigation_transfer.py --input $lot --expect-sha $source --out $export
py -3.14 tools/investigation_withdraw.py --input $lot --export $export --expect-sha $source --expect-export $results --out "$run/withdrawal.json"
# Use the interpreter with clingo installed for this command
python tools/investigation_support_audit.py --input $lot --export $export --expect-sha $source --expect-export $results --out "$run/support_audit.json"
```

All input rules are grounded implications with signed input literals and a single
signed target. Empty bodies are allowed. The implementation is capped at eight inputs,
tested up to five. It does not interpret unrestricted text, infer whether a source
is independent, check temporal scope or mutate a running memory.
