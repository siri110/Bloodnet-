from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.constants import EXPIRING_SOON_DAYS, BloodComponent, RequestStatus, StockClass
from app.models import BloodTransfer, ForecastResult, Hospital, InventoryBatch, ShortageAlert
from app.services.inventory import current_usable_map, expire_overdue_batches, is_expiring_soon, usable_units


def _forecast_totals(db: Session, days: int) -> dict[tuple[int, str, str], float]:
    start = date.today()
    end = start + timedelta(days=days)
    horizons = sorted(h for (h,) in db.query(ForecastResult.horizon_days).distinct().all())
    if not horizons:
        return {}
    chosen_horizon = next((h for h in horizons if h >= days), horizons[-1])
    rows = (
        db.query(ForecastResult)
        .filter(
            ForecastResult.horizon_days == chosen_horizon,
            ForecastResult.forecast_date >= start,
            ForecastResult.forecast_date < end,
        )
        .all()
    )
    totals: dict[tuple[int, str, str], float] = {}
    for row in rows:
        key = (row.hospital_id, row.blood_group, row.component)
        totals[key] = totals.get(key, 0.0) + float(row.predicted_units)
    return totals


def _incoming(db: Session) -> dict[tuple[int, str, str], int]:
    rows = (
        db.query(BloodTransfer)
        .filter(BloodTransfer.status.in_([RequestStatus.APPROVED, RequestStatus.IN_TRANSIT]))
        .all()
    )
    totals: dict[tuple[int, str, str], int] = {}
    for row in rows:
        key = (row.destination_hospital_id, row.blood_group, row.component)
        totals[key] = totals.get(key, 0) + row.units
    return totals


def classify(shortage: float, surplus: float, usable: int, expiring: int, forecast: float) -> str:
    if shortage > 0 and shortage >= max(forecast * 0.35, 3):
        return StockClass.CRITICAL_SHORTAGE
    if shortage > 0:
        return StockClass.LOW_STOCK
    if expiring > 0 and expiring >= max(usable * 0.4, 2):
        return StockClass.EXPIRING_SOON
    if surplus >= max(forecast * 0.5, 6):
        return StockClass.SURPLUS
    return StockClass.ADEQUATE


def refresh_alerts(db: Session, forecast_period_days: int = 7) -> list[ShortageAlert]:
    expire_overdue_batches(db)
    db.query(ShortageAlert).delete()
    hospitals = {h.id: h for h in db.query(Hospital).filter(Hospital.is_active.is_(True)).all()}
    usable = current_usable_map(db)
    forecasts = _forecast_totals(db, forecast_period_days)
    incoming = _incoming(db)
    keys = set(usable) | set(forecasts) | set(incoming)
    batches = db.query(InventoryBatch).all()
    expiring_map: dict[tuple[int, str, str], int] = {}
    for batch in batches:
        if is_expiring_soon(batch) and usable_units(batch) > 0:
            key = (batch.hospital_id, batch.blood_group, batch.component)
            expiring_map[key] = expiring_map.get(key, 0) + usable_units(batch)

    created: list[ShortageAlert] = []
    for key in keys:
        hospital_id, group, component = key
        hospital = hospitals.get(hospital_id)
        if not hospital:
            continue
        stock = usable.get(key, 0)
        forecast = forecasts.get(key, 0.0)
        safety = max(forecast * 0.2, 2.0)
        expected_in = incoming.get(key, 0)
        projected = stock + expected_in
        shortage = max(0.0, forecast + safety - projected)
        surplus = max(0.0, projected - forecast - safety - hospital.min_reserve_units)
        expiring = expiring_map.get(key, 0)
        classification = classify(shortage, surplus, stock, expiring, forecast)
        alert = ShortageAlert(
            hospital_id=hospital_id,
            blood_group=group,
            component=component,
            classification=classification,
            usable_units=stock,
            forecasted_demand=round(forecast, 2),
            safety_stock=round(safety, 2),
            expected_incoming=expected_in,
            potential_shortage=round(shortage, 2),
            surplus_units=round(surplus, 2),
            expiring_soon_units=expiring,
            forecast_period_days=forecast_period_days,
        )
        db.add(alert)
        created.append(alert)
    db.flush()
    return created
