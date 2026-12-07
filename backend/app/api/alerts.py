from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, scoped_hospital_id
from app.database.session import get_db
from app.models import Hospital, ShortageAlert, User
from app.schemas import AlertOut, LocationRiskOut
from app.services.alerts import emit_alert_notifications, location_risk_summary, refresh_alerts

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    hospital_id: int | None = None,
    classification: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped = scoped_hospital_id(hospital_id, user)
    query = db.query(ShortageAlert)
    if scoped:
        query = query.filter(ShortageAlert.hospital_id == scoped)
    if classification:
        query = query.filter(ShortageAlert.classification == classification)
    rows = query.order_by(ShortageAlert.potential_shortage.desc()).all()
    names = {h.id: h.name for h in db.query(Hospital).all()}
    return [
        AlertOut(
            id=r.id,
            hospital_id=r.hospital_id,
            hospital_name=names.get(r.hospital_id, ""),
            blood_group=r.blood_group,
            component=r.component,
            classification=r.classification,
            usable_units=r.usable_units,
            forecasted_demand=r.forecasted_demand,
            safety_stock=r.safety_stock,
            expected_incoming=r.expected_incoming,
            potential_shortage=r.potential_shortage,
            surplus_units=r.surplus_units,
            expiring_soon_units=r.expiring_soon_units,
            forecast_period_days=r.forecast_period_days,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/refresh", response_model=list[AlertOut])
def refresh(
    period: int = Query(7, ge=7, le=30),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    alerts = refresh_alerts(db, period)
    emit_alert_notifications(db, alerts)
    db.commit()
    return list_alerts(db=db, user=user)


@router.get("/location-risk", response_model=list[LocationRiskOut])
def location_risk(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return [LocationRiskOut(**row) for row in location_risk_summary(db)]
