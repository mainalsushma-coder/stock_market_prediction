"""Database-backed stock registry operations."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.stock import Stock


def normalize_symbol(symbol: str) -> str:
    return str(symbol).strip().upper()


def get_stock_by_symbol(db: Session, symbol: str, *, active_only: bool = True) -> Stock:
    normalized = normalize_symbol(symbol)
    if not normalized:
        raise KeyError(normalized)
    query = select(Stock).where(Stock.symbol == normalized)
    if active_only:
        query = query.where(Stock.is_enabled.is_(True))
    stock = db.execute(query).scalar_one_or_none()
    if stock is None:
        raise KeyError(normalized)
    return stock


def get_all_active_stocks(db: Session) -> list[Stock]:
    return list(db.execute(select(Stock).where(Stock.is_enabled.is_(True)).order_by(Stock.symbol)).scalars())


def register_stock(
    db: Session, *, symbol: str, company_name: str, exchange: str,
    instrument_key: str | None = None, is_enabled: bool = True,
    availability_status: str | None = None, availability_reason: str | None = None,
) -> Stock:
    normalized = normalize_symbol(symbol)
    if not normalized or not company_name.strip() or not exchange.strip():
        raise ValueError("symbol, company_name, and exchange are required")
    if availability_status not in (None, "pending", "available", "unavailable"):
        raise ValueError("availability_status must be pending, available, or unavailable")
    if instrument_key is not None:
        instrument_key = instrument_key.strip() or None
    stock = db.execute(select(Stock).where(Stock.symbol == normalized)).scalar_one_or_none()
    status = availability_status or ("available" if instrument_key else "pending")
    values = dict(company_name=company_name.strip(), exchange=exchange.strip().upper(),
                  instrument_key=instrument_key, is_enabled=is_enabled,
                  availability_status=status, availability_reason=availability_reason)
    if stock is None:
        stock = Stock(symbol=normalized, **values)
        db.add(stock)
    else:
        for key, value in values.items():
            setattr(stock, key, value)
    db.flush()
    return stock


def update_stock_metadata(db: Session, symbol: str, **metadata) -> Stock:
    stock = get_stock_by_symbol(db, symbol, active_only=False)
    allowed = {"company_name", "exchange", "instrument_key", "is_enabled",
               "availability_status", "availability_reason"}
    unknown = set(metadata) - allowed
    if unknown:
        raise ValueError(f"Unsupported stock metadata fields: {', '.join(sorted(unknown))}")
    if "availability_status" in metadata and metadata["availability_status"] not in ("pending", "available", "unavailable"):
        raise ValueError("availability_status must be pending, available, or unavailable")
    for key, value in metadata.items():
        if isinstance(value, str):
            value = value.strip()
            if key == "exchange":
                value = value.upper()
            if key == "instrument_key" and not value:
                value = None
        setattr(stock, key, value)
    db.flush()
    return stock
