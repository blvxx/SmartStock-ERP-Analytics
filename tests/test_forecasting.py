import numpy as np
import pandas as pd
import pytest

from smartstock.forecasting import (
    build_daily_demand,
    build_forecasts,
    evaluate_models,
    forecast_series,
    run_forecasting,
)


def test_daily_demand_fills_missing_dates_and_ignores_returns():
    sales = pd.DataFrame([
        {"product_id": "P1", "date": "2026-01-01", "quantity": 3, "operation_type": "SALE"},
        {"product_id": "P1", "date": "2026-01-03", "quantity": 2, "operation_type": "SALE"},
        {"product_id": "P1", "date": "2026-01-03", "quantity": -1, "operation_type": "RETURN"},
    ])
    daily = build_daily_demand(sales)
    assert daily["quantity"].tolist() == [3, 0, 2]


def test_forecast_baselines_are_non_negative_and_deterministic():
    series = pd.Series([1, 2, 3, 4, 5, 6, 7, 8])
    assert forecast_series(series, 3, "naive").tolist() == [8, 8, 8]
    assert forecast_series(series, 2, "moving_average_7").tolist() == [5, 5]
    assert forecast_series(series, 3, "seasonal_naive_7").tolist() == [2, 3, 4]
    assert np.all(forecast_series(pd.Series([-2, -1]), 2, "naive") >= 0)


def test_seasonal_model_requires_week_of_history():
    with pytest.raises(ValueError):
        forecast_series(pd.Series([1, 2, 3]), 2, "seasonal_naive_7")


def test_backtest_uses_future_holdout_and_returns_metrics():
    dates = pd.date_range("2026-01-01", periods=70, freq="D")
    demand = pd.DataFrame({"product_id": "P1", "date": dates, "quantity": [4.0] * 70})
    evaluation = evaluate_models(demand, horizon=7, min_train_size=28, step=7, max_folds=4)
    assert set(evaluation["model"]) == {"naive", "moving_average_7", "seasonal_naive_7", "croston", "sba"}
    exact_models = evaluation[evaluation["model"].isin(["naive", "moving_average_7", "seasonal_naive_7", "croston"])]
    assert (exact_models["mae"] == 0).all()
    assert (exact_models["rmse"] == 0).all()
    assert (exact_models["wape"] == 0).all()
    sba = evaluation[evaluation["model"].eq("sba")]
    assert (sba["mae"] > 0).all()


def test_forecasts_start_after_last_actual_day_and_choose_best_model():
    dates = pd.date_range("2026-01-01", periods=70, freq="D")
    demand = pd.DataFrame({"product_id": "P1", "date": dates, "quantity": [5.0] * 70})
    evaluation = evaluate_models(demand)
    forecasts = build_forecasts(demand, evaluation, horizon=5)
    assert len(forecasts) == 5
    assert forecasts["date"].min() == dates.max() + pd.Timedelta(days=1)
    assert forecasts["forecast_quantity"].tolist() == [5.0] * 5


def test_run_forecasting_handles_empty_sales():
    forecasts, evaluation = run_forecasting(pd.DataFrame())
    assert forecasts.empty
    assert evaluation.empty



def test_croston_and_sba_forecast_intermittent_demand():
    from smartstock.forecasting import forecast_series

    history = pd.Series([0, 0, 4, 0, 0, 0, 8, 0, 0, 0])
    croston = forecast_series(history, 4, "croston")
    sba = forecast_series(history, 4, "sba")
    assert len(croston) == 4
    assert (croston == croston[0]).all()
    assert (sba == sba[0]).all()
    assert croston[0] > sba[0] > 0


def test_croston_returns_zero_for_all_zero_history():
    from smartstock.forecasting import forecast_series

    assert forecast_series(pd.Series([0, 0, 0, 0]), 3, "croston").tolist() == [0, 0, 0]
    assert forecast_series(pd.Series([0, 0, 0, 0]), 3, "sba").tolist() == [0, 0, 0]


def test_croston_alpha_validation():
    from smartstock.forecasting import _croston_rate

    with pytest.raises(ValueError, match="alpha"):
        _croston_rate(np.array([0, 1, 0]), alpha=0)
