from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from io import BytesIO, StringIO
from math import sqrt

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from app.core.constants import BloodComponent, BloodGroup


REQUIRED_COLUMNS = {"date", "blood_group", "component", "demand_units"}
OPTIONAL_HOSPITAL = {"hospital_id", "hospital_name"}


@dataclass
class SeriesForecast:
    key: tuple
    model_name: str
    mae: float
    rmse: float
    mape: float | None
    history: list[tuple[date, float]]
    forecast: list[tuple[date, float]]


def _parse_component(value: str) -> str:
    raw = str(value).strip().lower()
    aliases = {
        "whole blood": BloodComponent.WHOLE_BLOOD,
        "whole_blood": BloodComponent.WHOLE_BLOOD,
        "prbc": BloodComponent.PRBC,
        "packed red blood cells": BloodComponent.PRBC,
        "packed_red_blood_cells": BloodComponent.PRBC,
        "platelets": BloodComponent.PLATELETS,
        "plasma": BloodComponent.PLASMA,
    }
    if raw not in aliases and raw not in BloodComponent._value2member_map_:
        raise ValueError(f"Unknown component: {value}")
    return aliases.get(raw, raw)


def _parse_group(value: str) -> str:
    raw = str(value).strip().upper().replace(" ", "")
    if raw not in BloodGroup._value2member_map_:
        raise ValueError(f"Unknown blood group: {value}")
    return raw


def load_demand_frame(content: bytes, filename: str) -> pd.DataFrame:
    if filename.lower().endswith(".csv"):
        text = content.decode("utf-8-sig")
        df = pd.read_csv(StringIO(text))
    elif filename.lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(BytesIO(content))
    else:
        raise ValueError("Upload a CSV or Excel file")
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    column_aliases = {
        "record_date": "date",
        "issue_date": "date",
        "used_date": "date",
        "blood_type": "blood_group",
        "product": "component",
        "component_name": "component",
        "units": "demand_units",
        "issued_units": "demand_units",
        "quantity": "demand_units",
        "blood_bank_name": "hospital_name",
        "facility_name": "hospital_name",
        "centre_name": "hospital_name",
    }
    df = df.rename(columns={k: v for k, v in column_aliases.items() if k in df.columns and v not in df.columns})
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["date"].isna().any():
        raise ValueError("Some rows have invalid dates")
    df["demand_units"] = pd.to_numeric(df["demand_units"], errors="coerce")
    df = df.dropna(subset=["demand_units"])
    df["demand_units"] = df["demand_units"].clip(lower=0)
    df["blood_group"] = df["blood_group"].map(_parse_group)
    df["component"] = df["component"].map(_parse_component)
    if "hospital_id" not in df.columns:
        df["hospital_id"] = None
    return df


def aggregate_demand(df: pd.DataFrame) -> pd.DataFrame:
    grouped = (
        df.groupby(["hospital_id", "date", "blood_group", "component"], dropna=False)["demand_units"]
        .sum()
        .reset_index()
        .sort_values("date")
    )
    return grouped


def _metrics(actual: np.ndarray, pred: np.ndarray) -> tuple[float, float, float | None]:
    mae = float(np.mean(np.abs(actual - pred)))
    rmse = float(sqrt(np.mean((actual - pred) ** 2)))
    nonzero = actual != 0
    mape = float(np.mean(np.abs((actual[nonzero] - pred[nonzero]) / actual[nonzero])) * 100) if nonzero.any() else None
    return mae, rmse, mape


def moving_average_forecast(y: np.ndarray, horizon: int, window: int = 7) -> np.ndarray:
    window = min(window, len(y))
    avg = float(np.mean(y[-window:]))
    return np.full(horizon, max(avg, 0.0))


def exponential_smoothing_forecast(y: np.ndarray, horizon: int, alpha: float = 0.35) -> np.ndarray:
    level = float(y[0])
    for value in y[1:]:
        level = alpha * float(value) + (1 - alpha) * level
    return np.full(horizon, max(level, 0.0))


def _lag_matrix(y: np.ndarray, lags: int = 7) -> tuple[np.ndarray, np.ndarray]:
    rows, targets = [], []
    for i in range(lags, len(y)):
        rows.append(y[i - lags : i])
        targets.append(y[i])
    return np.array(rows), np.array(targets)


def random_forest_forecast(y: np.ndarray, horizon: int, lags: int = 7) -> np.ndarray:
    lags = min(lags, max(len(y) - 3, 1))
    X, target = _lag_matrix(y, lags)
    if len(X) < 8:
        return moving_average_forecast(y, horizon)
    model = RandomForestRegressor(n_estimators=80, random_state=42, min_samples_leaf=2)
    model.fit(X, target)
    history = list(y[-lags:])
    preds = []
    for _ in range(horizon):
        pred = float(model.predict(np.array(history[-lags:]).reshape(1, -1))[0])
        pred = max(pred, 0.0)
        preds.append(pred)
        history.append(pred)
    return np.array(preds)


def chronological_validate(y: np.ndarray, horizon: int) -> dict[str, dict]:
    if len(y) < horizon + 10:
        split = max(len(y) - max(horizon, 5), int(len(y) * 0.7))
    else:
        split = len(y) - horizon
    train, test = y[:split], y[split:]
    h = len(test)
    candidates = {
        "moving_average": moving_average_forecast(train, h),
        "exponential_smoothing": exponential_smoothing_forecast(train, h),
        "random_forest": random_forest_forecast(train, h),
    }
    scores = {}
    for name, pred in candidates.items():
        mae, rmse, mape = _metrics(test, pred[:h])
        scores[name] = {"mae": mae, "rmse": rmse, "mape": mape, "pred": pred[:h]}
    best = min(scores, key=lambda k: scores[k]["rmse"])
    return {"best": best, "scores": scores}


def forecast_series(dates: list[date], values: list[float], horizon: int) -> SeriesForecast:
    y = np.array(values, dtype=float)
    validation = chronological_validate(y, min(horizon, 14))
    best_name = validation["best"]
    generators = {
        "moving_average": moving_average_forecast,
        "exponential_smoothing": exponential_smoothing_forecast,
        "random_forest": random_forest_forecast,
    }
    preds = generators[best_name](y, horizon)
    last_date = dates[-1]
    forecast = [(last_date + timedelta(days=i + 1), float(preds[i])) for i in range(horizon)]
    best_scores = validation["scores"][best_name]
    return SeriesForecast(
        key=(),
        model_name=best_name,
        mae=best_scores["mae"],
        rmse=best_scores["rmse"],
        mape=best_scores["mape"],
        history=list(zip(dates, values)),
        forecast=forecast,
    )


def build_all_forecasts(df: pd.DataFrame, horizon: int) -> tuple[list[SeriesForecast], dict]:
    results: list[SeriesForecast] = []
    comparisons: dict[str, dict] = {}
    grouped = aggregate_demand(df)
    for (hospital_id, blood_group, component), part in grouped.groupby(
        ["hospital_id", "blood_group", "component"], dropna=False
    ):
        part = part.sort_values("date")
        if len(part) < 14:
            continue
        dates = [d.date() if hasattr(d, "date") else d for d in part["date"]]
        values = [float(v) for v in part["demand_units"]]
        series = forecast_series(dates, values, horizon)
        series.key = (hospital_id, blood_group, component)
        results.append(series)
        comparisons[f"{hospital_id}-{blood_group}-{component}"] = {
            "model": series.model_name,
            "mae": series.mae,
            "rmse": series.rmse,
            "mape": series.mape,
        }
    return results, comparisons
