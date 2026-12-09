# GrandNexus — next steps after v7.9.0 (proposals, NOT pre-registrations)

Written 2026-12-07, after phase D'' (logbook 101). Nothing here is measured or pre-registered. When Khaled picks a
track, its proposal is copied into a new LOGBOOK entry marked "(pre-registered)", amended there if needed, and only
then is the tool built and the run made (the rule of n°98: criteria fixed BEFORE building the tool).
Seeds: used 1, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31 (track E), 37 (track L); debug 5, 11. Next free: 41, 43.
Every number below "expected" or "cost" is an estimate, not a criterion.

## Track E — facts in free language (the heaviest crutch left; API, about $3)

**Done: ESTABLISHED (logbook 113, seed 31: 98.83%, 0 asserted, 0 replacement; gate n°112, repair f2 n°111).** Pre-registered in logbook 109 (2026-12-07), with Khaled's amendment VR: at most 5% of the facts replaced by the
seeded paraphraser, on seed 11 and on seed 31, published per kind (first residences and moves apart). The text below
is the proposal; the logbook entry is the reference.

**Question.** In phases C-D'' the facts were paraphrased by a seeded generator (`tools/living_language.py`, a few
hand-written forms per kind). Does the structured memory still answer as well when the facts are rewritten freely by
another model, as the questions were in phase D?

**System under test (`free_facts`).** World v2, 12 sessions, 5 facts and 3 questions per session (as in n°98). Each
canonical fact is rewritten by the phase D machinery, reused as it is:
- writer claude-opus-5-5, one call per world, the canonical facts as a numbered list, one sentence per fact (one
  sentence per fact keeps every pair judgeable and lets a fact fall back alone; merging facts or pronouns is a later step);
- mechanical checks: the person's name and, for a residence, the city are present; no other person or city; the
  polarity of a rule kept (a negation marker iff the original has one); no hedge (usually, often, tend, might, probably,
  most); one sentence of at most 25 words; not the canonical wording nor any wording the seeded paraphraser can write
  (levels 0-3);
- fidelity judge claude-haiku-5-5, one call per pair, SAME / DIFFERENT; a failing rewrite is rewritten alone twice at
  most, then falls back to the paraphraser's level-2 sentence (fallbacks counted, see V);
- frozen set `tests_lab/facts/free_facts_seed<seed>_<worlds>w_<sessions>s.json` with a content sha, written and checked
  before any reading; the texts of a non-debug seed are never printed.
The facts are read session by session by the reader (claude-sonnet-5-5, prompt v5.4, ontology v2, shared lexicon),
into the structured memory, then the reference engine (strict). **Questions stay canonical** (the template, 0 call):
one crutch removed at a time, so a failure points at the fact reading only.

**Pipelines, all on the same worlds and questions.**
- `free_facts` — the system under test.
- `seeded` — the same worlds with the seeded paraphraser at level 2 (the pipeline of n°89 / canon of n°101): the reference.
- `free_facts_bfs` — the same readings on the trivial memory (reported).
- `grammar_free` — **dumb control**: the free facts read by GrandNexus's own grammar pathway (0 call). Phase A
  (n°81) predicts it falls to the floor; if it does not, the rewrites are not free enough.
- `always_unknown` — the floor.

**Criteria (to copy as written).**
- V validity: at most 50% of the free facts are read with the right structure by the grammar pathway, fallbacks counted
  as not free (the rewrites are really out of the templates).
- **E1 (main): `free_facts` >= 95% right and 0 asserted error, every question counted** (a failed fact reading = an
  empty reading, n°90-91).
- E3: `free_facts` at most 3 points below `seeded` on the same questions, with no more asserted errors.
- Claim if V, E1 and E3 pass: facts rewritten freely, one sentence each, by another model of the same family, are read
  into the structured memory as well as the seeded paraphrases, without an asserted error (synthetic worlds, canonical
  questions, "lives in" declared single-valued).
- Reported, no criterion: per kind (recall, chain, chain2, update_new, update_old, unknown); fallbacks; judge refusals;
  the rule-of-three bound; facts per question; the fact readings that lost a residence move (the failure of n°90).

**Gate (step 1, debug seed 11, 5 worlds).** G1 Khaled's audit of 30 (original, rewrite) pairs drawn by the tool: at most
1 unfaithful (a NEW audit: these are facts, not the questions of n°93). G2 = E1 on the debug worlds. G3 = V on the
debug set. Gate fails -> no measurement, diagnosis on the debug worlds.
**Measurement (step 2):** seed 31 (worlds 31000-31019), 20 worlds, Batch API, about 1,040 facts and 534 questions.
**Pre-flight (1 call per model):** writer, judge, reader alive; one known-SAME and one known-DIFFERENT probe pair to the
judge (a residence written as "X's home is in C" -> SAME; a rule "No swimmer is calm" written as "Swimmers are often
anxious" -> DIFFERENT); an empty reply or a probe off -> WARNING, stop.
**Expected:** `free_facts` within 2 points of `seeded`; the risk is the move (a later residence written as a plain
residence is fine, a move written as a visit is not), which the judge must refuse.
**Cost (estimate, D'' ran 10% above its dry runs):** gate about $0.7; measurement about $2.6 (20 writer calls ~$0.3,
~1,040 judge calls ~$0.3, 240 + 240 fact readings through the Batch API ~$2.0, questions 0 call); **about $3.3 in all**.
Cheaper variant: 10 worlds (seed 31, 31000-31009), about $2, at the price of a weaker bound (about 1.1% instead of 0.56%).
**To build first (offline):** a `--free-facts` mode in `tools/living_questions.py` (or a sibling `tools/living_facts.py`
sharing its writer, checks, judge, freezing and Batch code), a scripted writer/judge for the offline tests, the notebook
cells, the seed registry (31 measured).

## Track L — the "living" boot profile, tell / ask (0 API call)

**Question.** The structured memory that answers in the living bench lives in a tool (`tools/living_llm.py`, `Memory`).
Can GrandNexus itself carry it: `gn = boot(profile="living")`, `gn.tell(text)`, `gn.ask(question)`, with NexusCore still
an orchestrator only, and give exactly the answers of the bench?

**System under test.** `boot(profile="living")` = the minimal profile + a `LivingMemory` core module (the `Memory` class
moved from the tool into `grandnexus/`, graph engine + repaired episodic memory, unchanged logic). `tell(text,
session=None)` reads the text into the memory (reader: the grammar pathway by default, 0 call; the anchored translator
when a key is given, with the shared lexicon); `ask(question)` reads the question (template for canonical questions, the
translator's question line otherwise) and answers through `Memory.decide_goal` and the reference engine, strict.
`save(path)` / `load(path)` persist the memory between two boots. The bench tools then import the module instead of
their own copy (one code path).

**Criteria (to copy as written), offline, world v2 at level 0 (canonical facts, read by the grammar pathway),
seed 37, 40 worlds x 12 sessions, frozen by sha before any run.**
- **L1 (main): through `tell` / `ask`, the living profile gives the same verdict as the bench's graph+episodic pipeline
  (`tools/living_lab.py`, n°79-80) on 100% of the questions, with >= 99% right and 0 asserted error.**
- L2 persistence: `save` after session 6, shut down, a new `boot(profile="living")`, `load`, sessions 7-12: verdicts
  identical to the run without restart on 100% of the questions.
- L3 footprint: boot under 0.5 s, shutdown leaves no thread; the minimal and full profiles unchanged
  (`tools/boot_profiles.py` four PASS + one for the living profile).
- L4 translator path: on the debug seeds (5, 11), `tell` with the scripted translator of the offline tests gives the
  same verdicts as the bench's llm_lexicon / canon pipelines with that same scripted translator (0 call). No archive of
  a measured seed is replayed: their fact readings were never kept (the batch state is deleted after a run; the result
  files hold verdict rows only), so seeds 7-29 are not touched.
- **Dumb control**, through the same `tell` / `ask` interface, offline and regenerated on seed 37 (not an archive):
  `concat` (every sentence told so far plus the question, read by the grammar pathway, the concat of n°79-80),
  `latest` (the trivial supersession rule of n°76) and `always_unknown`. Expected from n°79: concat about 89% with dozens of asserted errors (moves);
  L1 is only meaningful if the memory, not the interface, makes the difference.
**Expected:** L1-L4 pass (the logic is moved, not changed); the risk is the 2025 modules' global state when two profiles
boot in one process. **Cost:** 0 API call; offline tests added to `tests_lab/`.
Later (not in this proposal): `tell` with the translator on real text, which is what Track F needs on Khaled's PC.

**Done (logbook 102-108): claim ESTABLISHED.** L1, L2, L4, L5 PASS on seed 37 (n°105); L3 failed on boot time (about 1 s on
Windows), repaired by L' (memories built on first use) and passed on Khaled's PC (n°108: 0.23 / 0.25 s).

## Track F — Khaled's own small world (API, under $1; after E and L, both established)

**Pre-registered in logbook 114** (2026-12-07) with Khaled's amendments (mandatory debug world, >= 25% unknown and >= 15%
former-residence questions, F1 and F2 concluded separately, a failed question reading counts as incorrect). The
logbook entry is the reference; the draft below is kept as it was.

**Question.** Facts and questions written by a person, not generated from templates: does the living memory still
decide without inventing?

**Material, written by Khaled alone.**
- A one-page writing guide comes first (built after n°114, before Khaled writes anything): what is in scope (people;
  roles; general rules on roles: "every/no X is Y", classes and properties; residences and moves; yes/no questions),
  what is out of scope (time, numbers, "most", opinions, open questions), one question = one session, an expected
  "unknown" must be truly unsupported by the facts told so far, and a word on the file format.
- 3 worlds x about 10 sessions, at least 100 questions in all, each with Khaled's expected answer yes / no / unknown,
  wording entirely his own. One plain-text file on his PC, e.g.
  `world 1` / `session 1` / `fact: ...` / `ask: ... -> yes`.
- **Claude never reads the items** (they would become seen, and Claude knows the ontology's weak spots: the bias of
  n°15). The tool computes the file's content sha and prints only tallies; Khaled freezes the sha before the run.
- Khaled's expected answers are the gold. A question Khaled later judges ambiguous is reported apart and stays counted
  (F1 is computed on every question; a second figure without the disputed ones is only reported).

**System under test (`living_translator`).** `boot(profile="living", living_reader="translator")`: `tell` on each of
Khaled's facts session by session, `ask` on his questions (claude-sonnet-5-5, prompt v5.4, ontology 2, question note 2,
no substitution check, as established in n°101 and n°113). A failed reading counts as an empty reading.

**Criteria (proposed).**
- **F1 (main): >= 90% right and 0 asserted error** on Khaled's questions (90 and not 95: human wording reaches outside
  the templates; the 0 asserted error is the part that must not move). An "asserted error" = yes/no/contradictory where
  the gold differs.
- F2: the living memory beats reading everything at once (`concat`: all facts told so far and the question in one
  reading, same reader and ontology) on asserted errors; paired sign test on the questions where they differ,
  p < 0.05 if there are enough discordant questions, reported otherwise.
- FV (validity, reported): the share of Khaled's facts the reader turns into no statement at all (a fact out of reach
  is a finding about scope, not a failure of the run); share of "unknown" golds (if > 60%, always_unknown is too strong
  a floor: reported).
- **Dumb controls:** `always_unknown` and the grammar pathway (`living_reader="grammar"`, 0 call) on the same facts and
  questions.

**Steps.** 0 build the guide and `tools/living_world.py` offline (scripted test on a small world Claude writes itself,
never Khaled's); 1 Khaled writes the file, `--check` prints counts and sha only (0 call); 2 `--dry-run`; 3 the run,
after Khaled's go. A trial run on a separate small "warm-up" world of Khaled's (5 sessions) may be done first; it is
then seen, and excluded from F1.
**Cost (estimate, not a criterion):** about 30 fact readings + 100 question readings + 100 concat readings, Batch
possible: about $0.3-0.6.

## Suggested order
L done (n°108), E done (n°113); F next, after Khaled reviews its draft.

## Track G — external real texts, human gold labels (proposal, 2026-12-09; NOT pre-registered)

**Question (Khaled, 2026-12-09).** On real documents GrandNexus never saw (a contract, biology, Wikipedia), with an
LLM layer in front that retrieves and translates (RAG-like), does it still decide without inventing, and how does it
compare with the LLM alone? The gold must not come from Claude (nor from Khaled): it comes from an existing
human-labelled dataset whose labels map onto yes / no / unknown.

**Common machinery (all options).**
- Pipeline `gn_rag`: the document is split into sentences/clauses; retrieval picks the top-k passages for the
  hypothesis (step 1: BM25 offline, 0 call; an LLM re-ranker only as a later variant); `Translator.answer(passages,
  hypothesis)` (prompt v5.4, the FOLIO path of `tools/bench_folio.py`) -> reference engine, strict verdict.
- Controls on the same items: `llm_passages` (Claude alone, same passages, the FOLIO "Claude alone" control),
  `llm_fulldoc` (Claude alone, whole document: the real baseline a user would use), dumb controls
  `majority_class`, `always_unknown`, `overlap` (word overlap threshold, 0 call).
- Label map: entailment/support -> yes, contradiction/refute -> no, not mentioned/not enough info -> unknown.
- Asserted error = yes or no where the gold differs (as in every track). Paired sign test on the discordant items.
- Data downloaded on first use into `tests_lab/data/` (git-ignored, like FOLIO); never committed, never printed.
  A **debug split** (train) that Claude may read; a **measurement sample** drawn by seed from the test/dev split,
  frozen by sha before any reading.
- Known limit, to be written in the pre-registration: these datasets are public since 2018-2021 and Claude may have
  seen them in training. Both GrandNexus and the LLM-alone controls use the same Claude, so the paired comparison
  stays fair; the absolute accuracy may be optimistic.

### G-A (recommended) — contracts, ContractNLI
- Data: ContractNLI (Koreeda & Manning 2021), 607 real NDAs (SEC filings and web PDFs), 17 fixed hypotheses per
  contract, labels Entailment / Contradiction / NotMentioned by legal-trained annotators, with evidence spans.
  Licence CC BY 4.0. https://stanfordnlp.github.io/contract-nli
- Why: the closest to "a text where logic matters" with a native three-way gold; the evidence spans let us score the
  retrieval layer apart from the reasoning (was the right clause retrieved?).
- Size: debug on 5 train contracts (85 pairs, seen); measurement 40 test contracts x 17 = 680 pairs (seeded draw).
- Cost (estimate, Sonnet 5.5, Batch): `gn_rag` ~$2.5, `llm_passages` ~$1.5, `llm_fulldoc` ~$2 (document cached
  across its 17 hypotheses); debug ~$0.5; about **$6-7 in all**.
- Draft criteria: GA1 `gn_rag` makes fewer asserted errors than `llm_fulldoc`, two-sided exact sign test on the
  discordant items p < 0.05; GA2 `gn_rag` accuracy at most 5 points below `llm_fulldoc`; GA3 `gn_rag` above
  `majority_class` and `overlap` (sign test p < 0.05). Reported: retrieval recall of the gold spans, per hypothesis.
- Risk: NDAs use defaults and legal implicature ("not mentioned" vs implied); the strict engine may abstain a lot
  (accuracy low, 0-few asserted). GA1 and GA2 are concluded separately so that trade-off is visible.

### G-B — biology, SciFact
- Data: SciFact (Wadden et al. 2020), expert-written claims checked against PubMed abstracts, SUPPORT / CONTRADICT /
  no info. Licence CC BY-NC 2.0 (research use; data not redistributed). Dev 300 claims with labels (test labels
  not public). https://github.com/allenai/scifact
- Two modes: oracle (the cited abstract given) or real RAG over the 5,183 abstracts.
- Size: debug 30 train claims; measurement the 300 dev claims. Cost about **$2-3**.
- Criteria as GA1-GA3. Risk: biomedical claims are quantitative and hedged ("reduces risk"); the language of
  GrandNexus has no numbers or degrees, so many "no statement" readings are expected: it measures the scope limit.

### G-C — Wikipedia, FEVER
- Data: FEVER (Thorne et al. 2018), claims checked against Wikipedia, SUPPORTS / REFUTES / NOT ENOUGH INFO.
  Licence CC BY-SA 3.0 (Wikipedia). Labelled dev 19,998 claims.
- Closest to Khaled's Colab tests (Wikipedia); the logic is mostly look-up (one or two sentences), so it says more
  about the retrieval layer than about the engine.
- Size: measurement 500 dev claims (seeded draw), evidence pages from the FEVER Wikipedia dump. Cost about **$3-4**.

Not covered by an existing dataset found so far: bank fraud (no public human-labelled entailment set over real
fraud documents) and mathematics (no yes/no/unknown set over real prose; the logic of FOLIO is the closest).
Order proposed: G-A first (logic-heavy, clean labels, licence open); G-B or G-C as a second domain once the
machinery runs.
