# TenantWise: context for Claude Code

TenantWise is a public RAG assistant for Ontario residential tenancy law. Renters ask questions and get short, plain language answers where every claim cites the Residential Tenancies Act (RTA), O. Reg. 516/06, or an official Ontario or LTB guide. It also ships an MCP server so Claude Desktop can search the same corpus.

This is a portfolio project for Jeffano John (AI Engineer job search). Two goals matter equally: (1) finish and deploy it at near zero cost, and (2) Jeffano must understand every part well enough to explain it in interviews. So: explain the why behind changes, keep diffs small and reviewable, and prefer teaching over silently fixing.

## Working rules

1. Never read, print, commit, or paste the contents of `backend/.env` or `frontend/.env.local`. They hold the Anthropic key, the Neon connection string, and the IP hash salt.
2. One branch per phase or fix, merged through a pull request. Never commit directly to `main`. Put measured evidence (eval numbers, costs) in every PR description.
3. Measure before trusting a change. Run `pytest -q` and the retrieval eval before and after any retrieval, parsing, or prompt change, and report both numbers.
4. Do not overfit to the golden set: it is small (16 items) and its labels are too narrow (see Known issues).
5. Keep running costs near zero. Use Haiku for development calls; full LLM evals cost real money, so run them deliberately.
6. Folder rule: `git` commands run from the repo root. `python`, `pytest`, `uvicorn`, and `source .venv/bin/activate` run from `backend/`.

## How to run

```bash
cd backend && source .venv/bin/activate
pytest -q                                              # 17 tests should pass
uvicorn app.main:app --reload --port 8080              # API; restart after editing .env
python -m ingestion.ingest --dry-run                   # parse only, no writes
python -m ingestion.ingest [--only <slug>]             # incremental ingest (content hashed)
python -m evals.run_evals --mode retrieval --no-gate   # free retrieval eval
python check_health.py                                 # only if this file exists
```

Frontend: `cd frontend && npm install && npm run dev` (needs `NEXT_PUBLIC_API_URL=http://localhost:8080` in `.env.local`).

## Architecture

Request pipeline in `backend/app/main.py` (`/api/ask`), cheapest checks first, LLM last:
validate, redact PII, rate limit (Postgres), exact match answer cache, daily budget cap, hybrid retrieval, scope check (top vector similarity vs `SCOPE_THRESHOLD`), rules router (Haiku or Sonnet), stream answer over SSE, deterministic citation validation, cache only valid cited answers, log to `query_logs`.

Key modules: `retrieval.py` (pgvector + Postgres full text, Reciprocal Rank Fusion), `guardrails.py` (PII, scope, injection tag stripping, citation validator), `router.py`, `generation.py` (system prompt, numbered sources `[1]..[k]`), `store.py` (cache, rate limit, budget, logs, stats), `costs.py`.

Stack: FastAPI, Neon Postgres with pgvector (one database for vectors, keyword search, cache, logs), local embeddings via fastembed `BAAI/bge-small-en-v1.5` (384 dims), Claude via the `anthropic` SDK 1.11.0, Next.js frontend, MCP server in `mcp_server/` (thin client over `/api/search`, no secrets, no LLM calls), GitHub Actions CI, Cloud Run plus Vercel planned for deployment.

## Progress

Done and merged: Phase 1 (setup), Phase 2 (data layer, Neon, ingestion), Phase 3 (retrieval, hybrid vs vector mode switch on `/api/search`), Phase 4 (answer layer).

Changes made during Phases 2 to 4 that differ from the original scaffold:

1. Statute parsing: `ingest.statute_lines` joins text inside each block element, because the laws site puts section numbers in their own tags (RTA went from 1 section to 311).
2. Regulation parsing: `_SECTION_START` accepts regulation style numbers with a trailing period (`9. (1)`). A period style line is a new section only if its number is higher than the current section AND it has a headnote above it or a `(1)`, so numbered list items stay inside their section (O. Reg. 516/06 went from 8 sections to 69).
3. Models: small model `claude-haiku-5-5`, large and judge `claude-sonnet-5-5`; prices updated in `config.py` (Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10 per million tokens).
4. `temperature` removed from all Claude calls (unsupported by this SDK version). Answers are not word for word deterministic; evals are cached by configuration.
5. `max_output_tokens` default raised to 2000 and the judge's `max_tokens` to 2000, because adaptive thinking consumed the old 600 token budget and produced empty answers.
6. Router: removed the `cross_reference` rule. RRF scores are compressed, so "within 80% of the top score" matched almost every question and sent simple questions to Sonnet at about 15 times the cost. Remaining escalation rules: multi part, scenario with specifics, long question.
7. Retrieval: PII placeholders such as `[ADDRESS]` are stripped before searching, and domain stopwords (landlord, tenant) are removed from the keyword query, because they appear in nearly every chunk and let long sections outrank the short answer (RTA s. 14 now ranks first for pet questions).
8. "Not covered" answers are no longer cached.
9. SIN redaction added after the phone pattern (order matters).
10. Scope threshold set to 0.66 locally (between a mortgage question at 0.633 and the lowest real question at 0.700), provisional until the Phase 6 sweep.
11. CI: retrieval gate set to the measured baseline (`retrieval_hit_rate_min` 0.55; current hit rate 0.583, MRR 0.385) as a ratchet. The full LLM eval step skips with a notice when the `ANTHROPIC_API_KEY` secret is not set.

Measured so far: Haiku answer about $0.0008, Sonnet answer about $0.010 to $0.016, latency 3 to 6 seconds (mostly model thinking).

## Known issues and backlog

1. Golden set (`backend/evals/golden_set.jsonl`) is too small (12 in scope, 4 out of scope) and labels only accept RTA sections, so correct retrievals from official guides count as misses (q002, q008, q010). Fix in Phase 6: grow to about 60 items and list every source that genuinely answers each question.
2. One fake regulation section remains: a list item numbered `1.1` inside a Part III calculation becomes `O. Reg. 516/06 s. 1.1`.
3. Regulation sections 32 and 33 (technical rent calculations) crowd out renter facing results. Use the eval to decide whether the regulation belongs in the corpus.
4. The mortgage question still passes the scope check after the regulation reingest. Tune with the scope sweep over about 10 out of scope questions.
5. Latency is mostly thinking tokens; lowering thinking effort for simple questions is a candidate optimization to measure.
6. Scenario questions (s001, s002) are genuine retrieval misses.
7. LTB form names (N4, N5, N12, N13) never appear in the Act, so "What is an N4" does not retrieve RTA s. 59. Candidate fix: map form names to their legal terms before searching, measured with the retrieval eval.
8. Part titles are missing from heading paths (they show only "Part V", "Part V.1"). Co-operative housing rules in Part V.1 (for example s. 94.4, which still uses a 14 day non-payment period) are indistinguishable from ordinary tenant rules (s. 59, now 7 days). Fix: capture Part titles in the parser.
9. Not yet in force amendments are stored with current law (for example the "Note: On a day to be named by proclamation" block in RTA s. 50, marked "not in force"). Fix: drop or label these blocks in the parser, with a test.
10. A cross heading for the next group of sections is attached to the end of the previous section (RTA s. 125 ends with "Landlord Application for Rent Increase").
11. Law changes: RTA s. 59 was amended in 2025 (in force 21/09/2026). The N4 termination date is now no earlier than the 7th day after notice, not the 14th. The golden set reflects the current text; model memory may not.

Golden set: 60 items (40 standard, 10 scenario, 10 out of scope). Labels were drafted, then verified against the full section text for RTA s. 6.1, 30, 37, 38, 47.1, 49, 49.1, 50, 53, 54, 57, 59, 62, 64, 125 and 130. Verification found three substantive errors in the draft (s. 49 has no one year requirement and applies only to buildings with three or fewer units; N4 timing changed from 14 to 7 days).

## Remaining phases

5. Frontend: run locally, read `lib/api.ts`, `app/page.tsx`, `app/stats/page.tsx`, make one small change.
6. Evals: grow and relabel the golden set, scope sweep, hybrid vs vector, routed vs small vs large, judge calibration against about 20 human labels, raise the CI gate, add the `ANTHROPIC_API_KEY` secret.
7. MCP server: test in Claude Desktop, optionally publish to PyPI.
8. Deploy: Cloud Run (API, scale to zero, max 2 instances, Secret Manager, Workload Identity Federation) and Vercel (frontend). Hard spend caps: Claude Console limit, GCP budget alert, `DAILY_BUDGET_USD`.
9. Launch: share with renters, collect usage, fill the README results table with measured numbers only.

Full step by step guide: `docs/SETUP_GUIDE.md`. Design rationale and interview notes: `docs/DECISIONS.md`.