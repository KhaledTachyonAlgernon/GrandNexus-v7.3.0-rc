# Proposal only · Detect a missing condition before relying on a proof

No run or preregistration. The key distinction is between a missing **fact** and a missing **condition in a translation**.

## Why this follows investigation 02

[Translator defaults](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/cf9fdcf450250361765542f293d3da8a3bd1c25a/grandnexus/llm_interface/translator_v5.py#L184-L189) allow one correction round. [translate and answer](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/cf9fdcf450250361765542f293d3da8a3bd1c25a/grandnexus/llm_interface/translator_v5.py#L221-L249) use parse rejections to trigger that loop. The [anchor check](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/cf9fdcf450250361765542f293d3da8a3bd1c25a/grandnexus/nexus_logic/core.py#L451-L459) tests that a cited passage occurs in the source. These checks do not establish that every condition of the cited rule is present in its logical rendering.

**Paper example.** The source says “If a lot is a pilot and bears a red seal, it requires review.” The candidate cites the exact sentence but encodes only Pilot → Review. For a known pilot lot with an explicitly absent seal, the shortened rule entails review. The faithful one-way rule alone leaves review undetermined. Neither the negative answer nor a contradiction follows.

A proof checker receiving only Pilot → Review sees exactly the same program for a genuinely unconditional pilot rule. No number of solver retries can distinguish those readings from the program alone. Checking only uncertain or contradictory answers also misses a confident “yes”.

## Small offline challenge

1. An independent author writes 12 pairs of controlled rules in English. Within each pair, the same cue appears once as a condition of the target rule and once as context or as part of a different rule. Supply both programs with real source spans and a fixed mapping between terms and atomic predicates. Exclude ambiguous items before freezing. Use synthetic material only.
2. In each positive item omit one condition while preserving its exact quotation. In its paired control keep a faithful translation with the same target. Freeze the source, supplied programs, and held-out labels separately. Include four further faithful controls, two with genuine missing facts and two with genuine conflicts. No target answer is given to the checker.
3. Independently identify the antecedent attached to the target in that span, restricted to explicit signed conjunctions. Compare with the candidate. A suspected omission must point to the exact missing condition and a concrete assignment where the candidate verdict differs from the guarded reading. Recheck both programs on that assignment. An unsupported construction must abstain. A flag requests review and must never silently rewrite a rule.
4. Compare with parse rejection alone and a cue matcher that flags any unmapped predicate in the passage, using identical spans and vocabulary. Score omissions detected, faithful controls wrongly flagged and abstentions separately. Count a detection only with the correct span and a reproducible difference. Freeze the threshold before any run. Suggested pilot gate: at least 9 of 12 omissions, zero false flags on 16 faithful controls, and more correct classifications than both baselines counting abstentions as misses. Stop on a tie, an invented condition or an unverified witness.

The proposed test evaluates an auditor of supplied readings under a fixed glossary. It does not evaluate natural translation, rule induction, or the user's likelihood of answering a clarification. The observed 4/36 incremental opportunities in investigation 02 make a strong cheap baseline essential. No production changes or model calls are needed for this proposal.
