# Which restart does this time clause trigger?

Offline development pilot, LOGBOOK 344–345. No production imports from the pilot, no new engine feature, network calls or persistent service. It asks about one specific clause and one established goalkeeper episode. It cannot adjudicate a match, choose the applicable edition by date or rule out other reasons for a restart.

## Reproduce

Use Python 3.12.16 with pypdf 6.21.4 and the existing NX ref-2.3 environment. Supply the official English PDFs outside Git. Download them once separately, then run offline. No PDF text is bundled.

| File | Publisher and page | Exact selection |
| --- | --- | --- |
| 24.pdf | [2024/25, 12.2, printed p.108](https://downloads.theifab.com/downloads/laws-of-the-game-2024-25-double-pages?l=en#page=55) | PDF page 55 left, introduction and first bullet, [872,1071) |
| 25.pdf | [2025/26, 12.3, printed p.113](https://downloads.theifab.com/downloads/laws-of-the-game-2025-26-single-pages#page=113) | PDF page 113, first sentence, [690,851) |

`ifab_sources.py` pins the bytes of each PDF, raw pypdf page text and selected passage by SHA-256. Offsets count Unicode characters after joining the full page's whitespace-split tokens with one space. Text hashes use UTF-8 without a trailing newline. Any mismatch stops the process. Selection boundaries are manual. The parser sees only the selected text and requires a complete match to a narrow English grammar. It has no document discovery, date inference or general natural-language capability.

```sh
python -B tools/ifab_pilot.py --pdf-dir PDF_DIR --dry-run
python -B tools/ifab_pilot.py --pdf-dir PDF_DIR
python -B tools/ifab_pilot.py --pdf-dir PDF_DIR --jsonl < cases.jsonl > results.jsonl
python -B tools/ifab_pilot.py --pdf-dir PDF_DIR --verify < checks.jsonl
```

Set `GN_IFAB_PDF_DIR` to the same folder and run `python -B tests_lab/test_ifab_pilot.py -v` for all nine controls. Six need the PDFs and are skipped if unset. The default CLI runs one public development history. Dry run prints SHA-256 values for the public history and the ten-file code map. Map values use file bytes with CRLF normalized to LF. For hashes of JSON, use sorted keys, compact separators, UTF-8, no ASCII escaping or trailing newline.

## JSONL v1

One independent object per line. All fields are required. No extra fields. Use unique JSON keys. Whitespace outside strings has no effect. A malformed history yields an error and invalidates a run.

```json
{"events":[{"op":"publish","id":"a","edition":"2024/25"},{"op":"ask","id":"q","edition":"2024/25","inside":true,"control":true,"ms":7000},{"op":"withdraw","id":"a"},{"op":"reload"}]}
```

* An edition is exactly `2024/25` or `2025/26`. A publication references the corresponding pinned passage. Publication and question IDs are distinct nonblank printable ASCII strings of at most 128 characters, unique throughout a history. A withdrawal targets one active publication ID. The last still active occurrence of the requested edition supplies the answer, even if a different edition was published more recently. A repeated edition can restore an earlier source after withdrawal.
* Each question supplies its own observation of a keeper before release. `inside` denotes the keeper's own penalty area and `control` denotes hand/arm control. Both are booleans or null. Duration `ms` belongs only to that observation and is a nonnegative integer or null. A new question can change the observation. The journal stores publication edits, not a mutable match fact database.
* No active source takes precedence and yields `abstain/missing_source`. Otherwise either flag other than true or an unknown duration yields `abstain/out_of_scope`. Both require null `exceeded` and `proof`. Refusals earn no coverage. An unexpected abstention on a decidable case fails.
* Inside scope, strict integer comparison outside NX gives true or false. Above the limit (6000 ms in 2024/25, 8000 ms in 2025/26) the reader's restart is respectively `indirect_free_kick` or `corner_kick`. At or below it, `none` means this clause did not trigger. A separate local policy makes that implication explicit in NX. An unknown NX conclusion can never justify `none`.
* `reload` saves the canonical edit journal and its digest, starts a new Python interpreter, verifies both PDFs and reloads the file. The child receives only subsequent events, the file path, expected digest and PDF directory. It receives no prior readings, decisions or cache. Restoration covers an orderly restart from a temporary checkpoint. It does not test crashes, concurrent writers, long-term storage or authentication.

## Outputs and checks

Each result has `memory`, `structured`, `formal` with `rows` in ask order and `cost`. All use #111's occurrence projection and the same lazy cache policy, keyed by edition, article and text hash. No answer or owner is cached. Source withdrawal changes the active ID even if the answer is stable. Only immutable source content is reused. Every history and every restored segment starts cold.

| Arm | Input after location | Decision |
| --- | --- | --- |
| memory | targeted reading | external guard and #111 inference with NX proof replay |
| structured | same targeted reading | direct table and guard |
| formal | hand-encoded fields, no reading credit | same adapter and NX as memory |

Rows carry `id, edition, source, answer, exceeded, reason, proof`. The source is the current publication ID or null. Successful decisions have null reason. In each proof:

* `question` is the input observation including ID. `source` is its publication ID. `locator` binds the edition, article, PDF, page, hashes and excerpt offsets. `journal_sha256` covers the ordered publish/withdraw events before the question, excluding asks and reloads.
* `rule` gives restart, comparator, limit in ms and eight half-open spans relative to the excerpt. `origin` distinguishes supplied fields from reading. `guard` records the duration, operator, limit, result and adapter. `scope`, `policy` and `answer` bind the local decision.
* Only the two NX paths include a non-null `packet` with program and support. Sources s1/s2 are inside/control, s3 is the guard sign, s4 the triggered restart and s5 the local non-trigger convention. NX verifies consequences of these premises. It cannot establish the lexical mapping, the duration, the source's authenticity or the external arithmetic.

Use one `{"case":...,"result":...}` per line with `--verify`. This checks decisions, refusals, evidence, current owners, manual fields and NX replay against the original input. It shares the NX program builder with the producer. P should check source fields and judgments independently. The verifier does not certify performance telemetry.

Costs per arm include reads, supplied clauses, cache hits, inference calls, NX time and total arm time in nanoseconds. Shared costs include initial PDF loading (first line), history wall time and restart segment wall times including child startup, PDF loading, computation and transport. PID and checkpoint size are recorded. Times overlap. Do not sum them. Measure the complete CLI externally for end-to-end costs including interpreter startup, parsing and output. Run order is fixed. Timing here is diagnostic.

## Decision fixed before private selection

P selects fresh private families after the code freeze and seals inputs, expectations and group assignments before a single offline pass. Same histories for all arms. Count exact justified decisions over all decidable questions, unjustified assertions, stale citations, refusals by reason, complete histories, cold-replay failures and paired wins/losses. Require 100% justified coverage, no stale or false assertions, exact refusals and identical restored semantics. One wrong answer, proof or omission fails the affected arm. A malformed run or fingerprint mismatch is inconclusive. Use a two-sided paired sign test only on independent discordant histories, treating linked variants as one family. No gain for ties. Manual encoding is diagnostic. Neither LLM arm has run. The public history is a development check, not an independent sample or evidence of an advantage.
