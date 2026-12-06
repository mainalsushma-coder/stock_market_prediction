import pytest

from apps.services.stock_registry import (
    get_all_active_stocks, get_stock_by_symbol, normalize_symbol, register_stock,
    update_stock_metadata,
)


def test_registry_targets_and_normalization(seeded_db):
    assert {s.symbol for s in get_all_active_stocks(seeded_db)} == {
        "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"
    }
    assert normalize_symbol("  tcs ") == "TCS"
    assert get_stock_by_symbol(seeded_db, "  tcs ").instrument_key == "NSE_EQ|INE467B01029"


def test_unknown_missing_key_and_disabled_stock(seeded_db):
    with pytest.raises(KeyError):
        get_stock_by_symbol(seeded_db, "NOPE")
    pending = register_stock(seeded_db, symbol="NEW", company_name="New Co", exchange="NSE")
    seeded_db.commit()
    assert pending.instrument_key is None
    update_stock_metadata(seeded_db, "NEW", is_enabled=False)
    seeded_db.commit()
    assert "NEW" not in {s.symbol for s in get_all_active_stocks(seeded_db)}
    with pytest.raises(KeyError):
        get_stock_by_symbol(seeded_db, "NEW")


def test_register_updates_existing_entry(seeded_db):
    stock = register_stock(seeded_db, symbol="tcs", company_name="Tata Consultancy Services", exchange="NSE",
                           instrument_key="NSE_EQ|INE467B01029")
    seeded_db.commit()
    assert stock.symbol == "TCS"
    assert get_stock_by_symbol(seeded_db, "TCS").company_name == "Tata Consultancy Services"
