
import pandas as pd

from sklearn.linear_model import LinearRegression, Ridge, Lasso
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

from ml_engine.data_loader import (
    get_upstox_stock_data,
    preprocess_stock_data,
    prepare_ml_data,
    split_time_series
)


# 1. Fetch historical data
df = get_upstox_stock_data(
    instrument_key="NSE_EQ|INE002A01018",
    symbol="RELIANCE",
    from_date="2025-01-01",
    to_date="2025-03-31"
)

# 2. Preprocess data
df = preprocess_stock_data(df)

# 3. Prepare features and target
X, y = prepare_ml_data(df)

# 4. Chronological train-test split
X_train, X_test, y_train, y_test = split_time_series(X, y)


# 5. Define models
models = {
    "Linear Regression": LinearRegression(),

    "Ridge Regression": Pipeline([
        ("scaler", StandardScaler()),
        ("model", Ridge(alpha=1.0))
    ]),

    "Lasso Regression": Pipeline([
        ("scaler", StandardScaler()),
        ("model", Lasso(alpha=0.1, max_iter=10000))
    ])
}


# 6. Train and evaluate models
results = []

for name, model in models.items():

    model.fit(X_train, y_train)

    predictions = model.predict(X_test)

    mae = mean_absolute_error(y_test, predictions)
    mse = mean_squared_error(y_test, predictions)
    rmse = mse ** 0.5
    r2 = r2_score(y_test, predictions)

    results.append({
        "Model": name,
        "MAE": mae,
        "MSE": mse,
        "RMSE": rmse,
        "R2 Score": r2
    })


# 7. Baseline comparison
baseline_predictions = X_test["Close"]

baseline_mae = mean_absolute_error(
    y_test,
    baseline_predictions
)

results.append({
    "Model": "Baseline",
    "MAE": baseline_mae,
    "MSE": mean_squared_error(y_test, baseline_predictions),
    "RMSE": mean_squared_error(y_test, baseline_predictions) ** 0.5,
    "R2 Score": r2_score(y_test, baseline_predictions)
})


# 8. Display comparison
results_df = pd.DataFrame(results)

print("\n========== MODEL COMPARISON ==========")
print(results_df.to_string(index=False))
