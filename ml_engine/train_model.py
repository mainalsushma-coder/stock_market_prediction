
import pandas as pd

from sklearn.linear_model import LinearRegression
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


# -----------------------------------
# 1. Fetch Historical Data
# -----------------------------------

df = get_upstox_stock_data(
    instrument_key="NSE_EQ|INE002A01018",
    symbol="RELIANCE",
    from_date="2025-01-01",
    to_date="2025-03-31"
)


# -----------------------------------
# 2. Preprocess Data
# -----------------------------------

df = preprocess_stock_data(df)


# -----------------------------------
# 3. Prepare X and y
# -----------------------------------

X, y = prepare_ml_data(df)


# -----------------------------------
# 4. Train-Test Split
# -----------------------------------

X_train, X_test, y_train, y_test = (
    split_time_series(X, y)
)


# -----------------------------------
# 5. Train Linear Regression
# -----------------------------------

model = LinearRegression()

model.fit(X_train, y_train)


# -----------------------------------
# 6. Make Predictions
# -----------------------------------

y_pred = model.predict(X_test)


# -----------------------------------
# 7. Evaluate Model
# -----------------------------------

mae = mean_absolute_error(y_test, y_pred)

mse = mean_squared_error(y_test, y_pred)

rmse = mse ** 0.5

r2 = r2_score(y_test, y_pred)


print("\n========== LINEAR REGRESSION ==========")

print("MAE:", mae)

print("MSE:", mse)

print("RMSE:", rmse)

print("R2 Score:", r2)


# -----------------------------------
# 8. Compare With Baseline
# -----------------------------------

baseline_predictions = X_test["Close"]

baseline_mae = mean_absolute_error(
    y_test,
    baseline_predictions
)

print("\n========== BASELINE COMPARISON ==========")

print("Model MAE:", mae)

print("Baseline MAE:", baseline_mae)


# -----------------------------------
# 9. Display Predictions
# -----------------------------------

results = pd.DataFrame({
    "Actual": y_test.values,
    "Predicted": y_pred,
    "Baseline": baseline_predictions.values
})

print("\n========== PREDICTION RESULTS ==========")

print(results)
