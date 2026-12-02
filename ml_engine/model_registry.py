"""Existing and lightweight candidate regressors used for evaluation."""

from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def build_model_candidates():
    """Return fresh estimator instances in stable evaluation order."""
    return {
        "Linear Regression": LinearRegression(),
        "Ridge Regression": Pipeline([
            ("scaler", StandardScaler()),
            ("model", Ridge(alpha=1.0)),
        ]),
        "Lasso Regression": Pipeline([
            ("scaler", StandardScaler()),
            ("model", Lasso(alpha=0.1, max_iter=10000)),
        ]),
        "Random Forest": RandomForestRegressor(
            n_estimators=200,
            max_depth=5,
            min_samples_leaf=5,
            random_state=42,
            n_jobs=-1,
        ),
    }


def model_configurations():
    return {
        "Linear Regression": {},
        "Ridge Regression": {"alpha": 1.0, "scaler": "StandardScaler"},
        "Lasso Regression": {
            "alpha": 0.1,
            "max_iter": 10000,
            "scaler": "StandardScaler",
        },
        "Random Forest": {
            "n_estimators": 200,
            "max_depth": 5,
            "min_samples_leaf": 5,
            "random_state": 42,
        },
    }
