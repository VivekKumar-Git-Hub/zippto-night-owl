# Zippto Night Owl Analytics

An evidence-led analysis and dashboard for the question: **Are late-night orders profitable, and does free delivery create incremental business value?**

## What is implemented

- Reproducible Pandas cleaning, audit, business-question answers, unit economics, customer cohorts, randomized experiment readout, confidence intervals, weekly impact, and a four-week directional forecast.
- Spring Boot REST API with validation, health status, generated-data endpoints, parameterized filter support, OpenAPI documentation, and controlled evidence-based Ask the Data responses.
- React/Vite responsive dashboard with City, Week, Hour band, and Experiment filters.
- PostgreSQL raw/analytics schema, primary/foreign keys, indexes, zero-order store-night ledger, idempotent fingerprinted ingestion, and 12 PostgreSQL question queries.
- Generated data dictionary, source-to-database map, analysis report, CFO memo, and AI-use/verification record.

The inspected input in this workspace is the supplied CSV/JSON dataset. The Google Sheets themselves were not shared as accessible URLs or credentials; if those sheets contain different or newer data, export them to CSV and rerun before treating this snapshot as authoritative.

## Quick start (Windows)

Use the dataset folder supplied with the assignment (do not copy raw data into this repository):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts\analyze_zippto.py --data-dir "C:\path\to\zippto_night_owl_v1.1" --output-dir reports\generated
python scripts\profile_data.py --data-dir "C:\path\to\zippto_night_owl_v1.1" --output-dir reports\generated
python scripts\validate_outputs.py --output-dir reports\generated
python -m unittest scripts.tests.test_analytics
```

The analysis command generates aggregate outputs in `reports/generated/`, copies the verified dashboard bundle into the backend classpath, and copies the public report and memo into the frontend static reports folder. It does **not** export order-level/customer-level data into the repository.

Run the API from the repository root:

```powershell
backend\mvnw.cmd -f backend\pom.xml spring-boot:run
```

The Maven wrapper downloads Apache Maven 3.9.9 on first use. Local development uses an in-memory H2 connection for the health check and serves analytics from the verified bundle created by the Python pipeline.

In another terminal:

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Open `http://localhost:5173`. Swagger UI is at `http://localhost:8080/api/docs`; health is at `http://localhost:8080/api/health`.

## Vercel and Render

Set these deployment environment variables:

- Render: `ZIPPTO_FRONTEND_ORIGIN=https://zippto-night-owl-n9b4.vercel.app`
- Vercel (Production): `VITE_API_BASE_URL=https://zippto-night-owl-gsa5.onrender.com`

The frontend reads `VITE_API_BASE_URL` when Vite builds the production bundle. Leave it unset for local development to keep using the Vite `/api` proxy to `http://localhost:8080`. Render CORS also continues to allow `http://localhost:5173`.

## PostgreSQL initialization and safe ingestion

Start PostgreSQL 16 (Docker Compose is provided):

```powershell
$env:POSTGRES_PASSWORD = "use-a-local-secret"
docker compose up -d db
$env:ZIPPTO_DATABASE_URL = "postgresql://zippto:use-a-local-secret@localhost:5432/zippto"
python scripts\ingest_postgres.py --data-dir "C:\path\to\zippto_night_owl_v1.1"
```

The loader preserves the supplied event rows under `raw`, creates canonical analytic dimensions and cleaned facts under `analytics`, uses temporary staging tables and `ON CONFLICT DO NOTHING`, fingerprints the dataset, refuses to mix/overwrite a different loaded dataset, and checks every destination row count before commit.

To run with live PostgreSQL-backed dashboard queries, activate `prod` and set `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, and `SPRING_DATASOURCE_PASSWORD`:

```powershell
$env:SPRING_PROFILES_ACTIVE = "prod"
$env:SPRING_DATASOURCE_URL = "jdbc:postgresql://localhost:5432/zippto"
$env:SPRING_DATASOURCE_USERNAME = "zippto"
$env:SPRING_DATASOURCE_PASSWORD = "use-a-local-secret"
backend\mvnw.cmd -f backend\pom.xml spring-boot:run
```

In this profile, the overview, orders, GMV, margins, city margins, refund, repeat-rate, and experiment weekly-impact endpoints query the cleaned PostgreSQL fact tables. Startup fails explicitly if ingestion has not created a dataset run. Forecast, full experiment inference, data-quality audit, business-question SQL, and memo endpoints continue to use the generated verified bundle; regenerate the bundle and ingest the same source dataset together when refreshing production data. Credentials stay in the environment and must not be committed.

`sql/schema.sql` contains the complete schema and `sql/12_questions.sql` contains executable SQL for the 12 answers. The customer experiment assignment has `customer_id` as its primary/foreign key; order facts do not incorrectly reference a non-unique group label.

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Application availability and database connectivity separately |
| `GET /api/dashboard/overview` | Filtered KPI summary |
| `GET /api/dashboard/orders` | Daily orders and GMV series |
| `GET /api/dashboard/gmv` | Filtered city net-GMV breakdown |
| `GET /api/dashboard/margins` | Filtered hour-band contribution |
| `GET /api/dashboard/city-margins` | Filtered city/segment contribution |
| `GET /api/dashboard/customer-retention` | Night repeat rate, with relevant cohort filters |
| `GET /api/dashboard/refunds` | Filtered refund rate |
| `GET /api/analytics/unit-economics` | City/hour/segment cost build-up |
| `GET /api/analytics/data-quality` | Cleaning audit |
| `GET /api/analytics/business-questions` | All 12 answers and their SQL |
| `GET /api/experiment/summary` | Customer-randomized experiment estimates |
| `GET /api/experiment/weekly-impact` | Week-by-week treatment impact |
| `GET /api/forecast/night-demand` | Four-week forecast with intervals |
| `GET /api/analytics/daytime-behaviour` | Night-customer/daytime-order cohort comparison |
| `POST /api/ask-data` | Controlled, evidence-backed metric lookup |

Dashboard filter parameters are `city`, `week`, `hourBand`, and `experimentGroup`. The API validates filter values; Ask the Data uses an allow-listed metric router, never executes user SQL, and reports when data cannot answer a question. No LLM key was supplied, so the current Ask the Data feature intentionally uses deterministic verified metric responses (`llmUsed: false`) rather than pretending an LLM was used.

## Definitions and key results

- Night is 00:00–03:59 IST; launch starts 28 September 2026 IST.
- Duplicate removal uses `(order_id, status)` after canonical timestamp/city normalization; conflicting duplicates fail the pipeline.
- UTC `Z` values are converted to Asia/Kolkata; source timestamp values remain preserved in the raw layer.
- Refund events remain negative, are linked to their delivered parent, and are not counted as delivered orders.
- Net revenue follows `22% × (GMV − discount + linked refund GMV) + delivery fee` from the supplied cost sheet. Variable contribution then subtracts hourly rider and packaging costs. Night contribution additionally subtracts all enabled store-night fixed costs, including zero-order nights.
- Observed analysis result: night contribution is **−INR 24.36 per delivered night order** after fixed store costs; day contribution is **+INR 94.88**. Free delivery lifts night orders per assigned user **14.85%** but reduces variable contribution per assigned user by **INR 12.73**.
- The experiment uses one assigned customer as the randomized unit, includes zero-order assigned users, reports confidence intervals and baseline balance, and treats weekly comparisons as exploratory.
- Forecast is a short-history linear-trend benchmark; its prediction intervals do not account for seasonality, holidays, weather, promotion, or capacity changes.

Read [the full analysis](reports/generated/analysis_report.md), [CFO memo](reports/CFO_MEMO.md), and [AI judgment documentation](reports/AI_JUDGMENT.md).

## Validation and known deployment limits

Python helper tests and reproducibility checks are included. Spring API integration tests and a Vite production build are run during development. A PostgreSQL server, Google Sheet credentials/URLs, OpenAI/Gemini key, GitHub repository creation/push permission, and hosting credentials were not supplied. Therefore the database ingestion path is implemented but cannot be exercised against a live Postgres instance here, and no public repository or live hosting URL is claimed. Configure those services before public deployment.

Raw dataset files are intentionally excluded from Git. Share only aggregate analysis artifacts and source code publicly, subject to the assignment's data authorization.
