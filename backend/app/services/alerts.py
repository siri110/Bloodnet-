from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.constants import EXPIRING_SOON_DAYS, BloodComponent, RequestStatus, StockClass
from app.models import BloodTransfer, ForecastResult, Hospital, InventoryBatch, Notification, ShortageAlert
from app.services.inventory import current_usable_map, expire_overdue_batches, is_expiring_soon, notify, usable_units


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


def emit_alert_notifications(db: Session, alerts: list[ShortageAlert]) -> int:
    """Create deduplicated notifications for predicted shortages and expiring surplus inventory."""
    hospitals = {h.id: h for h in db.query(Hospital).all()}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=12)
    recent = db.query(Notification).filter(Notification.created_at >= cutoff).all()
    existing_keys = {(n.hospital_id, n.title, n.message) for n in recent}
    sent = 0
    for alert in alerts:
        h = hospitals.get(alert.hospital_id)
        name = h.name if h else f"Facility #{alert.hospital_id}"
        if alert.classification in {StockClass.CRITICAL_SHORTAGE, StockClass.LOW_STOCK}:
            title = f"Predicted {alert.classification.replace('_', ' ')}: {alert.blood_group}"
            msg = (
                f"{name} faces a projected shortage of {alert.potential_shortage} units of "
                f"{alert.blood_group} {alert.component} over the next {alert.forecast_period_days} days."
            )
            if (alert.hospital_id, title, msg) not in existing_keys:
                notify(db, title, msg, hospital_id=alert.hospital_id)
                existing_keys.add((alert.hospital_id, title, msg))
                sent += 1
        if alert.expiring_soon_units > 0:
            title = f"Expiring inventory alert: {alert.blood_group}"
            msg = (
                f"{name} has {alert.expiring_soon_units} {alert.blood_group} {alert.component} "
                f"units approaching expiry (surplus {alert.surplus_units}). Consider FEFO redistribution."
            )
            if (None, title, msg) not in existing_keys:
                notify(db, title, msg, hospital_id=None)
                existing_keys.add((None, title, msg))
                sent += 1
    return sent


def location_risk_summary(db: Session) -> list[dict]:
    hospitals = {h.id: h for h in db.query(Hospital).filter(Hospital.is_active.is_(True)).all()}
    alerts = db.query(ShortageAlert).all()
    by_city: dict[str, dict] = {}
    group_demand_by_city: dict[str, dict[str, float]] = {}

    for h in hospitals.values():
        entry = by_city.setdefault(
            h.city,
            {
                "city": h.city,
                "facilities": 0,
                "usable_units": 0,
                "forecasted_demand": 0.0,
                "shortage_units": 0.0,
                "surplus_units": 0.0,
                "expiring_soon_units": 0,
                "top_demand_group": None,
                "risk_level": "low",
            },
        )
        entry["facilities"] += 1

    for a in alerts:
        h = hospitals.get(a.hospital_id)
        if not h:
            continue
        entry = by_city[h.city]
        entry["usable_units"] += int(a.usable_units)
        entry["forecasted_demand"] += float(a.forecasted_demand)
        entry["shortage_units"] += float(a.potential_shortage)
        entry["surplus_units"] += float(a.surplus_units)
        entry["expiring_soon_units"] += int(a.expiring_soon_units)
        gd = group_demand_by_city.setdefault(h.city, {})
        gd[a.blood_group] = gd.get(a.blood_group, 0.0) + float(a.forecasted_demand)

    result = []
    for city, entry in by_city.items():
        entry["forecasted_demand"] = round(entry["forecasted_demand"], 2)
        entry["shortage_units"] = round(entry["shortage_units"], 2)
        entry["surplus_units"] = round(entry["surplus_units"], 2)
        gd = group_demand_by_city.get(city, {})
        if gd:
            entry["top_demand_group"] = max(gd, key=lambda g: gd[g])
        if entry["shortage_units"] >= 10:
            entry["risk_level"] = "critical"
        elif entry["shortage_units"] > 0:
            entry["risk_level"] = "moderate"
        else:
            entry["risk_level"] = "low"
        result.append(entry)
    result.sort(key=lambda r: -r["shortage_units"])
    return result
