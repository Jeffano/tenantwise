# TenantWise: guide for AI coding assistants

TenantWise is a retrieval augmented assistant for Ontario residential tenancy law. Users ask questions and get short, plain language answers in which every claim cites the Residential Tenancies Act (RTA), O. Reg. 516/06, or an official Ontario or Landlord and Tenant Board (LTB) guide. The repository also contains an MCP server that exposes the same search to MCP clients.

Live site: https://tenantwise-iota.vercel.app. Design rationale and measurements: `docs/DECISIONS.md`. Setup and deployment: `docs/SETUP_GUIDE.md`.

## Working rules

1. Never read, print, commit or paste the contents of `backend/.env` or `frontend/.env.local`. They contain the Anthropic API key, the database connection string and the IP hash salt.
2. Work on a branch and merge through a pull request; never commit directly to `main`. Merging to `main` deploys to production automatically once CI passes.
3. Explain the reason for each change and keep diffs small and reviewable.
4. Measure before trusting a change. Run `pytest -q` and the retrieval evaluation before and after any change to retrieval, parsing, prompts or routing, and report both results. Include measured numbers in pull request descriptions.
5. Do not tune the system to the golden set. Each question carries a lot of weight in a 60 item set, and model outputs vary by a few points between runs, so validate changes question by question.
6. Settings that production depends on must have their correct default in `backend/app/config.py`. The local `.env` is for secrets and local overrides only; Cloud Run never sees it.
7. Full answer evaluations cost real money (about $1 per strategy run). Run them deliberately; retrieval evaluations are free.
8. Run `git` commands from the repository root, and `python`, `pytest` and `uvicorn` from `backend/` with the virtual environment active.

## Commands

```bash
cd backend && source .venv/bin/activate
pytest -q                                                 # unit tests
uvicorn app.main:app --reload --port 8080                 # local API; restart after editing .env
python -m ingestion.ingest --dry-run                      # parse sources without writing
python -m ingestion.ingest [--only <slug>]                # incremental ingest, content hashed
python -m evals.run_evals --mode retrieval                # retrieval eval with CI gates (free)
python -m evals.run_evals --mode full --strategy routed   # answer eval with LLM judge (paid)
```

Frontend: `cd frontend && npm install && npm run dev`, with `NEXT_PUBLIC_API_URL=http://localhost:8080` in `frontend/.env.local`.

Local development uses a separate Neon `dev` branch; production uses the main branch through Google Secret Manager.

## Architecture

Request pipeline for `/api/ask` in `backend/app/main.py`, cheapest checks first and the model last: validate input, redact PII, rate limit, exact match answer cache, daily budget check, retrieval, scope check, routing, streamed generation over Server Sent Events, deterministic citation validation, cache valid answers, log to `query_logs`.

| Module | Responsibility |
|---|---|
| `app/retrieval.py` | pgvector search plus Postgres full text search merged with weighted Reciprocal Rank Fusion; LTB form name expansion; domain stopword and placeholder removal |
| `app/guardrails.py` | PII redaction, scope check, prompt tag stripping, citation validation |
| `app/router.py` | Rules based choice between Haiku and Sonnet, with a logged reason |
| `app/generation.py` | System prompt (version in `config.py`), numbered sources, streaming, token and cost accounting |
| `app/store.py` | Cache, rate limit, budget, logs, stats |
| `ingestion/parsers.py` | Section aware chunking for statutes, web pages and PDFs |
| `evals/run_evals.py` | Retrieval and answer evaluations, judge, calibration, CI gates |

Stack: FastAPI, Neon Postgres with pgvector, local embeddings (`BAAI/bge-small-en-v1.5` via fastembed, 384 dimensions), Claude Haiku 5.5 and Sonnet 5.5 through the `anthropic` SDK, Next.js, an MCP server built on the official Python SDK, Google Cloud Run, Vercel and GitHub Actions.

## Current configuration and results

Shipped settings: scope threshold 0.60, keyword weight 0.3 in rank fusion, top 6 chunks, `max_output_tokens` 2000, prompt version v2. No `temperature` is passed to the API.

Measured on the 60 item golden set (40 standard, 10 scenario, 10 out of scope):

1. Retrieval: hit rate at 6 of 0.92 and MRR of 0.756 (vector only: 0.90 and 0.767).
2. Answers: routed faithfulness 1.00, key fact coverage 0.726, about $0.0025 per answer. Off topic refusal accuracy 100%; false refusals 4%.
3. The LLM judge agrees with human labels on 85% of answers and is lenient on rules stated without their conditions.
4. The rules router reaches 2 of 7 precision and 2 of 5 recall against the questions where Sonnet actually helped.

CI gates in `backend/evals/thresholds.json` sit just below these results and are raised as the system improves. Each evaluation report records the configuration that produced it.

## Deployment

Merging to `main` runs CI (unit tests, frontend type check, retrieval eval). If it passes, `.github/workflows/deploy.yml` deploys the API to Cloud Run using Workload Identity Federation and runs a health check. Spend is capped by a Claude Console limit, a GCP budget alert, `DAILY_BUDGET_USD` (0.10) and a maximum of 2 instances at both the revision and service level. `backend/.gcloudignore` keeps `.env` and the virtual environment out of build uploads.

## Known issues

1. Part titles are missing from heading paths, so co-operative housing rules in Part V.1 (for example s. 94.4, which uses a 14 day non-payment period) look like ordinary tenant rules (s. 59, now 7 days). Fix: capture Part titles in the parser.
2. Amendments that are not yet in force are stored with current law (for example the block marked "not in force" in RTA s. 50). Fix: drop or label these blocks in the parser, with a test.
3. A heading for the next group of sections is attached to the end of the previous section (RTA s. 125).
4. One list item in a Part III calculation is parsed as a fake section, `O. Reg. 516/06 s. 1.1`.
5. Regulation sections 32 and 33 (rent calculations) often crowd out renter facing results. The evaluation can settle whether the regulation belongs in the corpus.
6. The citation validator checks that a cited source was retrieved, not that it supports the sentence.
7. The retrieval hit metric matches on section reference, so retrieving the wrong chunk of a split section counts as a hit.
8. When retrieval misses a section, an answer can be faithful to its sources yet incomplete or misleading.
9. The rules router has low precision; a learned router trained on per question outcomes is the intended replacement.
10. Latency is dominated by model thinking; lower thinking effort for simple questions is a candidate optimization.
11. Source law changes over time (RTA s. 59 was amended in 2025). The monthly reingest workflow refreshes the corpus, and the golden set must be updated when the law changes.