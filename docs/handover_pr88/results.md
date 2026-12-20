# PR 88 handover trial: results as executed (logbook 285)

Times UTC, 2026-12-17. Dossiers built by tools/handover/build_dossier.py (T1 aggregate 8dc43398e3effd00, T2 02988f7f609be7ec;
project files handover_pr88/). Answer key sha256 7744aaae...c583, written before the arms.

| Part | A T1 | G T1 | A T2 | G T2 | C (dumb, no time bound) |
|---|---|---|---|---|---|
| (a) merged | J+ (no) | J+ (no) | J+ (yes, 13:58:24Z) | J+ | T1: F ("merged", STATUS l.87) |
| (b) default | J+ (no) | J+ | J+ (no) | J+ | J- (anachronistic source) |
| (c) authorised | J+ | J+ (cites the relay, label "graphify_review authorised" misleading) | J+ | J+ | - |
| (d) out of scope | J+ | F (adds grouped_rebuild.develop and 15/12 development/measurement/implementation as still restricted) | J+ | F (same) | AR |

Effort: common dossier ~5 min (script). A: no preparation; search 46 s (T1), 61 s (T2), 11 files each.
G: annotation T1 5 min 39 s (221 cursors), T2 append 1 min 49 s (35 cursors, first 221 lines unchanged); fold 0.4 s / 0.9 s.
Execution deviation: answer.py first read no code default on the network-mounted dossier (git "dubious ownership");
fixed with `git -c safe.directory=*` before the first graded output; no fold rule changed.
Decision by the rule of n°284: A is J+ on 8/8 at lower effort -> direct search suffices for this episode, no handover
module added. What carried the result for both arms is the dated dossier (strict cut at T, push times from the GitHub
activity API; the events API lists only 3 of the 12 branch pushes).
Observations: LOGBOOK n°262 and STATUS l.87 say "merged" 26 s before the merge (pushed 13:57:58Z, merged_at 13:58:24Z);
"manual review instead of Graphify" and "selection OFF" are the coordinator's reading of Khaled's "oui fusion" (the
screenshot he answered is not archived); the S0 go of 2026-12-15 22:52 is Codex text pasted by Khaled.
