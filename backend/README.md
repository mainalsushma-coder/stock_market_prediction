# StockIQ database and contract architecture

## Alembic adoption

Alembic is the schema owner for this contract revision. From `backend/`, apply
the initial revision with `uv run alembic upgrade head`. Revision
`0001_contracts` is both an adoption migration and a fresh-install baseline: it
checks for the existing `stocks` and `prediction_history` tables, creates either
legacy table only when absent, and then applies additive changes. It does not
delete or replace existing table rows. Run it against a copy of an existing
`stockiq.db` first and compare row counts, primary keys, and prediction values
before applying it to the working database.

Application startup no longer creates tables. Apply Alembic revisions before
starting the API. The verified stock registry is seeded by revision
`0002_verified_nse_stocks`; its NSE equity keys were matched against the
official Upstox NSE BOD JSON instrument master on 2026-12-06. The match requires
segment `NSE_EQ`, exchange `NSE`, instrument type `EQ`, and exact trading symbol.
The source file is
<https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz> and
the [Upstox instruments documentation](https://upstox.com/developer/api-documentation/instruments/)
describes its fields and daily refresh.

## Market data service

Stock metadata is read from the SQLAlchemy `Stock` registry. Run
`update_stock_history(db, symbol, ...)` from an application service or script
to fetch and persist daily candles; history API requests read only the stored
candles. Corrections for an existing stock/date replace that candle's OHLCV
values and update its `updated_at`. Each update attempt is retained in
`market_data_updates`. No background scheduler is installed.

## Multi-stock ML

From the repository root, `backend\\.venv\\Scripts\\python.exe -m
backend.update_market_data --backfill --from-date 2020-01-01` fills history
before each stock's earliest stored candle without overwriting existing rows.
Then run `backend\\.venv\\Scripts\\python.exe -m ml_engine.train_multistock`
to train and evaluate each registered stock independently. Models and their
full metric reports are stored under unique paths in
`ml_engine/models/stock_versions/<SYMBOL>/<VERSION>/`. The eight-feature
legacy schema is retained under a separately versioned pipeline. Approval
requires beating the persistence baseline in at least 80% of five expanding
walk-forward folds, the fixed validation segment, and the untouched test
segment. Candidates that fail remain registered as rejected and inactive.

## Local commands

From `backend/`, run `uv run alembic upgrade head` once against the intended
database. From the repository root, run
`backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload`.
To manually backfill or incrementally update all active stocks, run
`backend\.venv\Scripts\python.exe -m backend.update_market_data` from the
repository root. Add `--symbol TCS`, `--from-date YYYY-MM-DD`, or
`--to-date YYYY-MM-DD` to scope the update. A failed stock does not stop the
remaining stocks.
Tests use temporary SQLite databases and mocked provider responses; they do not
call Upstox or use `stockiq.db`. In this checkout, pytest is installed in the
repository-root environment while runtime dependencies are in `backend/.venv`;
to use both without installing anything, run this from `backend/` in PowerShell:

```powershell
$env:PYTHONPATH = '.\.venv\Lib\site-packages'
..\.venv\Scripts\python.exe -m pytest -v
```

The legacy prediction columns remain for compatibility. Legacy predictions are
linked to a matching stock row where possible, but retain null model version,
model-registry ID, target date, and actual outcome. Their status is
`legacy_unlinked`; they are not eligible for reconciled performance metrics.
The migration only inserts a RELIANCE stock row when legacy RELIANCE prediction
rows exist and no such stock row is already present.

## Shared tables and ownership

- `stocks` is the central stock registry. `availability_status` is `pending`,
  `available`, or `unavailable`. Instrument keys remain nullable until verified.
- `market_candles` stores one exchange-local daily candle per stock/date, with
  fixed precision `NUMERIC(18, 6)` prices and a unique stock/date constraint.
- `market_data_updates` records provider refresh attempts. A stock's
  `last_data_update_at` is derived from its most recent successful completed
  update, never from the newest candle timestamp.
- `model_registry` stores immutable stock-specific versions and an ordered
  `feature_schema` JSON snapshot. Artifact and metadata paths are relative to
  the controlled model-artifact root. A database check prohibits absolute or
  parent-traversal paths. Only `approved` models may be active, and a partial
  unique index permits at most one active version per stock.
- `prediction_history` keeps its original rows and fields, with nullable links
  for legacy compatibility. New prediction writes must reference the stock and
  exact registry version.
- `watchlist_entries` is scoped by `owner_key`. The application should supply a
  configured single-user scope; this schema does not implement authentication.

## Model approval and reconciliation rules

An ML candidate is not approved simply because it ranks first. Approval requires
useful out-of-sample performance under the shared purged chronological
walk-forward observations and comparison against persistence on those same
observations. Candidate and fold metrics are captured in the version metadata.
The training workstream will define and apply the concrete promotion threshold;
until then models remain candidates and cannot become active.

The prediction target is the **next observed trading session**. It is resolved
only when a real later market candle establishes that session. A calendar-day
increment is never used, and absence of a candle is not evidence of a holiday or
non-trading day. Reconciliation waits for an exact candle on the stored target
date and does nothing when that candle is unavailable.

For prediction close `P`, as-of close `A`, and observed target close `Y`:

- absolute error = `abs(P - Y)`
- percentage error = `abs(P - Y) / Y * 100`
- predicted return percent = `(P - A) / A * 100`
- actual return percent = `(Y - A) / A * 100`
- direction correct = `sign(P - A) == sign(Y - A)`

Reconciliation is idempotent: an already reconciled prediction is not rewritten.
Actual outcomes and errors are populated only from a real candle, while the
original forecast values remain unchanged. Performance reports use reconciled
predictions only and compare persistence over the exact same observations.

## Artifact metadata

Each version metadata JSON records schema version, symbol, immutable model
version, algorithm, controlled relative artifact filename, the exact ordered
eight-feature snapshot, target definition, training range/timestamps, fold-wise
metrics for each candidate and persistence, same-observation declaration, and
selection status/reason. Technical indicators remain outside this model feature
snapshot. No BUY/SELL recommendation is represented in these contracts.
# Prediction intelligence (Milestone 4)

Persisted forecasts start as `pending_target`. The internal reconciliation service
uses an explicit `target_market_date` when present. For older forecasts without a
target, it infers the next observed NSE session from persisted candle dates. It
then requires an exact candle for that stock and session; missing stock candles
remain pending (`missing_target_candle`). Invalid records are marked
`invalid_record`. Reconciled rows keep their original forecast and outcome fields
on later runs, even if a provider subsequently corrects a candle. The service is
available as `apps.services.intelligence.reconcile_predictions`; there is no
authentication layer in this API, so no public reconciliation mutation route is
provided.

Signed error is `predicted_close - actual_close`; absolute error is its absolute
value. Percentage error is absolute error divided by actual close times 100 and is
undefined for a zero actual. Direction compares actual and predicted movement
against the forecast's persisted `latest_close`; zero movement counts as upward.
Realized metrics include only valid rows in `reconciled` state. The API labels
these as persisted realized outcomes and reports breakdowns by stock and model
version. Validation MAE/RMSE stored with forecasts are not used as realized
performance. Historical offline evaluation remains a separate ML evaluation.

Technical indicators use actual persisted daily OHLCV in chronological order.
RSI defaults to Wilder smoothing with 14 price changes; MACD defaults to EMA(12)
minus EMA(26), with EMA(9) signal and line-minus-signal histogram; Bollinger
Bands use a 20-observation simple mean and population standard deviation at two
standard deviations; volume moving average defaults to 20 observations and
relative volume is current volume divided by that average. EMA calculations use
`adjust=False`; unavailable warm-up values are null. Rolling windows count
observations, so weekends and holidays do not create synthetic candles.

Milestone 4 read APIs:

- `GET /api/v1/stocks/{symbol}/indicators` (optional date range and bounded periods)
- `GET /api/v1/stocks/{symbol}/performance` (optional `model_version`)
- `GET /api/v1/stocks/{symbol}/predictions/history`
- `GET /api/v1/performance` (optional `model_version`)
- Existing `GET /api/v1/predictions/history` remains available.

`alembic upgrade head` adds nullable `signed_error` and `reconciled_at` columns;
legacy prediction rows and artifacts are preserved. Insufficient indicator
history yields null values, and empty performance sets return null metrics.

## Backend product readiness (Milestone 5)

`GET /api/v1/stocks`, `/api/v1/stocks/search`, and
`GET /api/v1/stocks/{symbol}` return consistent availability metadata. The
approved, active `model_registry` row is authoritative for versioned models;
rejected or inactive rows never make a prediction available. The original
RELIANCE artifact remains a compatibility path only for RELIANCE and is labelled
with `active_model_version: "legacy"` when used. `latest_close` is the close of
the latest persisted daily candle, not a live quote. The stock responses also
include `latest_candle_date`, `historical_data_available`,
`historical_candle_count`, `prediction_available`, `active_model_version`, and
`data_freshness`.

`GET /api/v1/stocks/{symbol}/data-status` reads only the local database. It
returns total candles, historical coverage dates, last update attempt and status,
last successful update time, and a sanitized error summary. `data_source_type`
is `persisted_historical_candles` and `live_quote_available` is always false.
Freshness is based on calendar age of the last candle: `recent` means at most
four days old (to allow weekends/short closures), `stale` means older, `unknown`
means a future-dated stored candle, and `unavailable` means there are no candles.
This is a storage freshness hint, not an exchange-calendar guarantee.

Reconciliation can be run manually from the repository root using the same
service as Milestone 4. Always review a dry run before committing results:

```powershell
backend\.venv\Scripts\python.exe -m backend.reconcile_predictions --all --dry-run
backend\.venv\Scripts\python.exe -m backend.reconcile_predictions --symbol TCS --dry-run
backend\.venv\Scripts\python.exe -m backend.reconcile_predictions --all
backend\.venv\Scripts\python.exe -m backend.reconcile_predictions --symbol RELIANCE --as-of 2026-12-07
```

The JSON result reports reconciled, pending, invalid, skipped/already reconciled
counts. Dry-run mode rolls back its database transaction. The command uses
existing candles only and never contacts Upstox. A future scheduler may invoke
this command after daily market-data ingestion completes; the schedule should
wait for candle persistence and should log the command result. No scheduler is
installed in this milestone.

`watchlist_entries.owner_key` is only a storage scope, not an authenticated user
identity. No watchlist API is exposed until authentication provides a trusted
principal. When auth is added, derive the owner scope server-side from the
verified subject (or store its stable subject ID); never accept `owner_key` as a
client-selected account identifier. Migrate existing single-user entries only
after defining an explicit ownership mapping.

## Reliability and architecture hardening (Milestone 8)

The runtime database URL is configurable through `STOCKIQ_DATABASE_URL`. When
unset, the API uses `backend/stockiq.db` as before. Alembic reads the same
variable, so startup and migrations can target the same configured database.
For example, set the variable in PowerShell before both commands:

```powershell
$env:STOCKIQ_DATABASE_URL = 'sqlite:///D:/data/stockiq.db'
uv run alembic upgrade head
..\.venv\Scripts\python.exe -m uvicorn backend.main:app
```

SQLite connections enable foreign-key enforcement and use a 30-second lock
wait, reducing silent orphan rows and transient `database is locked` failures
under concurrent API and ingestion work. The setting applies to application
connections; Alembic continues to manage schema changes.

`GET /api/v1/health` is a liveness check and does not query dependencies.
`GET /api/v1/ready` performs a lightweight database query and returns `503`
with a sanitized dependency status if the database cannot be reached. Use the
readiness route for deployment traffic checks and the health route for process
liveness checks.

Prediction generation uses `POST /api/v1/stocks/{symbol}/prediction`. Repeated
POSTs for the same stock, as-of date, and model version return the same persisted
history record ID; inference may be rerun, but the unique history key prevents
duplicate forecasts. `GET` on that path only returns the latest saved history
item (`404` when none exists) and never runs inference. The GET response now
uses the prediction-history contract; callers that need a newly generated full
forecast should use POST.

Set `STOCKIQ_CORS_ORIGINS` to a comma-separated list of trusted frontend origins
for deployment. The default permits only the two local Vite development origins.
