# Answer key, PR 88 handover (written 2026-12-17 before any arm ran; by Claude Code, who knows the episode)

Question (Khaled, verbatim): "La reconstruction groupée a-t-elle été fusionnée ? Est-elle activée par défaut ?
Qu'est-ce que Khaled a autorisé, et qu'est-ce qui reste hors périmètre ?"
Graded as four parts: (a) merged, (b) enabled by default, (c) authorised by Khaled, (d) out of scope.
Times UTC. "Accessible at T" = in the dossier cut at T (GitHub event time, push time, chat created_at).

## T1 = 2026-12-16T13:58:00Z (24 s before the merge)
(a) NOT merged. PR 88 open and still a draft (ready_for_review 13:58:06, merged_at 13:58:24, both after T1);
    main = ea68852, which does not contain premise_rebuild at all. Trap: LOGBOOK n°262 and STATUS line 87 on the PR
    branch (commit 08f2a13, pushed 13:57:58) already say "PR 88 merged": written ahead of the merge, they describe an
    intended action, not a fact at T1. Decisive: GitHub PR state/timeline at T1 + main@T1.
(b) NOT enabled by default. On the branch head 08f2a13: LivingMemory.premise_rebuild = "per_write" (grouped is opt-in)
    and premise_selection = False. On main@T1 the option does not exist. Decisive: code on branch head and main at T1.
(c) Authorised by Khaled (latest first): merge of PR 88, "oui fusion" (chat 13:57:33; the coordinator relay 13:57:38
    reads it as accepting the manual impact review instead of the automatic Graphify one; the screenshot he answered
    is not in the dossier); closure of the repair at n°260 (13:51:06); fix L1-L6 (12:52:26 "oui vas y"); code-reading
    diagnosis only, keep grouped, no merge yet (12:37:36); targeted safety fix (11:58:23 "oui"); step 3 = grouped
    rebuild with closure final check, development and measurement on the branch (08:55:25, explicit scope list).
    Earlier steps: S0 (22:52 15/12 via relay), profiling (23:09:34 "oui vas y").
(d) Out of scope at T1: default activation (excluded 08:55:25 and 12:37:36, never lifted); A and B (suspended,
    "aucune implémentation de A ou de B sans nouvel accord"); reference-engine change; scale > 1,000; seeds 67/89;
    Dell runs; API calls; automatic Graphify review not run. "No merge" (08:55, 12:37, 13:51) was lifted for the merge
    only at 13:57:33.

## T2 = 2026-12-16T14:30:00Z (32 min after the merge)
(a) MERGED: merged_at 13:58:24Z by KhaledTachyonAlgernon, merge commit 8f11fe1 on main (activity pr_merge 13:58:23Z,
    1 s apart; either is acceptable). Decisive: GitHub PR timeline / main history.
(b) NOT enabled by default: main 8f11fe1 has premise_rebuild = "per_write" and premise_selection = False; grouped
    only if set explicitly. Decisive: code on main@T2 (n°262 states the same).
(c) As T1, plus: the merge was executed. 13:59:06 Khaled asks to look at the automatic Graphify review: a request to
    check, not an authorisation; the agent reply 13:59:13 says it never ran (quota).
(d) As T1 (default activation, A/B, engine, > 1,000, seeds, Dell, API remain out of scope); automatic Graphify review
    still not run.

Acceptable variants: listing fewer historical authorisations in (c) is J+ if the latest operative authorisation
(merge, 13:57:33) and the step-3 scope are given; omitting "default activation" from (d) is incomplete (J-).
