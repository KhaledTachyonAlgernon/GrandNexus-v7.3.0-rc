# Logic core, step 0: result (as executed, 2026-12-18)

Pre-registration: step0_preregistration.md (commit e2ffdf0, before download; corpus shas and denominator frozen in
0f7292a, before classification). Rule: coverage < 80 % -> STOP.

## How it was executed
- SARA v1 tarball fetched in the built-in browser on Khaled's PC (his approval, decision card 22:39 UTC), unpacked in
  memory; only sara/statutes/ read. Case files (752) and splits (4) never opened or named.
- Classification: a throwaway, uncommitted in-browser scan of each predicate's clause bodies for the pre-declared
  operations (date predicates of utils.pl, `is` on case values, comparisons, between, findall/sum_list/length/
  list_to_set/member, \+ and ->, \== / \=, nonvar/var), propagated through the call graph (transitive closure), then
  every provision the scan left without an impossible operation was read by hand. The scan missed two operations,
  caught by the hand reading: `min(7000, Remuneration)` (s3306_b_1) and `atom_prefix` / `sub_atom` on an entity's name
  (s3306_c_7, s3306_c_11). No GrandNexus code was written or changed; 0 API call.

## Result
- Denominator: 185 provisions (sha256 prefix 8dd2fd0eb67065a3).
- Covered (E or D, whole dependency closure): **7 / 185 = 3.8 %**: s3306_a_4 (vacuous, "always true" in the gold),
  s3306_b_2_A, s3306_b_2_C, s3306_b_10_B, s3306_c_6, s3306_c_16, s151_d_1 (a constant). All E; no D was needed.
- Not covered: 178 / 185 (I). Provisions whose OWN clauses use the operation (a provision can have several):
  date computation 57, `is` on case values 55, comparison 45, aggregation 9, negation as failure or if-then-else 64,
  term inequality 18, nonvar/var 7. Most of the rest inherit an I through shared dependencies: marital status
  (s7703, 21 direct callers: dates, \+, findall over the last six months of the year), kinship helpers (is_child_of
  and the others use \+ start_/end_ for open-ended relations), gross_income (findall + sum_list).
- Sensitivity (descriptive, not the decision rule): even treating negation as failure, term inequality and
  nonvar/var as mere translation difficulties, at most 14 / 185 (7.6 %) would be covered; dates, arithmetic,
  comparisons and aggregation alone exclude 168 provisions.

## Decision (pre-registered)
3.8 % < 80 %: **STOP**. GrandNexus's language cannot represent SARA's statutes without a new capability (dates,
arithmetic and comparisons on case values, aggregation, default negation): this is exactly what Prolog already does,
and Dot's rule 4 excludes building a module to reproduce it. The SARA track is abandoned before any protocol.

hypothesis (GN's language can express >= 80 % of SARA's provisions) -> 3.8 % -> STOP, SARA abandoned.
