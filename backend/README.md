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
