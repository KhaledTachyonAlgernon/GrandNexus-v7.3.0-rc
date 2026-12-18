# Logic core, step 0: can GrandNexus's language express SARA's statutes? (pre-registration)

Written 2026-12-18, before downloading SARA and before reading any of its files. Khaled's rules (2026-12-18 22:15 UTC)
are applied as written. No new code, no API call, no access to any case (train or test).

## Question
Can the nexus_logic language (LANGUAGE_SPEC, ENGINE_VERSION ref-2.3, grandnexus/nexus_logic/core.py at main 8f11fe1)
represent SARA's legal provisions with their exact meaning? This establishes, at best, a sufficient compatibility to
consider a protocol; it says nothing about an advantage over Prolog.

## Corpus (fixed before reading)
- The hand-written gold Prolog of SARA's statutes (the 9 sections of the US tax code edited by the SARA authors), from
  the official release (nlp.jhu.edu SARA tarball; SARA v1 if the v2 tarball does not carry the statute Prolog).
  sha256 of the tarball and of every statute file recorded before any statute file is read.
- Case files (Prolog or text, any split) are NEVER opened: they are identified by name only and excluded.
- Reference for the provision boundaries: the statute text files of the same release.

## Unit and denominator
- Unit = one legal provision: a subdivision of a section that the gold Prolog defines as its own predicate
  (e.g. a predicate named after section/subsection/paragraph). A provision is taken WITH all its dependencies: every
  predicate it calls, transitively, including exceptions, definitions from other sections and shared helpers.
- Denominator = the list of all provision predicates of the 9 sections, extracted mechanically from the clause heads
  of the statute files, then frozen (list + sha256) BEFORE any provision is classified. Helper predicates that are not
  a provision are not counted in the denominator but are classified, and their class propagates to every provision
  that depends on them.

## Classes
- E, expressible: every clause of the provision's dependency closure has a direct counterpart in LANGUAGE_SPEC with the
  same meaning on every possible set of case facts.
- D, translation difficulty: same meaning reachable with LANGUAGE_SPEC only, but through a non-trivial rewriting that
  is semantics-preserving (e.g. splitting an arity above 4 into several atoms, unfolding a disjunctive body into several
  rules, renaming, ground enumeration of a FIXED finite set given by the statute itself).
- I, impossible: the meaning cannot be represented with LANGUAGE_SPEC. Pre-declared cases:
  1. comparison (<, >, =<, >=, \=, =\=) or arithmetic (is, +, -, *, /) on values coming from the case (amounts, ages,
     dates, durations); `let` only binds constants written in the program, so it does not count;
  2. date or duration computation;
  3. aggregation (findall, bagof, setof, aggregate_all, sum, count, forall, max, min);
  4. negation as failure (\+, not/1 in Prolog sense) on anything that depends on case facts: the engine's negation is
     explicit (absence = unknown), so the same verdicts would require the case to supply the negative facts, i.e. the
     answer of the operation in advance (forbidden);
  5. function symbols or lists that carry case data and cannot be flattened to fixed-arity atoms;
  6. any operation that could only be "simulated" by a predicate whose truth value is provided as input
     (Khaled's rule: forbidden, counts as I).
- A provision is COVERED if and only if it and its whole dependency closure are E or D. A provision partially
  represented counts as NOT covered (I). An I anywhere in the closure makes the provision I.

## Decision (fixed, Khaled 2026-12-18)
- Coverage = covered provisions / denominator.
- Coverage < 80 %: STOP, the track "GrandNexus on SARA" is abandoned (making it expressible would need a new module
  that reproduces Prolog's capabilities, excluded by Dot's rule 4).
- Coverage >= 80 %: only a sufficient compatibility to consider a protocol; the next decision is Khaled's.
- Result presented before any next decision. Each I is reported with its reason class (1-6); D and I are kept apart.

## Seen material
Only the statute Prolog and statute text are read. They are shared knowledge, not test items; they become "seen".

## Frozen before classification (2026-12-18 ~22:45 UTC)
- Tarball: https://nlp.jhu.edu/law/sara/sara.tar.gz, 122,704 bytes, sha256 e4f1b845016fc38b95b702bbbb27a5c9af3eadfa856ba585662b8b2cd71c187c
  (SARA v1 release; fetched in the built-in browser on Khaled's PC with his approval, unpacked in memory; only
  sara/statutes/ kept; sara/cases/ (752 files) and sara/splits/ (4 files) counted, never opened or named).
- Statute files, sha256 prefix: events.pl aed56ad9b0569d91, init.pl b1dedfd246973779, section1.pl 76ad42975e9156b8,
  section151.pl b00273394d4fc9f7, section152.pl 6d653a12197a6496, section2.pl 14431d6954acffd7, section3301.pl
  f053e7e0b9ed17b7, section3306.pl e5b07f2e510eb8d6, section63.pl 337bfedc2ad36cf2, section68.pl 3604740d2d7bd4d6,
  section7703.pl 37f5ad90cbfea12e, utils.pl e773297c392da3c7.
- Denominator, extracted mechanically from clause heads (regex: s<digits> followed only by subdivision labels: a
  letter, a number or a roman numeral): 185 provisions, list in step0_denominator.txt (sha256 prefix of the
  in-browser list 8dd2fd0eb67065a3). The 31 other heads (named helpers such as s151_b_applies, is_child_of,
  gross_income, s1_a_tax) are helpers: classified, propagated, not counted.
