# Track G-A human audit (logbook 127 plan, 131 built)

## Phase 1: grading with the stored traces (built, offline, 0 API call)
`python -W ignore tools/audit_ga.py --report tests_lab/resultats/contract/contract_GA_gn_9dc67055ac742a3a_2026-12-09_134227.json`
then open http://127.0.0.1:8765. The page is in French; contracts, hypotheses, programs and quotes stay in English.

- The 40 cases are the frozen draw of the report (seed 4127: 30 yes/no answers, 10 unknown answers).
- "Ask GrandNexus" shows stored traces only: the whole contract, the passages received (presentation order), the
  passages cited, the engine's proof and the program's statements with their quotes. A missing trace is said as such
  (no proof recorded, citation rebuilt from every anchored statement, ambiguous anchor, technical failure).
- Step 1 (Q1-Q3 and a comment) must be saved before the ContractNLI label and its evidence passages are shown;
  step 2 = Q4, Q5. Once Q1-Q3 are saved the label is visible: changing them needs the box "je corrige après avoir
  vu le label"; the change is marked and counted at the freeze. No option is pre-selected; "incertain" is offered everywhere.
- Each save is appended with its time to `tests_lab/data/contractnli_runs/audit_GA_<manifest sha>.json`
  (git-ignored); a change keeps the earlier answer in the history. Stop with Ctrl+C, resume with the same command.
- Every save needs the page's random token and a local origin: another web page cannot write the audit.
- "Figer" works once the 40 cases are complete, writes the sha of the judgments and locks every form.

## Phase 2: free discussion after the freeze (NOT built; Khaled decides on sending and budget)
What would stay local (never sent): the audit file and the judgments; the ContractNLI label and gold evidence; every
other case of the bench; the raw outputs file as a whole; the discussion log itself
(`tests_lab/data/contractnli_runs/discussion_GA_<sha>.jsonl`, git-ignored, separate from the traces and the grading).

What one question would send to the model (Anthropic API, claude-sonnet-5-5, through GRANDNEXUS_API_KEY passed to the
process only), for the ONE case being discussed:
1. the hypothesis (one sentence);
2. the passages of the contract that the case needs: by default the 20 passages the run received plus the passages
   Khaled names in his question (for example "P41"); the whole contract only if Khaled ticks "send the whole contract"
   (a median contract is about 10,000 characters);
3. GrandNexus's stored program and proof for that case;
4. Khaled's question, and the previous turns of the discussion on that case.
Never sent: his grades, his comments, the label, the evidence ids, other cases. The model would be told it explains a
stored reading and must quote passage ids; every answer is stored as "new explanation, generated on <date>, model
<id>", never merged into the traces. Cost: about 1 to 3 cents per question (roughly 3,000-6,000 input tokens and 300
output tokens on Sonnet 5.5). Note: ContractNLI contracts are public documents (SEC filings and web PDFs), but sending
test cases to a model is still a choice to log.
