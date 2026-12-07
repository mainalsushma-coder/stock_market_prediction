import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config


BACKEND = Path(__file__).resolve().parents[1]


def _upgrade(db_path, revision="head"):
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", "sqlite:///" + db_path.resolve().as_posix())
    command.upgrade(config, revision)


def test_alembic_uses_configured_database_url(tmp_path, monkeypatch):
    path = tmp_path / "configured.db"
    monkeypatch.setenv("STOCKIQ_DATABASE_URL", "sqlite:///" + path.as_posix())
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, "head")
    with sqlite3.connect(path) as conn:
        assert conn.execute("select version_num from alembic_version").fetchone()[0] == "0004_prediction_intelligence"


def test_fresh_database_migrations_seed_all_stocks(tmp_path):
    path = tmp_path / "fresh.db"
    _upgrade(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("select version_num from alembic_version").fetchone()[0] == "0004_prediction_intelligence"
        assert {row[1] for row in conn.execute("pragma table_info(prediction_history)")} >= {"signed_error", "reconciled_at"}
        stocks = conn.execute("select symbol,instrument_key,availability_status from stocks order by symbol").fetchall()
    assert len(stocks) == 5
    assert {row[0] for row in stocks} == {"RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"}
    assert all(row[1] and row[2] == "available" for row in stocks)


def test_legacy_predictions_survive_adoption_and_verified_seed(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE stocks (id INTEGER PRIMARY KEY, symbol VARCHAR(20) NOT NULL UNIQUE,
          company_name VARCHAR(100) NOT NULL, exchange VARCHAR(10) NOT NULL);
        CREATE TABLE prediction_history (id INTEGER PRIMARY KEY, symbol VARCHAR(20) NOT NULL,
          as_of_date DATE NOT NULL, latest_close FLOAT NOT NULL, predicted_close FLOAT NOT NULL,
          predicted_change_percent FLOAT NOT NULL, model_name VARCHAR(100) NOT NULL,
          model_beats_baseline BOOLEAN NOT NULL, model_validation_mae FLOAT NOT NULL,
          baseline_validation_mae FLOAT NOT NULL, created_at DATETIME NOT NULL);
        INSERT INTO stocks VALUES (1,'RELIANCE','Reliance Industries Limited','NSE');
        INSERT INTO prediction_history VALUES (17,'RELIANCE','2025-01-02',100,101,1,'legacy',1,2,3,'2025-01-02 10:00:00');
    """)
    conn.commit()
    conn.close()
    _upgrade(path)
    with sqlite3.connect(path) as conn:
        row = conn.execute("select id,symbol,latest_close,predicted_close,stock_id,reconciliation_status from prediction_history").fetchone()
        total = conn.execute("select count(*) from stocks").fetchone()[0]
    assert row == (17, "RELIANCE", 100, 101, 1, "legacy_unlinked")
    assert total == 5
    with sqlite3.connect(path) as conn:
        indexes = conn.execute("pragma index_list(prediction_history)").fetchall()
    assert any(row[1] == "uq_prediction_stock_date_version" and row[2] == 1 and row[4] == 1 for row in indexes)
