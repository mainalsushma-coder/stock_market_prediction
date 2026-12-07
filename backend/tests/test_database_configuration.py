import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def test_runtime_database_url_and_sqlite_connection_pragmas_use_isolated_database(tmp_path):
    database_path = tmp_path / "runtime.db"
    env = os.environ.copy()
    env["STOCKIQ_DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"
    script = (
        "from backend.apps.db.database import DATABASE_URL, engine; "
        "connection = engine.connect(); "
        "print(DATABASE_URL); "
        "print(connection.exec_driver_sql('PRAGMA foreign_keys').scalar()); "
        "print(connection.exec_driver_sql('PRAGMA busy_timeout').scalar()); "
        "connection.close()"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, env=env,
        capture_output=True, text=True, check=True,
    )
    assert str(database_path).replace("\\", "/") in result.stdout
    assert "\n1\n30000\n" in result.stdout
    assert database_path.is_file()
