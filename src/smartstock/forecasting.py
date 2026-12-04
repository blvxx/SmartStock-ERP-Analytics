from __future__ import annotations

import numpy as np
import pandas as pd

MODEL_NAMES = ("naive", "moving_average_7", "seasonal_naive_7", "croston", "sba")


def build_daily_demand(sales: pd.DataFrame) -> pd.DataFrame:
    """Build a dense daily demand series; customer returns do not reduce demand."""
    columns = ["product_id", "date", "quantity"]
    if sales.empty or not {"product_id", "date", "quantity"}.issubset(sales.columns):
        return pd.DataFrame(columns=columns)
    data = sales.copy()
    if "operation_type" in data.columns:
        data = data[data["operation_type"].astype(str).str.upper().eq("SALE")]
    data["date"] = pd.to_datetime(data["date"], errors="coerce").dt.normalize()
    data["quantity"] = pd.to_numeric(data["quantity"], errors="coerce")
    data = data.dropna(subset=["product_id", "date", "quantity"])
    if data.empty:
        return pd.DataFrame(columns=columns)
    daily = data.groupby(["product_id", "date"], as_index=False)["quantity"].sum()
    daily["quantity"] = daily["quantity"].clip(lower=0)
    result = []
    for product_id, group in daily.groupby("product_id"):
        indexed = group.set_index("date")["quantity"].sort_index()
        calendar = pd.date_range(indexed.index.min(), indexed.index.max(), freq="D")
        result.append(pd.DataFrame({
            "product_id": product_id,
            "date": calendar,
            "quantity": indexed.reindex(calendar, fill_value=0).to_numpy(),
        }))
    return pd.concat(result, ignore_index=True) if result else pd.DataFrame(columns=columns)


def _croston_rate(train: np.ndarray, alpha: float = 0.1, bias_adjusted: bool = False) -> float:
    """Croston intermittent-demand rate; SBA applies the standard small-sample correction."""
    if not 0 < alpha <= 1:
        raise ValueError("Croston alpha must be in (0, 1]")
    values = np.maximum(np.asarray(train, dtype=float), 0.0)
    nonzero = np.flatnonzero(values > 0)
    if len(nonzero) == 0:
        return 0.0
    first = int(nonzero[0])
    size_estimate = float(values[first])
    interval_estimate = float(first + 1)
    previous = first
    for index in nonzero[1:]:
        index = int(index)
        interval = float(index - previous)
        size_estimate = alpha * float(values[index]) + (1 - alpha) * size_estimate
        interval_estimate = alpha * interval + (1 - alpha) * interval_estimate
        previous = index
    rate = size_estimate / interval_estimate
    return rate * (1 - alpha / 2) if bias_adjusted else rate


def _predict(train: np.ndarray, model: str, horizon: int) -> np.ndarray:
    if horizon < 1:
        raise ValueError("horizon must be positive")
    if len(train) == 0:
        raise ValueError("training history must not be empty")
    if model == "naive":
        values = np.repeat(train[-1], horizon)
    elif model == "moving_average_7":
        values = np.repeat(float(np.mean(train[-7:])), horizon)
    elif model == "seasonal_naive_7":
        if len(train) < 7:
            raise ValueError("seasonal_naive_7 requires at least 7 observations")
        values = np.resize(train[-7:], horizon)
    elif model == "croston":
        values = np.repeat(_croston_rate(train), horizon)
    elif model == "sba":
        values = np.repeat(_croston_rate(train, bias_adjusted=True), horizon)
    else:
        raise ValueError(f"Unknown forecasting model: {model}")
    return np.maximum(values.astype(float), 0.0)


def forecast_series(series: pd.Series, horizon: int, model: str) -> np.ndarray:
    values = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    return _predict(values, model, horizon)


def _metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    errors = predicted - actual
    denominator = float(np.abs(actual).sum())
    return {
        "mae": float(np.mean(np.abs(errors))),
        "rmse": float(np.sqrt(np.mean(np.square(errors)))),
        "wape": float(np.abs(errors).sum() / denominator) if denominator > 0 else float("nan"),
    }


def evaluate_models(
    daily_demand: pd.DataFrame,
    horizon: int = 7,
    min_train_size: int = 28,
    step: int | None = None,
    max_folds: int = 6,
) -> pd.DataFrame:
    """Expanding-window backtest. Every fold predicts only dates after its train window."""
    columns = ["product_id", "model", "folds", "mae", "rmse", "wape"]
    if daily_demand.empty:
        return pd.DataFrame(columns=columns)
    if horizon < 1 or min_train_size < 7 or max_folds < 1:
        raise ValueError("horizon/max_folds must be positive and min_train_size at least 7")
    step = step or horizon
    if step < 1:
        raise ValueError("step must be positive")
    rows = []
    for product_id, group in daily_demand.groupby("product_id"):
        values = group.sort_values("date")["quantity"].to_numpy(dtype=float)
        if len(values) <= min_train_size:
            continue
        fold_errors: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {name: [] for name in MODEL_NAMES}
        test_ends = list(range(min_train_size + horizon, len(values) + 1, step))[-max_folds:]
        for test_end in test_ends:
            test_start = test_end - horizon
            train = values[:test_start]
            actual = values[test_start:test_end]
            for model in MODEL_NAMES:
                predicted = _predict(train, model, len(actual))
                fold_errors[model].append((actual, predicted))
        for model, folds in fold_errors.items():
            if not folds:
                continue
            actual = np.concatenate([pair[0] for pair in folds])
            predicted = np.concatenate([pair[1] for pair in folds])
            rows.append({"product_id": product_id, "model": model, "folds": len(folds), **_metrics(actual, predicted)})
    return pd.DataFrame(rows, columns=columns)


def build_forecasts(
    daily_demand: pd.DataFrame,
    evaluation: pd.DataFrame,
    horizon: int = 14,
    min_train_size: int = 28,
) -> pd.DataFrame:
    """Select the lowest-WAPE baseline per product and forecast the next calendar days."""
    columns = ["product_id", "date", "forecast_quantity", "model", "validation_wape"]
    if daily_demand.empty:
        return pd.DataFrame(columns=columns)
    rows = []
    for product_id, group in daily_demand.groupby("product_id"):
        history = group.sort_values("date")
        values = history["quantity"].to_numpy(dtype=float)
        if len(values) < min_train_size:
            continue
        scores = evaluation[evaluation["product_id"].eq(product_id)].dropna(subset=["wape"])
        if scores.empty:
            continue
        # Deterministic tie-break: moving average, then seasonal naive, then naive.
        priority = {"croston": 0, "sba": 1, "moving_average_7": 2, "seasonal_naive_7": 3, "naive": 4}
        scores = scores.assign(_priority=scores["model"].map(priority)).sort_values(["wape", "_priority"])
        best = str(scores.iloc[0]["model"])
        predicted = _predict(values, best, horizon)
        start = pd.Timestamp(history["date"].max()) + pd.Timedelta(days=1)
        for date, quantity in zip(pd.date_range(start, periods=horizon, freq="D"), predicted):
            rows.append({
                "product_id": product_id,
                "date": date,
                "forecast_quantity": float(quantity),
                "model": best,
                "validation_wape": float(scores.iloc[0]["wape"]),
            })
    return pd.DataFrame(rows, columns=columns)


def run_forecasting(sales: pd.DataFrame, horizon: int = 14) -> tuple[pd.DataFrame, pd.DataFrame]:
    demand = build_daily_demand(sales)
    evaluation = evaluate_models(demand)
    forecasts = build_forecasts(demand, evaluation, horizon=horizon)
    return forecasts, evaluation
