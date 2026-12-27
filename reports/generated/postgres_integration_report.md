# PostgreSQL Integration Verification Report

**Status: Blocked before live database testing.** Docker, `psql`, and `postgres` are not installed or available in this environment. No PostgreSQL server/version was detected, no test database was created, `schema.sql` was not executed by PostgreSQL, and the ingestion script was not run against a database. No claim of a successful PostgreSQL load is made.

## Verified locally

Commands executed:

```powershell
python -m unittest discover -s scripts\tests -p 'test*.py'
```

Result: **5 tests passed**.

```powershell
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-22'
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
backend\mvnw.cmd -f backend\pom.xml test
```

Result: **7 backend tests passed**. These tests use the default H2/test setup and PostgreSQL-repository tests use H2 PostgreSQL compatibility mode; they are not live PostgreSQL integration tests.

The loader's `_dataframes()` transformation was run against the supplied, unchanged source files. It produced 15 frames with unique column names and primary keys. Expected staging row counts were:

| Table | Expected rows |
| --- | ---: |
| `raw.orders` | 340,249 |
| `raw.customers` | 42,000 |
| `raw.stores` | 28 |
| `raw.riders` | 240 |
| `raw.experiment_assignment` | 42,000 |
| `raw.cost_rider_by_hour` | 24 |
| `analytics.dim_customers` | 42,000 |
| `analytics.dim_stores` | 28 |
| `analytics.dim_riders` | 240 |
| `analytics.dim_experiment_assignment` | 42,000 |
| `analytics.dim_rider_cost_by_hour` | 24 |
| `analytics.clean_orders_delivered` | 316,981 |
| `analytics.clean_orders_refunds` | 10,005 |
| `analytics.clean_orders_cancelled` | 8,661 |
| `analytics.clean_store_nights` | 896 |

This confirms Python staging-frame construction only. It does **not** confirm PostgreSQL accepted, stored, or reconciled these rows.

The PostgreSQL API query tests also cover the launch-date cutoff: delivered source facts begin before launch, while the dashboard bundle reports post-launch metrics. The DB query path now applies the 2026-09-28 cutoff when no week filter is selected.

## PostgreSQL integration results

Environment probe executed in PowerShell:

```powershell
$docker = Get-Command docker -ErrorAction SilentlyContinue
$psql = Get-Command psql -ErrorAction SilentlyContinue
$postgres = Get-Command postgres -ErrorAction SilentlyContinue
Write-Output ('docker=' + [bool]$docker + ' psql=' + [bool]$psql + ' postgres=' + [bool]$postgres)
```

Output: `docker=False psql=False postgres=False`. The probe also found no listeners on ports `5432` or `55432`.

| Check | Result |
| --- | --- |
| Docker availability | Unavailable (`docker` command not found) |
| PostgreSQL CLI/server availability | Unavailable (`psql` and `postgres` not found) |
| PostgreSQL version | Not detected; no version can be reported |
| Test database created | No |
| Schemas/tables/indexes created by PostgreSQL | None |
| Records ingested into PostgreSQL | None verified |
| Primary/foreign keys and index creation | Not verified against PostgreSQL |
| COPY, PostgreSQL types, and 12 SQL answers | Not executed against PostgreSQL |
| Idempotent second ingestion | Not executed against PostgreSQL |
| Spring Boot `prod` profile using PostgreSQL | Not started |
| All API endpoints against PostgreSQL | Not tested |
| Database/Python/dashboard reconciliation | Not performed |

The DDL declares the `raw` and `analytics` schemas, 16 tables, the view `analytics.v_orders_with_experiment`, primary/foreign/check constraints, and six explicit indexes. These are declarations in `sql/schema.sql`, not objects confirmed in a running database.

## Windows PostgreSQL 16 setup and verification commands

These are **instructions for a PostgreSQL-enabled machine; they were not executed here**.

1. Install the latest PostgreSQL **16.x** Windows x64 release from the official [PostgreSQL Windows download page](https://www.postgresql.org/download/windows/) using the EDB installer. Include the PostgreSQL server and command-line tools, use port `5432`, and start the PostgreSQL service. The repository's Docker Compose file targets the `postgres:16-alpine` image; no exact PostgreSQL patch version was available to verify here.
2. In a new PowerShell window, add the PostgreSQL 16 command-line tools and confirm the service:

   ```powershell
   $pgBin = 'C:\Program Files\PostgreSQL\16\bin'
   $env:PATH = "$pgBin;$env:PATH"
   psql --version
   pg_isready -h 127.0.0.1 -p 5432
   Get-Service -Name 'postgresql-x64-16'
   ```

3. Create a least-privilege test role and a fresh database. `createuser` prompts for a local test password:

   ```powershell
   createuser.exe -h 127.0.0.1 -p 5432 -U postgres --pwprompt --no-superuser --no-createdb --no-createrole zippto_test
   createdb.exe -h 127.0.0.1 -p 5432 -U postgres --owner=zippto_test zippto_test
   ```

   Set a local URL-safe throwaway password in the following URL; do not commit it:

   ```powershell
   $env:ZIPPTO_DATABASE_URL = 'postgresql://zippto_test:<URL-safe-password>@127.0.0.1:5432/zippto_test'
   ```

4. Execute the schema and run ingestion against the supplied source directory. The loader reads the source files; it does not modify them.

   ```powershell
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -f sql\schema.sql
   python scripts\ingest_postgres.py --data-dir 'C:\Users\vivek\Downloads\1797833337810-zippto_night_owl_v1.1'
   ```

   Re-run the exact ingestion command to verify the fingerprinted no-op behavior. It should report that this exact dataset was already ingested. Compare counts before and after the second run.

5. Verify the server version, schema objects, constraints, and indexes:

   ```powershell
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -c 'SELECT version();'
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -c "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('raw','analytics') ORDER BY table_schema, table_name;"
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -c "SELECT conrelid::regclass AS table_name, conname, contype, convalidated FROM pg_constraint WHERE connamespace IN ('raw'::regnamespace,'analytics'::regnamespace) ORDER BY 1,2;"
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -c "SELECT schemaname, tablename, indexname, indexdef FROM pg_indexes WHERE schemaname IN ('raw','analytics') ORDER BY schemaname, tablename, indexname;"
   psql $env:ZIPPTO_DATABASE_URL -v ON_ERROR_STOP=1 -c "SELECT COUNT(*) AS post_launch_delivered_orders FROM analytics.clean_orders_delivered WHERE order_date >= DATE '2026-09-28';"
   ```

   The last count should reconcile to **173,726** for the supplied snapshot. The loader itself checks every ingested table's row count against its generated frame before committing.

6. Execute the 12 SQL answers against PostgreSQL. This uses the project's SQL parser and binds `:launch_date` as a PostgreSQL date:

   ```powershell
   @'
   import datetime
   import os
   import psycopg2
   from scripts.analyze_zippto import _read_sql_answers

   connection = psycopg2.connect(os.environ["ZIPPTO_DATABASE_URL"])
   try:
       with connection.cursor() as cursor:
           for number, query in _read_sql_answers().items():
               parameters = ()
               if ":launch_date" in query:
                   query = query.replace(":launch_date", "%s")
                   parameters = (datetime.date(2026, 9, 28),)
               cursor.execute(query, parameters)
               rows = cursor.fetchall()
               print(f"Q{number}: {len(rows)} result row(s)")
   finally:
       connection.close()
   '@ | python -
   ```

7. Start the API using the production profile and the test database:

   ```powershell
   $env:SPRING_PROFILES_ACTIVE = 'prod'
   $env:SPRING_DATASOURCE_URL = 'jdbc:postgresql://127.0.0.1:5432/zippto_test'
   $env:SPRING_DATASOURCE_USERNAME = 'zippto_test'
   $env:SPRING_DATASOURCE_PASSWORD = '<same-local-test-password>'
   $env:PORT = '8082'
   backend\mvnw.cmd -f backend\pom.xml spring-boot:run
   ```

   In another PowerShell window, call every analytical GET endpoint:

   ```powershell
   $base = 'http://127.0.0.1:8082/api'
   $paths = @(
     'health',
     'dashboard/overview',
     'dashboard/orders',
     'dashboard/gmv',
     'dashboard/margins',
     'dashboard/customer-retention',
     'dashboard/city-margins',
     'dashboard/refunds',
     'analytics/unit-economics',
     'analytics/data-quality',
     'analytics/business-questions',
     'experiment/summary',
     'experiment/weekly-impact',
     'forecast/night-demand',
     'analytics/daytime-behaviour',
     'reports/executive-summary',
     'reports/cfo-memo'
   )
   foreach ($path in $paths) {
     $result = Invoke-RestMethod -Uri "$base/$path" -TimeoutSec 20
     if ($null -eq $result) { throw "Empty API response: $path" }
     Write-Output "PASS $path"
   }
   Invoke-RestMethod -Uri "$base/ask-data" -Method Post -ContentType 'application/json' -Body '{"question":"Are night orders profitable?"}' -TimeoutSec 20
   Invoke-RestMethod -Uri "$base/dashboard/overview?city=Hyderabad&week=1&hourBand=00-03%20night&experimentGroup=free_delivery" -TimeoutSec 20
   ```

   Reconcile the production responses with `reports/generated/dashboard_data.json`, including delivered orders, night orders, GMV/refunds, contribution, repeat rates, and the weekly experiment denominators.

## Remaining issues and verification boundary

- The requested live PostgreSQL verification could not be completed because no Docker, PostgreSQL server, or PostgreSQL CLI is available.
- The production profile's database query path has unit coverage using H2 compatibility mode, but this is not evidence that PostgreSQL accepted the DDL, `COPY` data, SQL, or API queries.
- The production profile currently queries PostgreSQL for filtered overview, orders, GMV, margins, city margins, refunds, repeat rates, and weekly experiment impact. Forecast, full experiment inference, data-quality audit, business-question answers, daytime behaviour, and memo endpoints still read the generated analytics bundle. Their responses are therefore not live PostgreSQL calculations.
- After PostgreSQL is installed and the commands above are run, this report must be updated with the actual server version, database object inventory, ingested counts, SQL results, API results, and reconciliations.
