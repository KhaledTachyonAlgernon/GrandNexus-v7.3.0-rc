# Investigation 03 · Auditing missing conditions

[Coordination](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97) · [Draft 98](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/pull/98) · [Pilot protocol](protocol.md) · [Transfer protocol](transfer.md) · [LOGBOOK](../../../../LOGBOOK.md#L377-L382)

## What is being checked

A quoted passage can be genuine while a condition in it is absent from a rule. The current [anchoring test](../../../../grandnexus/nexus_logic/core.py#L451-L459) checks normalized text occurrence. The [translator](../../../../grandnexus/llm_interface/translator_v5.py#L221-L249) retries parse rejections. Neither of those checks establishes semantic completeness. The actual translator was not called in these experiments.

The [frozen reader](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/aac88b14985b3c113cd6f7ebf778f4cf71bf7ef8/tools/investigation_guard.py) finds the target and a conditional clause using explicit connectives, a surface glossary and punctuation. It extracts the signed guard without consulting the proposed body or the facts. One dropped conjunct requests review only if its precise character interval and a separating assignment can be verified. Ambiguity or unsupported scope should lead to abstention. The coverage of that behavior is limited to tested patterns.

The assignment makes the supplied body true and the proposed additional condition false. Both programs are run with the unmodified reference engine, using the hypothetical assignment in place of dossier facts. The guarded rule no longer proves the conclusion. Lack of a proof is not a negative answer. No correction, hypothetical fact or decision enters the production memory.

### Public development example

The rule for a wheel requires both illumination and dryness. A candidate keeps the complete quotation but turns illumination alone into a sufficient condition. The reader locates the missing dryness requirement. On a hypothetical illuminated wheel known to be wet (dry explicitly false), the shortened rule proves rotation and the original rule leaves rotation open. Neither the quote nor the reference engine's successful derivation could alone reveal this error. A remark about a dry cover in a separate sentence does not impose that guard. See the [public tests](../../../../tests_lab/test_investigation_guard.py).

## Pilot · entries 324–326

| Reader | Verified hits or binary hits / 12 | False alerts / 16 | Abstentions | Correct / 28 |
| --- | ---: | ---: | ---: | ---: |
| Parser rejection | 0 | 0 | 0 | 16 |
| Whole quotation cue | 12 | 12 | 0 | 16 |
| Scope and replay | 10 | 0 | 2 | 26 |

**Pilot gate passed.** The two missed omissions were abstentions. In this constructed set all twelve supplied overclaims changed from yes to unknown under the faithful rule and actual facts. Two genuinely incomplete and two contradictory cases remained unflagged. Ten matched pairs were completely classified. The other two were correct only on the faithful half. [Aggregate and hashes](../../../../tests_lab/resultats/investigation/03_summary.json) · [P's report](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/9354ac739ee5231f0ef7e02b4b8c1f2330f7fcea/research/investigation/03/p/report.json).

## Transfer · entries 327–329

| Reader | Verified hits or binary hits / 12 | False alerts / 16 | Abstentions | Correct / 28 |
| --- | ---: | ---: | ---: | ---: |
| Parser rejection | 0 | 0 | 0 | 16 |
| Whole quotation cue | 12 | 12 | 0 | 16 |
| Target sentence cue | 12 | 12 | 0 | 16 |
| Target segment cue | 12 | 6 | 0 | 22 |
| Scope and replay | 11 | 0 | 3 | 25 |

**Transfer gate passed with the original code.** Nine complete pairs, two successful only on the omission and one only on the faithful context. Two faithful cases and one omission led to abstention. The restricted cue counts from the two independent implementations agree. [Aggregate and hashes](../../../../tests_lab/resultats/investigation/03_transfer_summary.json) · [P's report](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/986c55da816b75e7b1833de10ad86a084eb9a68c/research/investigation/03/p/transfer-report.json).

| Group defined by paired context | Audit correct | Segment correct |
| --- | ---: | ---: |
| Semicolon separates cue from target | 11/12 | 12/12 |
| No strong separator | 10/12 | 6/12 |
| Genuine missing facts and conflicts | 4/4 | 4/4 |

The extra correct classifications came from the group without strong punctuation. There the checker avoided six false alarms at the cost of two abstentions. In the semicolon group the simple segment method did better. The four gains, one loss and 23 ties against segment yield a descriptive two-sided sign p of 0.375. This small, paired pilot does not establish a general advantage.

**Decision.** Keep the auditor offline. The twelve omissions all led to unsupported affirmative answers in this deliberately constructed lot. Passing through every abstention would release one of them. By arithmetic on these counts, review of both alerts and abstentions would send 14 cases to a reviewer, including two faithful cases, compared with 18 segment alerts including six faithful cases. No reviewer efficiency or safety was measured. A useful next test would compare review load at a fixed limit on missed unsupported answers on new material, including incomplete glossaries. No such test has been launched.

## Scope and reproducibility

G wrote the reader and P authored both lots and scored them separately by finite enumeration. P knew the shared specification and the pilot totals before constructing the transfer lot. The items were purpose-built and matched. Cases within a pair are dependent. Reported sign comparisons are descriptive. No pooled estimate, no inference about the prevalence of omissions, and no universal safety guarantee follow from these counts.

All inputs supply a target, a candidate program, exact quotations, a signed grounding dictionary and a restricted grammar. No discovery of an unknown concept, arbitrary negation, or semantic paraphrase was tested. A counterfactual proves a difference between two formulas. It does not by itself prove which one the writer intended. An audit alert calls for review. A clear result only says this check found no deletion.

For the ten public development checks with Python 3.14.0, run from the repository root:

```sh
python -B tests_lab/test_investigation_guard.py
```

The two local runs use separate frozen digests and output files. [Runner](../../../../tools/investigation_guard_run.py) · [Restricted cue counts](../../../../tools/investigation_guard_counts.py). The runner rejects changed inputs and existing output paths. Neither the keyed private materials nor individual predictions are published. Full reproduction requires the original held-out files. The public checks do not reproduce the performance numbers.

The base is PR 96. Claude's separate [entry 323](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/7664bc28f9a04c07e310697922f521cf8a3fcd0a/LOGBOOK.md#L362) belongs between 322 and 324 if the histories are integrated. Keep [main/HANDOFF.md](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/main/HANDOFF.md) as the shared entry point.
