# TenantWise setup guide

How to run TenantWise locally, evaluate it, and deploy it to Google Cloud Run and Vercel. For why the system is built this way, see `DECISIONS.md`.

## 1. Prerequisites

Accounts (all have free tiers): GitHub, Neon, the Anthropic Console, Google Cloud (billing enabled), and Vercel.

Tools: Python 3.12, Node 22, git, the Google Cloud CLI (`gcloud`), and `uv` (for the MCP server). Docker is not required; Cloud Build builds the container image.

```bash
git clone https://github.com/Jeffano/tenantwise.git
cd tenantwise
```

## 2. Backend environment and unit tests

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
```

All tests should pass. They cover PII redaction, citation validation, prompt tag stripping, routing rules and the statute parser, and need no database or API key.

`requirements.txt` is what ships in the container. `requirements-dev.txt` adds parsing and test tools that production does not need.

## 3. Database

1. In Neon, create a project in AWS US East (Ohio), which is close to Cloud Run's `us-central1`.
2. Create a `dev` branch for local work. Production uses the main branch.
3. Copy the pooled connection string for the `dev` branch. It ends with `?sslmode=require`.
4. Create the local environment file and fill in its values:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # use the output as IP_HASH_SALT
```

The schema in `sql/schema.sql` is applied automatically by the ingestion script and is safe to run repeatedly.

The pooler runs in transaction mode, which does not support prepared statements, so `app/db.py` sets `prepare_threshold=None`.

## 4. Anthropic API key

1. In the Anthropic Console, create an API key and add it to `.env` as `ANTHROPIC_API_KEY`.
2. Under Limits, set a monthly spend limit (the live deployment uses $5).

Model names and per token prices are set in `app/config.py`. If they change, update both, since the prices drive the cost accounting.

## 5. Ingest the corpus

Sources are listed in `ingestion/sources.yaml`. Start with a dry run, which fetches and parses everything without writing:

```bash
python -m ingestion.ingest --dry-run
```

The first run downloads the embedding model (about 130 MB) into `./.models`. The Residential Tenancies Act should produce well over 200 sections, with references such as `RTA s. 116`.

If a source reports very few sections, its page layout may have changed. Save the page as HTML into `ingestion/raw/`, replace `url:` with `file:` in `sources.yaml`, and rerun. If the parse is still wrong, adjust the patterns in `ingestion/parsers.py` and add a case to `tests/test_parsers.py`.

Then ingest, twice:

```bash
python -m ingestion.ingest
python -m ingestion.ingest   # second run should report every chunk as unchanged
```

Chunks are content hashed, so only changed text is re-embedded. Each source is written in one transaction, so a failed fetch leaves that source unchanged.

## 6. Run locally

API:

```bash
uvicorn app.main:app --reload --port 8080
```

In another terminal:

```bash
curl -N -X POST localhost:8080/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How much notice does my landlord need to raise the rent?"}'

curl "localhost:8080/api/search?q=no%20pets%20clause"
curl "localhost:8080/api/stats"
```

`/api/ask` streams Server Sent Events: a `meta` event with the route, `token` events, then a `done` event with citations and a log id. Asking the same question again returns the `cached` route at no cost.

Frontend:

```bash
cd ../frontend
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://localhost:8080
npm install
npm run dev
```

Open http://localhost:3000.

## 7. Evaluation

The golden set in `backend/evals/golden_set.jsonl` has 60 items: 40 standard questions, 10 multi part scenarios, and 10 out of scope or adversarial questions. When adding an item, confirm the answer in the source text, copy the `section_ref` exactly as ingestion produced it (`/api/search` shows it), and write two or three short, checkable key facts.

Retrieval evaluation (free):

```bash
cd backend
python -m evals.run_evals --mode retrieval                              # hybrid, with CI gates
python -m evals.run_evals --mode retrieval --retrieval vector --no-gate # vector only baseline
python -m evals.run_evals --mode retrieval --sweep-scope --no-gate      # scope threshold sweep
```

Answer evaluation with the LLM judge (costs about $1 per strategy):

```bash
python -m evals.run_evals --mode full --strategy small --no-gate
python -m evals.run_evals --mode full --strategy large --no-gate
python -m evals.run_evals --mode full --strategy routed
```

Reports are written to `evals/reports/` and record the configuration that produced them. Results are cached in `evals/.cache`, so unchanged reruns are free.

Judge calibration: label answers by hand in `evals/human_labels.jsonl`, one `{"id": "...", "faithful": true}` per line, then run:

```bash
python -m evals.run_evals --mode full --strategy routed --calibrate evals/human_labels.jsonl
```

CI gates live in `evals/thresholds.json`.

## 8. MCP server

See `mcp_server/README.md`. To test against the local API, set `TENANTWISE_API_URL=http://localhost:8080` in the client config.

## 9. Deploy the API to Cloud Run

### 9.1 Project, budget and APIs

```bash
gcloud auth login
gcloud projects create YOUR_PROJECT_ID --name="TenantWise"
gcloud config set project YOUR_PROJECT_ID
# Link a billing account in the console: Billing, then Link a billing account.
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iamcredentials.googleapis.com
```

In the console, create a monthly budget under Billing, then Budgets and alerts (the live deployment uses $5 with alerts at 50, 90 and 100 percent).

### 9.2 Secrets

Use the production (main branch) Neon connection string. `read -s` keeps each value out of the terminal and shell history.

```bash
read -s VALUE && printf '%s' "$VALUE" | gcloud secrets create anthropic-api-key --data-file=-
read -s VALUE && printf '%s' "$VALUE" | gcloud secrets create database-url --data-file=-
read -s VALUE && printf '%s' "$VALUE" | gcloud secrets create ip-hash-salt --data-file=-
unset VALUE

PROJECT_NUMBER=$(gcloud projects describe YOUR_PROJECT_ID --format='value(projectNumber)')
gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
```

### 9.3 First deploy

```bash
cd backend
gcloud run deploy tenantwise-api --source . --region us-central1 --allow-unauthenticated \
  --min-instances 0 --max-instances 2 --max 2 --concurrency 20 --memory 1Gi --cpu 1 --cpu-boost --timeout 60 \
  --set-secrets "ANTHROPIC_API_KEY=anthropic-api-key:latest,DATABASE_URL=database-url:latest,IP_HASH_SALT=ip-hash-salt:latest" \
  --set-env-vars "^;^ALLOWED_ORIGINS=http://localhost:3000;DAILY_BUDGET_USD=0.10"
```

Then check `<service URL>/health`. `backend/.gcloudignore` keeps `.env`, the virtual environment, evals and tests out of the upload.

| Setting | Reason |
|---|---|
| Minimum 0 instances | No cost while idle, at the price of a cold start after quiet periods |
| Maximum 2 instances (revision and service) | A traffic spike cannot multiply the bill |
| 1 GiB memory | Headroom for the embedding model |
| Startup CPU boost | Shorter cold starts |
| Concurrency 20 | Streaming requests mostly wait on the model |
| `DAILY_BUDGET_USD=0.10` | The app stops calling the model once the day's spend is reached |

All other production settings (models, scope threshold, keyword weight, output tokens) are defaults in `app/config.py`.

### 9.4 Image storage

In Artifact Registry, add a cleanup policy to the `cloud-run-source-deploy` repository that keeps only the two most recent versions, so storage stays within the free tier.

## 10. Automated deploys with Workload Identity Federation

```bash
PROJECT_ID=YOUR_PROJECT_ID
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
REPO=YOUR_GITHUB_USER/tenantwise

gcloud iam workload-identity-pools create github --location=global --display-name="GitHub"
gcloud iam workload-identity-pools providers create-oidc tenantwise-repo \
  --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository=='${REPO}'"

gcloud iam service-accounts create github-deployer --display-name="GitHub deployer"
SA=github-deployer@${PROJECT_ID}.iam.gserviceaccount.com
for ROLE in roles/run.admin roles/iam.serviceAccountUser roles/cloudbuild.builds.editor \
            roles/artifactregistry.writer roles/storage.admin roles/serviceusage.serviceUsageConsumer; do
  gcloud projects add-iam-policy-binding $PROJECT_ID --member="serviceAccount:${SA}" --role="$ROLE"
done

gcloud iam service-accounts add-iam-policy-binding $SA --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${REPO}"

echo "GCP_WIF_PROVIDER = projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/tenantwise-repo"
echo "GCP_DEPLOY_SA    = ${SA}"
```

In GitHub, under Settings, then Secrets and variables, then Actions:

1. Repository secrets: `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA`, `DATABASE_URL` (for the retrieval eval in CI) and `ANTHROPIC_API_KEY` (for the full eval in CI).
2. Repository variable: `ALLOWED_ORIGINS`, the frontend URLs separated by commas.

GitHub receives a short lived token for each run, limited to this repository by the attribute condition, so no long lived Google Cloud key exists. The deploy workflow passes environment variables with gcloud's `^;^` separator because `ALLOWED_ORIGINS` contains commas.

After this, every merge to `main` runs CI, and a passing run deploys the API and runs a health check.

## 11. Deploy the frontend to Vercel

1. Import the repository in Vercel and set the Root Directory to `frontend`.
2. Add the environment variable `NEXT_PUBLIC_API_URL` with the Cloud Run URL.
3. Deploy, add the Vercel URL to the `ALLOWED_ORIGINS` variable, and rerun the deploy workflow.

CORS is restricted to these origins so other sites cannot call the API from the browser and spend its budget.

## 12. Protect main

Under Settings, then Branches, add a rule for `main` that requires pull requests and the `unit-tests`, `frontend` and `retrieval-eval` checks. Changes to prompts or retrieval also trigger the full evaluation.

## 13. Monthly cost

| Item | Expected cost |
|---|---|
| Cloud Run, Secret Manager, Cloud Logging | $0 within free tiers |
| Artifact Registry | $0 with the cleanup policy |
| Neon Postgres | $0 on the free tier |
| Vercel Hobby | $0 |
| Embeddings | $0, local model |
| Claude usage | About $0.0025 per routed answer; capped at $0.10 a day by the app and by the Console limit |
| Evaluation runs | About $1 per full strategy run, $0 when cached |

## 14. Troubleshooting

1. **"prepared statement does not exist" errors:** a pooled connection is being used without `prepare_threshold=None`. Connect through `app/db.py`.
2. **CORS errors in the browser:** the frontend origin is missing from `ALLOWED_ORIGINS`. It must match exactly, including `https://` and with no trailing slash.
3. **Streaming arrives all at once:** a proxy is buffering. The API sends `X-Accel-Buffering: no`; test with `curl -N` to isolate the cause.
4. **Empty answers:** `max_output_tokens` is too low for adaptive thinking. It must be at least 2000.
5. **Every question is refused:** the scope threshold is too high for the corpus. Run the sweep in section 7 and override with `SCOPE_THRESHOLD` if needed.
6. **Slow first response:** a cold start from scaling to zero. Set `--min-instances 1` temporarily if needed.
7. **429 responses while testing:** raise `RATE_LIMIT_PER_HOUR` locally, or delete your rows from `query_logs`.