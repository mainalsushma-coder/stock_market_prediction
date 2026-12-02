"""Small dependency-free helpers for reproducible ML evaluation reports."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import sklearn


REPORT_DIR = Path(__file__).resolve().parent / "reports"


def runtime_versions():
    return {"pandas": pd.__version__, "scikit_learn": sklearn.__version__}


def target_dates_for_samples(processed_data, sample_dates):
    """Map feature dates to their next-observation target dates by symbol."""
    target_dates = processed_data.sort_values(["Symbol", "Date"]).copy()
    target_dates["Target_Date"] = target_dates.groupby("Symbol")["Date"].shift(-1)
    target_dates = target_dates.drop_duplicates("Date").set_index("Date")["Target_Date"]
    aligned = target_dates.reindex(pd.Index(sample_dates))
    if aligned.isna().any():
        raise ValueError("Could not align every feature date to a target date")
    return aligned


def dataset_fingerprint(X, y, target_dates):
    """Return a stable SHA-256 digest for aligned features, labels, and dates."""
    if not X.index.equals(y.index) or not X.index.equals(target_dates.index):
        raise ValueError("Features, targets, and target dates must share an index")
    aligned = X.copy()
    aligned["__target__"] = y
    aligned["__target_date__"] = target_dates.astype(str)
    digest = pd.util.hash_pandas_object(aligned, index=True).values.tobytes()
    return hashlib.sha256(digest).hexdigest()


def write_report(report, filename):
    """Write stable, human-readable JSON under ml_engine/reports."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = REPORT_DIR / filename
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return output_path
