# TenantWise

**Plain language answers to Ontario renter questions, where every sentence cites the law.**

TenantWise answers questions like "Can my landlord raise the rent twice this year?" or "What is an N4 notice?" using only the Residential Tenancies Act, its regulation, and official Ontario and Landlord and Tenant Board guides. Each claim links to the exact section it came from.

**[Try it live](https://tenantwise-iota.vercel.app)** · **[Live usage stats](https://tenantwise-iota.vercel.app/stats)** · **[Design decisions](docs/DECISIONS.md)**

[![CI](https://github.com/Jeffano/tenantwise/actions/workflows/ci.yml/badge.svg)](https://github.com/Jeffano/tenantwise/actions/workflows/ci.yml)

> General legal information, not legal advice. For your situation, contact the Landlord and Tenant Board, Legal Aid Ontario, or a community legal clinic.

## Highlights

1. **Retrieval hit rate raised from 82% to 92%** through two measured changes: expanding Landlord and Tenant Board form names (N4, N12, and so on) into the Act's own wording, and tuning the keyword weight in rank fusion.
2. **100% faithfulness and 100% refusal of off topic questions** on a 60 question test set whose every label was verified against the source text, with the LLM judge calibrated at 85% agreement against human grading.
3. **Cost aware model routing** between Claude Haiku and Sonnet, benchmarked against both single model baselines and evaluated as a classifier.
4. **Deployed and automated:** Cloud Run and Vercel, continuous deployment gated on tests and evaluations, keyless authentication, and four layers of hard spend caps.

## How it works

```mermaid
flowchart LR
  U[Renter] --> F[Next.js on Vercel]
  F -- POST /api/ask, streamed --> A[FastAPI on Cloud Run]
  M[MCP clients such as Claude Desktop] --> S[TenantWise MCP server] -- /api/search --> A
  A --> G[Guardrails: validation, PII redaction, rate limit, cache, daily budget]
  G --> R[Retrieval: pgvector, Postgres full text, weighted rank fusion, form name expansion]
  R --> P[(Neon Postgres)]
  R --> C{Scope check}
  C -- clearly off topic --> X[Canned reply, no model call]
  C -- in scope --> RT[Router]
  RT --> H[Claude Haiku] & SN[Claude Sonnet]
  H & SN --> V[Citation validator] --> L[(Query logs)]
```

Each request runs the cheapest checks first and calls the model last. Personal details such as names, addresses, phone numbers and Social Insurance Numbers are redacted before anything is stored or sent to a model. The model may cite only the sources it was given, and a deterministic validator rejects any citation that points outside them. Answers stream to the browser as they are generated.

## Results

Measured on a 60 question golden set: 40 standard questions, 10 multi part scenarios, and 10 out of scope questions, including near misses such as commercial leases and other provinces.

### Retrieval

| Configuration | Hit rate at 6 | MRR |
|---|---|---|
| Hybrid search, before improvements | 0.82 | 0.60 |
| Vector search only | 0.90 | 0.767 |
| Hybrid search, equal weights | 0.90 | 0.681 |
| **Hybrid search, form name expansion and keyword weight 0.3 (shipped)** | **0.92** | **0.756** |

### Answers

| Strategy | Faithfulness | Key fact coverage | Cost per answer | Median latency |
|---|---|---|---|---|
| Haiku only | 1.00 | 0.705 | $0.00075 | 5.5 s |
| Sonnet only | 0.98 | 0.758 | $0.0125 | 7.0 s |
| **Routed (shipped)** | **1.00** | **0.726** | **$0.0025** | **5.5 s** |

1. All 10 off topic questions were declined. False refusals were 4% (2 of 50), both caused by sections retrieval did not find.
2. The LLM judge agreed with human grading on 85% of answers. Its disagreements were all cases of accepting a rule stated without its conditions, so faithfulness should be read as an upper bound.
3. Routing recovers about 40% of Sonnet's extra completeness at 20% of Sonnet's cost. Measured as a classifier against where Sonnet actually helped, the rules based router reaches 2 of 7 precision and 2 of 5 recall, which motivates a learned router as the next step.
4. Scores vary by a few points between runs because model outputs are not deterministic, so every change was validated question by question rather than on a single headline number.

## Engineering notes

A few findings that shaped the system. Details and trade offs are in [docs/DECISIONS.md](docs/DECISIONS.md).

1. **Verifying the test set against the law caught a recent amendment.** The N4 notice period changed from 14 days to 7 in 2025. A system that answers from current official text gets this right; one that relies on a model's memory may not.
2. **The scope threshold was set on the cost of errors, not raw accuracy.** The most accurate threshold would have refused 6 real renter questions. The shipped threshold refuses none, and the model declines near misses itself.
3. **Evaluation bugs were fixed before tuning.** The judge was penalizing a referral the system prompt requires, could not see section headings the model saw, and silently failed to parse some verdicts; the results cache was also missing settings. Each was fixed and every report now records the configuration that produced it.
4. **Configuration lives in code.** The first deploy returned empty answers because a required setting existed only in a local environment file. Production defaults are now defined in code and checked directly.

## Tech stack

| Area | Tools |
|---|---|
| API | Python, FastAPI, Server Sent Events |
| Retrieval | Postgres with pgvector and full text search (Neon), `BAAI/bge-small-en-v1.5` embeddings via fastembed |
| Models | Claude Haiku 5.5 and Claude Sonnet 5.5 (Anthropic API) |
| Frontend | Next.js, React, TypeScript |
| Integrations | Model Context Protocol server built on the official Python SDK |
| Infrastructure | Google Cloud Run, Secret Manager, Vercel, GitHub Actions with Workload Identity Federation |
| Quality | pytest, an evaluation suite with CI gates, an LLM judge calibrated against human labels |

## Deployment and cost controls

The API runs on Cloud Run and scales to zero when idle; the frontend runs on Vercel. Every merge to `main` runs unit tests, a frontend type check and the retrieval evaluation, and deploys only if all pass, followed by a health check. GitHub authenticates to Google Cloud with short lived tokens, so no long lived cloud key exists.

Spending is capped in four layers: a monthly limit on the model provider, a cloud budget alert, an in app daily budget that switches to cached answers once reached, and a maximum of two instances. The service is designed to run for under $5 a month.

## Repository layout

| Path | Contents |
|---|---|
| `backend/app` | API: retrieval, guardrails, routing, generation, logging |
| `backend/ingestion` | Fetching, section aware chunking, and incremental embedding of sources |
| `backend/evals` | Golden set, retrieval and answer evaluations, CI thresholds |
| `backend/tests` | Unit tests for parsing, guardrails, routing and judge parsing |
| `backend/sql` | Database schema |
| `mcp_server` | MCP server that lets Claude Desktop and other clients search the same corpus |
| `frontend` | Next.js app with streamed answers and clickable citations |
| `.github/workflows` | CI, deployment, and a monthly refresh of the legal sources |
| `docs` | Setup guide and design decisions |

## Running locally

Requires Python 3.12, Node 22, a Postgres database with pgvector (a free Neon project works), and an Anthropic API key. Full instructions are in [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).

```bash
cd backend && python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && cp .env.example .env   # then fill in the values
python -m ingestion.ingest                                    # fetch, chunk and embed the sources
uvicorn app.main:app --reload --port 8080
```

```bash
cd frontend && cp .env.example .env.local && npm install && npm run dev
```

Evaluations, from `backend`:

```bash
python -m evals.run_evals --mode retrieval                    # free
python -m evals.run_evals --mode full --strategy routed       # about $1 in model usage
```

## Limitations and next steps

1. Covers the Residential Tenancies Act, O. Reg. 516/06 and official guides, not case law or tribunal decisions.
2. When retrieval misses a section, an answer can be faithful to its sources yet incomplete, which is why key fact coverage (0.73) trails faithfulness.
3. The rules based router has low precision; the next step is a router learned from per question outcomes.
4. The citation validator confirms that a cited source was retrieved, not that it supports the specific sentence.
5. Section headings do not yet include Part titles, so co-operative housing rules are not labelled as such.
6. English only, with a short cold start after idle periods.