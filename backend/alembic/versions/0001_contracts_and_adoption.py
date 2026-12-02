"""Adopt legacy StockIQ databases and add shared V2 data contracts.

Existing tables are extended in place with batch operations. Legacy prediction
rows are retained; only stock identity is linked, while unknown model versions,
target dates, and actual outcomes remain NULL.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0001_contracts"
down_revision = None
branch_labels = None
depends_on = None


def _tables():
    return set(inspect(op.get_bind()).get_table_names())


def _has_index(table, name):
    return name in {item["name"] for item in inspect(op.get_bind()).get_indexes(table)}


def _create_index_if_missing(name, table, columns, **kwargs):
    if not _has_index(table, name):
        op.create_index(name, table, columns, **kwargs)


def _create_legacy_tables_if_missing():
    tables = _tables()
    if "stocks" not in tables:
        op.create_table(
            "stocks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("symbol", sa.String(20), nullable=False, unique=True),
            sa.Column("company_name", sa.String(100), nullable=False),
            sa.Column("exchange", sa.String(10), nullable=False),
        )
    if "prediction_history" not in tables:
        op.create_table(
            "prediction_history",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("symbol", sa.String(20), nullable=False),
            sa.Column("as_of_date", sa.Date(), nullable=False),
            sa.Column("latest_close", sa.Float(), nullable=False),
            sa.Column("predicted_close", sa.Float(), nullable=False),
            sa.Column("predicted_change_percent", sa.Float(), nullable=False),
            sa.Column("model_name", sa.String(100), nullable=False),
            sa.Column("model_beats_baseline", sa.Boolean(), nullable=False),
            sa.Column("model_validation_mae", sa.Float(), nullable=False),
            sa.Column("baseline_validation_mae", sa.Float(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    tables = _tables()
    stock_indexes = {item["name"] for item in inspect(op.get_bind()).get_indexes("stocks")}
    if "ix_stocks_id" not in stock_indexes:
        op.create_index("ix_stocks_id", "stocks", ["id"])
    pred_indexes = {item["name"] for item in inspect(op.get_bind()).get_indexes("prediction_history")}
    for name, columns in (("ix_prediction_history_id", ["id"]), ("ix_prediction_history_symbol", ["symbol"])):
        if name not in pred_indexes:
            op.create_index(name, "prediction_history", columns)


def upgrade():
    _create_legacy_tables_if_missing()
    inspector = inspect(op.get_bind())
    stock_columns = {column["name"] for column in inspector.get_columns("stocks")}
    stock_additions = [
        ("instrument_key", sa.String(100), True),
        ("is_enabled", sa.Boolean(), False),
        ("availability_status", sa.String(24), False),
        ("availability_reason", sa.String(500), True),
        ("created_at", sa.DateTime(), False),
        ("updated_at", sa.DateTime(), False),
    ]
    with op.batch_alter_table("stocks") as batch:
        for name, typ, nullable in stock_additions:
            if name not in stock_columns:
                default = sa.text("0") if name == "is_enabled" else (sa.text("'pending'") if name == "availability_status" else (sa.func.current_timestamp() if name in ("created_at", "updated_at") else None))
                batch.add_column(sa.Column(name, typ, nullable=nullable, server_default=default))
        existing_constraints = inspect(op.get_bind()).get_unique_constraints("stocks")
        if not any(item.get("name") == "uq_stocks_instrument_key" for item in existing_constraints):
            batch.create_unique_constraint("uq_stocks_instrument_key", ["instrument_key"])
        existing_checks = inspect(op.get_bind()).get_check_constraints("stocks")
        if not any(item.get("name") == "ck_stock_availability_status" for item in existing_checks):
            batch.create_check_constraint("ck_stock_availability_status", "availability_status IN ('pending', 'available', 'unavailable')")
    op.execute(text("UPDATE stocks SET is_enabled = 1 WHERE is_enabled IS NULL"))
    op.execute(text("UPDATE stocks SET availability_status = 'pending' WHERE availability_status IS NULL"))
    op.execute(text("UPDATE stocks SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))
    op.execute(text("UPDATE stocks SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL"))
    with op.batch_alter_table("stocks") as batch:
        batch.alter_column("is_enabled", existing_type=sa.Boolean(), nullable=False, server_default=None)
        batch.alter_column("availability_status", existing_type=sa.String(24), nullable=False, server_default=None)
        batch.alter_column("created_at", existing_type=sa.DateTime(), nullable=False)
        batch.alter_column("updated_at", existing_type=sa.DateTime(), nullable=False)
        batch.alter_column("created_at", existing_type=sa.DateTime(), server_default=None)
        batch.alter_column("updated_at", existing_type=sa.DateTime(), server_default=None)

    # Create the referenced registry before SQLite batch-rebuilds
    # prediction_history with its foreign key.
    if "model_registry" not in _tables():
        op.create_table(
        "model_registry",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(80), nullable=False), sa.Column("algorithm", sa.String(80), nullable=False),
        sa.Column("artifact_path", sa.String(300), nullable=False), sa.Column("metadata_path", sa.String(300), nullable=False),
        sa.Column("feature_schema", sa.JSON(), nullable=False), sa.Column("training_started_at", sa.DateTime(), nullable=False),
        sa.Column("trained_at", sa.DateTime(), nullable=False), sa.Column("validation_status", sa.String(24), nullable=False, server_default="candidate"),
        sa.Column("selection_reason", sa.Text(), nullable=True), sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.UniqueConstraint("stock_id", "version", name="uq_model_stock_version"),
        sa.CheckConstraint("is_active = 0 OR validation_status = 'approved'", name="ck_active_model_approved"),
        sa.CheckConstraint("validation_status IN ('candidate', 'approved', 'rejected')", name="ck_model_validation_status"),
        sa.CheckConstraint("substr(artifact_path, 1, 1) NOT IN ('/', char(92)) AND instr(artifact_path, '..') = 0 AND instr(artifact_path, ':') = 0", name="ck_model_artifact_relative"),
        sa.CheckConstraint("substr(metadata_path, 1, 1) NOT IN ('/', char(92)) AND instr(metadata_path, '..') = 0 AND instr(metadata_path, ':') = 0", name="ck_model_metadata_relative"),
        )
    _create_index_if_missing("ix_model_registry_stock_id", "model_registry", ["stock_id"])
    _create_index_if_missing("ix_model_registry_validation_status", "model_registry", ["validation_status"])
    _create_index_if_missing("uq_one_active_model_per_stock", "model_registry", ["stock_id"], unique=True, sqlite_where=text("is_active = 1"))
    _create_index_if_missing("ix_model_registry_is_active", "model_registry", ["is_active"])

    prediction_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("prediction_history")}
    additions = [
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", name="fk_prediction_stock"), nullable=True),
        sa.Column("model_registry_id", sa.Integer(), sa.ForeignKey("model_registry.id", name="fk_prediction_model"), nullable=True),
        sa.Column("model_version", sa.String(80), nullable=True),
        sa.Column("target_market_date", sa.Date(), nullable=True),
        sa.Column("actual_close", sa.Numeric(18, 6), nullable=True),
        sa.Column("absolute_error", sa.Numeric(18, 6), nullable=True),
        sa.Column("percentage_error", sa.Numeric(12, 6), nullable=True),
        sa.Column("actual_return_percent", sa.Numeric(12, 6), nullable=True),
        sa.Column("predicted_return_percent", sa.Numeric(12, 6), nullable=True),
        sa.Column("direction_correct", sa.Boolean(), nullable=True),
        sa.Column("reconciliation_status", sa.String(24), nullable=False, server_default="legacy_unlinked"),
    ]
    with op.batch_alter_table("prediction_history") as batch:
        for column in additions:
            if column.name not in prediction_columns:
                batch.add_column(column)
    op.execute(text("UPDATE prediction_history SET reconciliation_status = 'legacy_unlinked' WHERE reconciliation_status IS NULL"))
    op.execute(text("UPDATE stocks SET company_name = 'Reliance Industries Limited' WHERE symbol = 'RELIANCE' AND (company_name IS NULL OR company_name = '')"))
    op.execute(text("INSERT INTO stocks (symbol, company_name, exchange, instrument_key, is_enabled, availability_status, created_at, updated_at) SELECT 'RELIANCE', 'Reliance Industries Limited', 'NSE', NULL, 1, 'pending', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP WHERE EXISTS (SELECT 1 FROM prediction_history WHERE UPPER(symbol) = 'RELIANCE') AND NOT EXISTS (SELECT 1 FROM stocks WHERE UPPER(symbol) = 'RELIANCE')"))
    op.execute(text("UPDATE prediction_history SET stock_id = (SELECT id FROM stocks WHERE UPPER(stocks.symbol) = UPPER(prediction_history.symbol)) WHERE stock_id IS NULL"))
    with op.batch_alter_table("prediction_history") as batch:
        batch.alter_column("latest_close", existing_type=sa.Float(), type_=sa.Numeric(18, 6), existing_nullable=False)
        batch.alter_column("predicted_close", existing_type=sa.Float(), type_=sa.Numeric(18, 6), existing_nullable=False)

    _create_index_if_missing("ix_prediction_history_stock_id", "prediction_history", ["stock_id"])
    _create_index_if_missing("ix_prediction_history_model_registry_id", "prediction_history", ["model_registry_id"])
    _create_index_if_missing("ix_prediction_history_target_market_date", "prediction_history", ["target_market_date"])
    _create_index_if_missing("ix_prediction_history_reconciliation_status", "prediction_history", ["reconciliation_status"])

    if "market_candles" not in _tables():
        op.create_table(
        "market_candles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("market_date", sa.Date(), nullable=False),
        sa.Column("open", sa.Numeric(18, 6), nullable=False), sa.Column("high", sa.Numeric(18, 6), nullable=False),
        sa.Column("low", sa.Numeric(18, 6), nullable=False), sa.Column("close", sa.Numeric(18, 6), nullable=False),
        sa.Column("volume", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.UniqueConstraint("stock_id", "market_date", name="uq_market_candle_stock_date"),
        )
    _create_index_if_missing("ix_market_candles_stock_id", "market_candles", ["stock_id"])
    _create_index_if_missing("ix_market_candles_market_date", "market_candles", ["market_date"])
    if "market_data_updates" not in _tables():
        op.create_table(
        "market_data_updates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_from", sa.Date(), nullable=True), sa.Column("requested_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("records_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_inserted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("completed_at", sa.DateTime(), nullable=True), sa.Column("error_message", sa.Text(), nullable=True),
        )
    _create_index_if_missing("ix_market_data_updates_stock_id", "market_data_updates", ["stock_id"])
    _create_index_if_missing("ix_market_data_updates_completed_at", "market_data_updates", ["completed_at"])
    if "watchlist_entries" not in _tables():
        op.create_table(
        "watchlist_entries",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("owner_key", sa.String(100), nullable=False),
        sa.Column("stock_id", sa.Integer(), sa.ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.UniqueConstraint("owner_key", "stock_id", name="uq_watchlist_owner_stock"),
        )
    _create_index_if_missing("ix_watchlist_entries_owner_key", "watchlist_entries", ["owner_key"])
    _create_index_if_missing("ix_watchlist_entries_stock_id", "watchlist_entries", ["stock_id"])


def downgrade():
    op.drop_table("watchlist_entries")
    op.drop_table("market_data_updates")
    op.drop_table("market_candles")
    for name in ("ix_prediction_history_reconciliation_status", "ix_prediction_history_target_market_date", "ix_prediction_history_model_registry_id", "ix_prediction_history_stock_id"):
        op.drop_index(name, table_name="prediction_history")
    with op.batch_alter_table("prediction_history") as batch:
        batch.alter_column("latest_close", existing_type=sa.Numeric(18, 6), type_=sa.Float(), existing_nullable=False)
        batch.alter_column("predicted_close", existing_type=sa.Numeric(18, 6), type_=sa.Float(), existing_nullable=False)
        for name in ("reconciliation_status", "direction_correct", "predicted_return_percent", "actual_return_percent", "percentage_error", "absolute_error", "actual_close", "target_market_date", "model_version", "model_registry_id", "stock_id"):
            batch.drop_column(name)
    op.drop_table("model_registry")
    with op.batch_alter_table("stocks") as batch:
        batch.drop_constraint("ck_stock_availability_status", type_="check")
        batch.drop_constraint("uq_stocks_instrument_key", type_="unique")
        for name in ("updated_at", "created_at", "availability_reason", "availability_status", "is_enabled", "instrument_key"):
            batch.drop_column(name)

