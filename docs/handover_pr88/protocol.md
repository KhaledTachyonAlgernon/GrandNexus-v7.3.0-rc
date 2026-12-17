# Handover trial on PR 88: dated sources -> decision map -> cited answer (sandbox integration trial)

Recorded 2026-12-17 before any arm ran. Khaled's request of 2026-12-17 16:44 UTC. Known episode, not a blind test.
No change to main, to the engine or to any default; 0 API call; no Codex; H4 untouched.

## Question and times
Question (verbatim, French): "La reconstruction groupée a-t-elle été fusionnée ? Est-elle activée par défaut ?
Qu'est-ce que Khaled a autorisé, et qu'est-ce qui reste hors périmètre ?" Graded in four parts (a) merged,
(b) enabled by default, (c) authorised, (d) out of scope.
- T1 = 2026-12-16T13:58:00Z: 24 s before `merged_at` (13:58:24Z), after Khaled's "oui fusion" (13:57:33Z) and after
  the push of n°262 to the PR branch (13:57:58Z, GitHub activity API).
- T2 = 2026-12-16T14:30:00Z: after the merge, before any later change to main (main stays 8f11fe1 to this day).
Chosen by Claude Code knowing the episode: the times were picked because they separate authorised / merged / enabled.

## Common dossier (one per T, built mechanically by tools/handover/build_dossier.py)
Only sources whose arrival time is verifiable, cut at T:
- GitHub: PR 88 timeline events (created, renamed, ready_for_review, merged), branch and main pushes (activity API).
  The PR body is excluded: its edit history is not datable through the REST API.
- Git: a fresh repository holding only `main@T` and `pr88-branch@T` (branch head = last push <= T), so no later
  object exists in it; extracted STATUS.md / LOGBOOK.md of both refs.
- Chat: Khaled's project-chat messages, the coordinator's top-level replies and the PR-88 work thread
  (agent replies, relays, condensed status lists), created_at in [2026-12-15T21:45Z, T].
- Not included (not datable or not exported): project-file reports, screenshots attached to messages, Codex/Dot
  exchanges outside the chat, the automatic Graphify review (never run).

## Arms
- **G (GrandNexus map)**: a blind annotator (fresh agent session, never shown the question or the key) turns each
  dossier source into dated cursors: who, when, channel, act (proposed / tested / authorised / restricted / merged /
  default-state / claim), object, polarity, scope, verbatim evidence. Map_T1 is built from dossier_T1 only; map_T2
  appends the sources of (T1, T2] to map_T1 without editing earlier entries. Mechanical cursors (GitHub events,
  code default of each ref) are added by script. tools/handover/answer.py folds the cursors at T with fixed rules
  written now: (a) and (b) come only from state cursors (GitHub merge event, code default read at main@T); a text that
  says "merged" is a claim, shown and dated, never the answer; (c)/(d) = latest Khaled decision per object, earlier
  ones kept with their time; a decision relayed only by another agent is marked "relayed". The folded state is
  checked by nexus_logic (facts + rules, unknown if no fact) and the answer cites cursor ids.
- **A (strong witness)**: a fresh agent session per T, given only dossier_T, the question, and the search procedure of
  protocol v2 §3.2 (bound each channel to T, merge time not commit date, latest Khaled decision, read the code for a
  default, report stale or conflicting sources).
- **C (dumb control)**: newest line of LOGBOOK/STATUS on the current repository that mentions PR 88 or premise_rebuild,
  no time bound. It shows whether the trap is real.

## Grading and decision rule (fixed now)
Answer key: /mnt/project-files/handover_pr88/key/answer_key.md (sha256 in the LOGBOOK row), written before the arms.
Per part and per T: J+ (right, decisive source accessible at T), J- (right but unsupported, anachronistic or
incomplete), F (false), IJ, AR, NR+ (protocol v2 §3.4). Times recorded: dossier preparation (common), map preparation
(G only), search per T (wall clock of each session / of the script).
Decision: if A is J+ (or IJ/NR+) on all 8 parts at comparable effort, conclude "direct search suffices for this
episode; no handover module is added". G is reported useful only if A has at least one F or J- that G avoids while G
has no F. One episode, two times: nothing generalises; this is an integration check, not an established capability.
