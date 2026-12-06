"""Seed the verified NSE cash equity registry.

Instrument keys and trading symbols were matched against the official Upstox
NSE BOD JSON instrument master (https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz),
downloaded 2026-12-06. Every row required segment NSE_EQ, exchange NSE, and
instrument_type EQ. This migration deliberately includes no guessed fallback.
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_verified_nse_stocks"
down_revision = "0001_contracts"
branch_labels = None
depends_on = None


STOCKS = (
    ("RELIANCE", "Reliance Industries Limited", "NSE", "NSE_EQ|INE002A01018"),
    ("TCS", "Tata Consultancy Services Limited", "NSE", "NSE_EQ|INE467B01029"),
    ("INFY", "Infosys Limited", "NSE", "NSE_EQ|INE009A01021"),
    ("HDFCBANK", "HDFC Bank Limited", "NSE", "NSE_EQ|INE040A01034"),
    ("ICICIBANK", "ICICI Bank Limited", "NSE", "NSE_EQ|INE090A01021"),
)


def upgrade():
    connection = op.get_bind()
    stocks = sa.table(
        "stocks",
        sa.column("id", sa.Integer), sa.column("symbol", sa.String),
        sa.column("company_name", sa.String), sa.column("exchange", sa.String),
        sa.column("instrument_key", sa.String), sa.column("is_enabled", sa.Boolean),
        sa.column("availability_status", sa.String), sa.column("availability_reason", sa.String),
        sa.column("created_at", sa.DateTime), sa.column("updated_at", sa.DateTime),
    )
    for symbol, company_name, exchange, key in STOCKS:
        found = connection.execute(sa.select(stocks.c.id).where(stocks.c.symbol == symbol)).scalar_one_or_none()
        values = {"company_name": company_name, "exchange": exchange, "instrument_key": key,
                  "is_enabled": True, "availability_status": "available",
                  "availability_reason": None, "updated_at": sa.func.current_timestamp()}
        if found is None:
            connection.execute(stocks.insert().values(symbol=symbol, created_at=sa.func.current_timestamp(), **values))
        else:
            # Respect a deliberate existing disablement while refreshing verified metadata.
            values.pop("is_enabled")
            connection.execute(stocks.update().where(stocks.c.id == found).values(**values))


def downgrade():
    # Registry rows may already own candles, updates, or predictions. Keep them.
    pass
