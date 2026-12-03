# TenantWise

Ask questions about renting in Ontario and get plain language answers where every sentence cites the Residential Tenancies Act or an official Ontario guide.

**Live demo:** coming soon (deployment in progress) · **MCP server:** `uvx tenantwise-mcp` (after publishing)

> General legal information, not legal advice. For your situation, contact the Landlord and Tenant Board, Legal Aid Ontario, or a community legal clinic.

## How it works

```mermaid
flowchart LR
  U[Renter] --> F[Next.js frontend]
  F -- POST /api/ask, SSE stream --> A[FastAPI API]
  M[MCP clients] --> S[tenantwise-mcp] -- /api/search --> A
  A --> G[Guardrails: validation, PII redaction, rate limit, answer cache, daily budget]
  G --> R[Hybrid retrieval: pgvector + Postgres full text, weighted RRF, LTB form name expansion]
  R --> P[(Neon Postgres)]
  R --> C{Scope check}
  C -- clearly off topic --> X[Canned reply, no LLM call]
  C -- in scope --> RT[Rules router]
  RT --> H[Claude Haiku] & SN[Claude Sonnet]
  H & SN --> V[Citation validator] --> L[(query_logs)]
  I[Monthly ingestion job] --> P
  CI[GitHub Actions: tests and eval gates] --> A
```

Every request runs the cheapest checks first and calls the model last. Personal details are redacted before anything is logged or sent to the model, answers may cite only the retrieved sources, and a deterministic validator rejects citations that point at sources that were not retrieved.

## Results

Measured on a 60 question golden set (40 standard, 10 scenario, 10 out of scope). Every label was checked against the source text, which caught three errors in the draft labels, including a 2025 amendment that shortened the N4 notice period from 14 days to 7.

### Retrieval

| Configuration | Hit rate at 6 | MRR |
|---|---|---|
| Hybrid, before improvements | 0.82 | 0.60 |
| Vector only | 0.90 | 0.767 |
| Hybrid, equal weights | 0.90 | 0.681 |
| **Hybrid, LTB form name expansion and keyword weight 0.3 (shipped)** | **0.92** | **0.756** |

### Answers

| Strategy | Faithfulness | Key fact coverage | Cost per answer | p50 latency |
|---|---|---|---|---|
| Haiku only | 1.00 | 0.705 | $0.00075 | 5.5 s |
| Sonnet only | 0.98 | 0.758 | $0.0125 | 7.0 s |
| **Routed (shipped)** | **1.00** | **0.726** | **$0.0025** | **5.5 s** |

1. Off topic refusal accuracy is 100%. False refusals are 4%, and both are genuine retrieval misses.
2. The LLM judge agreed with human labels on 85% of answers. Every disagreement was the judge accepting a rule stated without its conditions, so the faithfulness scores are an upper bound.
3. Evaluated as a classifier against where Sonnet actually helped, the rules router has 2 of 7 precision and 2 of 5 recall. Routing recovers about 40% of Sonnet's extra completeness at 20% of its cost.
4. Scores vary by a few points between runs, because the answers and the judge are not deterministic. Changes were validated per question, not on a single headline number.

Reproduce from `backend`: `python -m evals.run_evals --mode retrieval` (free) and `python -m evals.run_evals --mode full --strategy routed` (about $1). Each report records the settings that produced it.

## Tech stack

FastAPI, Postgres with pgvector on Neon, local embeddings (`BAAI/bge-small-en-v1.5` via fastembed), Claude Haiku 5.5 and Sonnet 5.5, Next.js, an MCP server built on the official Python SDK, and GitHub Actions. Planned hosting: Google Cloud Run (API, scale to zero) and Vercel (frontend), with hard spend caps.

## Repository layout

| Path | Purpose |
|---|---|
| `backend/app` | FastAPI service: retrieval, guardrails, routing, generation, logging |
| `backend/ingestion` | Fetch, chunk, hash and embed sources incrementally |
| `backend/evals` | Golden set, retrieval and LLM judge evals, CI thresholds |
| `backend/sql` | Postgres schema (pgvector, full text search, cache, logs) |
| `backend/tests` | Unit tests for parsing, guardrails, routing and judge parsing |
| `mcp_server` | MCP server, a thin client over the search API |
| `frontend` | Next.js app with streaming answers and citation links |
| `.github/workflows` | CI with eval gates, Cloud Run deploy, monthly reingest |
| `docs` | Build guide and design decisions |

## Run locally

See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) for the full guide. Short version:

```bash
cd backend && python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && cp .env.example .env   # fill in values
python -m ingestion.ingest && uvicorn app.main:app --reload --port 8080
cd ../frontend && cp .env.example .env.local && npm install && npm run dev
```

Design decisions and their trade offs are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Known limitations

1. General information only. The corpus covers the Residential Tenancies Act, O. Reg. 516/06 and official Ontario and LTB guides, not case law or LTB decisions.
2. A faithful answer can still be incomplete when retrieval misses a section, so key fact coverage (about 0.73) is lower than faithfulness.
3. The rules router has low precision; a learned router trained on per question outcomes is the planned next step.
4. The citation validator checks that cited sources were retrieved, not that each source supports its sentence.
5. Part titles are missing from section headings, so co-operative housing rules can look like ordinary tenant rules.
6. Cold starts add a few seconds after idle periods once deployed. English only for now.