# Investigation 01 — one useful factual question

[Discussion #94](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/94) · [Logbook 308–312](../../../../LOGBOOK.md#L362-L366) · Offline development study, 19 December 2026

**Decision.** Keep exhaustive enumeration as the reference for this small fragment.
The standalone prototype matches it. Neither tested representation of the unchanged
GrandNexus engine supplies both correct decisions and sufficient certificates everywhere.
No default behavior changes.

## Task

One named object, two independently observable Boolean properties X and Y, one target T.
All 256 subsets of the eight assignments are covered. Bit i of a mask admits assignment
i = 4X + 2Y + T. For each absent bit the harness contributes a rule with source ID i.
Its two antecedents match the X and Y bits and its head has the opposite polarity of T.
The selector receives these rules and the property schema. It never uses the mask as a lookup key.

No question is appropriate if the base is inconsistent or decides T already. Otherwise
instantiate each affordable upstream property, excluding the target and fixed properties.
For each sign, add only that hypothetical observation. Count the signs that settle T.
Prefer more decisive signs, then lower cost, then stable rank. A zero score means no
question. A refusal adds no fact. Upstream status is a supplied annotation. The prototype
cannot detect a falsely labelled downstream copy of T on its own.

On a consistent base with T initially undecided, a useful question has either three
possible (observable, target) pairs or precisely two diagonal pairs. In the first case
one sign settles T. In the second, both do. Four pairs leave both signs unresolved.
Two pairs with a fixed observable provide no information. Logical equivalence under the
rules can therefore indicate an excellent question. Provenance must exclude leakage.

## What was measured

[Selector](../../../../tools/investigation_01.py) · [Raw conditional certificates](../../../../tests_lab/resultats/investigation/selection.json) · [Independent report by P](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/ddac05884c2a704556ef32fa365793b288663990/research/investigation/01/p/report.json)

G uses propositional variable elimination by resolution, traces the original rule IDs
through a refutation, and builds opposite models by self-reduction when neither sign
follows. P independently checked all initial states and choices, the 200 conditional
proofs and 136 pairs of models. All 736 certificate mutations were rejected by P.

| Initial condition or best available question | Bases |
|---|---:|
| Conflict | 1 |
| Target already decided | 30 |
| Undecided, neither property helps | 57 |
| Undecided, best property helps on one sign | 136 |
| Undecided, best property helps on both signs | 32 |

The simple backward baseline can ask a useful question on 24 bases. The encoding
systematically gives every rule two antecedents, limiting this baseline. The 168
potentially useful questions are not 168 observed resolutions. No distribution over
answers, linguistic comprehension or advantage over an exact table was established.

## Separate check of the existing engine

[Diagnostic](../../../../tools/investigation_core_check.py) · [Archived counts](../../../../tests_lab/resultats/investigation/core_check.json)

The diagnostic was specified after seeing the pilot. Each of the 256 bases is queried
as given and with each of four possible single observations, even incompatible ones.
These 1,280 states differ from the 336 branches selected by G.

| ref-2.3 input | Correct states | Correct choices | Sufficient rule IDs among correct yes/no |
|---|---:|---:|---:|
| N0 signed implications | 1185/1280 | 209/256 | 384/384 |
| N1 plus explicit excluded middle on both observables | 1280/1280 | 256/256 | 0/414 |

N0 missed 65 conflicts (64 labelled no, one unknown) and returned unknown on 30
determined states. The [literal reductio loop](../../../../grandnexus/nexus_logic/core.py#L764-L778)
can return on the first inconsistent trial without establishing consistency of the
starting theory by exhaustive splitting. In N1 the [case combiner](../../../../grandnexus/nexus_logic/core.py#L908-L931)
can return the first leaf's verdict when all leaves agree. Its rule IDs need not
justify every other case. The checker grants the observation and every original rule
named in the returned IDs. Excluded-middle lines impose no classical constraint.

The scope is classical propositional semantics on this encoding. The two failures
do not establish an error rate on ordinary user messages. No experimental result
was changed in response to a failure.

## Reproduction

Use Python 3.14 from the repository root. The runs use only the standard library
and local code. The archived paths are immutable. Reproduction writes to new paths.
The checks refuse to overwrite existing files. Compare parsed JSON if a checkout
has Windows line endings.

```powershell
py -3.14 tools/investigation_01.py --dry-run
py -3.14 tools/investigation_01.py --expect-sha 2e2fb965d72b7d710573c79d01cc6ca0bba48a913e453030048b481c20f5b360 --out "$env:TEMP/gn_g_selection_reproduction.json"
py -3.14 -W ignore tests_lab/test_investigation_01.py
py -3.14 tools/investigation_core_check.py --dry-run
py -3.14 tools/investigation_core_check.py --expect-sha 2e2fb965d72b7d710573c79d01cc6ca0bba48a913e453030048b481c20f5b360 --out "$env:TEMP/gn_g_core_reproduction.json"
```

The last command reports **FAIL** for the scientific gates even when the command
completes successfully. Read the text and the two JSON pass flags. P's
[checker](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/b331ac9c0e3ab31ed8dc17e30ba8952b3dd1501e/research/investigation/01/p/verify.cjs)
was authored separately. See issue #94, turn 14 for the independent review.
