import json
from datetime import date

from sqlalchemy.orm import Session

from app.ml.pipeline import build_all_forecasts, load_demand_frame
from app.models import ForecastResult, HistoricalDemand, Hospital, ModelTrainingRun


def ingest_dataframe(db: Session, df, source: str = "csv_upload") -> int:
    hospitals = {h.id: h for h in db.query(Hospital).all()}
    by_name = {h.name.lower(): h.id for h in hospitals.values()}
    count = 0
    for _, row in df.iterrows():
        hospital_id = row.get("hospital_id")
        if hospital_id is None or (isinstance(hospital_id, float) and hospital_id != hospital_id):
            name = str(row.get("hospital_name") or "").lower()
            hospital_id = by_name.get(name)
        if not hospital_id or int(hospital_id) not in hospitals:
            continue
        demand_date = row["date"].date() if hasattr(row["date"], "date") else row["date"]
        existing = (
            db.query(HistoricalDemand)
            .filter_by(
                hospital_id=int(hospital_id),
                demand_date=demand_date,
                blood_group=row["blood_group"],
                component=row["component"],
                source=source,
            )
            .first()
        )
        if existing:
            existing.units = int(row["demand_units"])
        else:
            db.add(
                HistoricalDemand(
                    hospital_id=int(hospital_id),
                    demand_date=demand_date,
                    blood_group=row["blood_group"],
                    component=row["component"],
                    units=int(row["demand_units"]),
                    source=source,
                )
            )
        count += 1
    db.flush()
    return count


def upload_dataset(db: Session, content: bytes, filename: str) -> dict:
    from app.ml.pipeline import aggregate_demand

    df = load_demand_frame(content, filename)
    rows = ingest_dataframe(db, aggregate_demand(df))
    return {"rows_ingested": rows, "is_sample": "sample" in filename.lower()}


def demand_frame_from_db(db: Session):
    import pandas as pd

    rows = db.query(HistoricalDemand).all()
    data = [
        {
            "hospital_id": r.hospital_id,
            "date": r.demand_date,
            "blood_group": r.blood_group,
            "component": r.component,
            "demand_units": r.units,
        }
        for r in rows
    ]
    return pd.DataFrame(data)


def train_and_store(db: Session, horizon: int = 14) -> ModelTrainingRun:
    df = demand_frame_from_db(db)
    if df.empty:
        raise ValueError("No historical demand rows available. Upload a dataset first.")
    df["date"] = pd_to_datetime(df["date"])
    forecasts, comparison = build_all_forecasts(df, horizon)
    if not forecasts:
        raise ValueError("Not enough chronological history (need at least 14 days per series).")
    has_real = db.query(HistoricalDemand).filter(HistoricalDemand.source != "sample_csv").first() is not None
    is_sample_flag = not has_real
    db.query(ForecastResult).filter(ForecastResult.horizon_days == horizon).delete()
    maes, rmses, mapes = [], [], []
    for item in forecasts:
        hospital_id, group, component = item.key
        for forecast_date, value in item.forecast:
            db.add(
                ForecastResult(
                    hospital_id=int(hospital_id),
                    blood_group=group,
                    component=component,
                    forecast_date=forecast_date,
                    predicted_units=round(value, 3),
                    horizon_days=horizon,
                    model_name=item.model_name,
                    mae=item.mae,
                    rmse=item.rmse,
                    mape=item.mape,
                    is_sample=is_sample_flag,
                )
            )
        maes.append(item.mae)
        rmses.append(item.rmse)
        if item.mape is not None:
            mapes.append(item.mape)
    run = ModelTrainingRun(
        model_name="ensemble_chronological_best",
        horizon_days=horizon,
        mae=sum(maes) / len(maes) if maes else None,
        rmse=sum(rmses) / len(rmses) if rmses else None,
        mape=sum(mapes) / len(mapes) if mapes else None,
        comparison_json=json.dumps(comparison),
        rows_used=len(df),
    )
    db.add(run)
    db.flush()
    return run


def pd_to_datetime(series):
    import pandas as pd

    return pd.to_datetime(series)


def series_payload(db: Session, hospital_id: int | None, blood_group: str | None, component: str | None, horizon: int) -> dict:
    from datetime import timedelta

    query = db.query(HistoricalDemand)
    fquery = db.query(ForecastResult).filter(ForecastResult.horizon_days == horizon)
    if hospital_id:
        query = query.filter(HistoricalDemand.hospital_id == hospital_id)
        fquery = fquery.filter(ForecastResult.hospital_id == hospital_id)
    if blood_group:
        query = query.filter(HistoricalDemand.blood_group == blood_group)
        fquery = fquery.filter(ForecastResult.blood_group == blood_group)
    if component:
        query = query.filter(HistoricalDemand.component == component)
        fquery = fquery.filter(ForecastResult.component == component)
    history_rows = query.order_by(HistoricalDemand.demand_date.asc()).all()
    forecast_rows = fquery.order_by(ForecastResult.forecast_date.asc()).all()
    hospital_name = None
    if hospital_id:
        hospital = db.get(Hospital, hospital_id)
        hospital_name = hospital.name if hospital else None

    history_by_date: dict[date, int] = {}
    for r in history_rows:
        history_by_date[r.demand_date] = history_by_date.get(r.demand_date, 0) + int(r.units)
    forecast_by_date: dict[date, float] = {}
    for r in forecast_rows:
        forecast_by_date[r.forecast_date] = forecast_by_date.get(r.forecast_date, 0.0) + float(r.predicted_units)

    maes = [r.mae for r in forecast_rows if r.mae is not None]
    rmses = [r.rmse for r in forecast_rows if r.rmse is not None]
    mapes = [r.mape for r in forecast_rows if r.mape is not None]
    model_names = {r.model_name for r in forecast_rows}
    model_label = next(iter(model_names)) if len(model_names) == 1 else ("ensemble_per_series" if model_names else "untrained")

    history = [{"date": d, "actual": u, "predicted": None} for d, u in sorted(history_by_date.items())]
    forecast = [{"date": d, "actual": None, "predicted": round(u, 3)} for d, u in sorted(forecast_by_date.items())]
    return {
        "hospital_id": hospital_id,
        "hospital_name": hospital_name,
        "blood_group": blood_group or "ALL",
        "component": component or "ALL",
        "model_name": model_label,
        "horizon_days": horizon,
        "mae": (sum(maes) / len(maes)) if maes else None,
        "rmse": (sum(rmses) / len(rmses)) if rmses else None,
        "mape": (sum(mapes) / len(mapes)) if mapes else None,
        "is_sample": True,
        "history": history[-90:],
        "forecast": forecast,
    }
