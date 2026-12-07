from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import COMPONENT_LABELS, FacilityType, RequestStatus, TransactionType
from app.core.deps import get_current_user
from app.database.session import get_db
from app.models import (
    BloodRequest,
    BloodTransfer,
    Donor,
    ForecastResult,
    HistoricalDemand,
    Hospital,
    InventoryTransaction,
    ShortageAlert,
    User,
)
from app.schemas import DashboardOverview
from app.services.alerts import refresh_alerts
from app.services.inventory import current_usable_map, expire_overdue_batches, is_expiring_soon, last_update
from app.models import InventoryBatch
from app.services.inventory import usable_units

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=DashboardOverview)
def overview(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    expire_overdue_batches(db)
    alerts = refresh_alerts(db)
    db.commit()
    hospitals = db.query(Hospital).filter(Hospital.is_active.is_(True)).all()
    hospital_count = sum(1 for h in hospitals if h.facility_type == FacilityType.HOSPITAL)
    blood_bank_count = sum(1 for h in hospitals if h.facility_type == FacilityType.BLOOD_BANK)
    total_donors = db.query(Donor).count()
    active_donors = db.query(Donor).filter(Donor.is_available.is_(True)).count()
    usable = current_usable_map(db)
    total_units = sum(usable.values())
    shortage_hospitals = {a.hospital_id for a in alerts if a.potential_shortage > 0}
    surplus_hospitals = {a.hospital_id for a in alerts if a.surplus_units > 0 and a.potential_shortage <= 0}
    expiring = sum(usable_units(b) for b in db.query(InventoryBatch).all() if is_expiring_soon(b))
    pending = db.query(BloodRequest).filter(BloodRequest.status == "pending").count()
    emergency = (
        db.query(BloodRequest)
        .filter(
            BloodRequest.urgency.in_(["urgent", "critical"]),
            BloodRequest.status.in_([RequestStatus.PENDING, RequestStatus.APPROVED, RequestStatus.IN_TRANSIT]),
        )
        .count()
    )
    active_transfers = (
        db.query(BloodTransfer)
        .filter(BloodTransfer.status.in_([RequestStatus.APPROVED, RequestStatus.IN_TRANSIT]))
        .count()
    )

    group_totals = {}
    component_totals = {}
    hospital_totals = {h.id: {"hospital": h.name, "units": 0} for h in hospitals}
    for (hid, group, component), units in usable.items():
        group_totals[group] = group_totals.get(group, 0) + units
        component_totals[component] = component_totals.get(component, 0) + units
        if hid in hospital_totals:
            hospital_totals[hid]["units"] += units

    today = date.today()
    actual_vs = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        actual = (
            db.query(func.coalesce(func.sum(HistoricalDemand.units), 0))
            .filter(HistoricalDemand.demand_date == day)
            .scalar()
        )
        predicted = (
            db.query(func.coalesce(func.sum(ForecastResult.predicted_units), 0))
            .filter(ForecastResult.forecast_date == day, ForecastResult.horizon_days == 14)
            .scalar()
        )
        actual_vs.append({"date": str(day), "actual": int(actual or 0), "predicted": float(predicted or 0)})

    monthly = []
    for i in range(5, -1, -1):
        month_start = (today.replace(day=1) - timedelta(days=30 * i)).replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1)
        consumed = (
            db.query(func.coalesce(func.sum(InventoryTransaction.units), 0))
            .filter(
                InventoryTransaction.transaction_type == TransactionType.ISSUE,
                InventoryTransaction.created_at >= month_start,
                InventoryTransaction.created_at < month_end,
            )
            .scalar()
        )
        monthly.append({"month": month_start.strftime("%b %Y"), "units": int(consumed or 0)})

    wastage = []
    for i in range(5, -1, -1):
        month_start = (today.replace(day=1) - timedelta(days=30 * i)).replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1)
        expired = (
            db.query(func.coalesce(func.sum(InventoryTransaction.units), 0))
            .filter(
                InventoryTransaction.transaction_type.in_([TransactionType.EXPIRE, TransactionType.DISCARD]),
                InventoryTransaction.created_at >= month_start,
                InventoryTransaction.created_at < month_end,
            )
            .scalar()
        )
        wastage.append({"month": month_start.strftime("%b %Y"), "units": int(expired or 0)})

    live = []
    for batch in (
        db.query(InventoryBatch)
        .filter(InventoryBatch.status == "available")
        .order_by(InventoryBatch.updated_at.desc())
        .limit(40)
        .all()
    ):
        hospital = db.get(Hospital, batch.hospital_id)
        alert = next(
            (
                a
                for a in alerts
                if a.hospital_id == batch.hospital_id
                and a.blood_group == batch.blood_group
                and a.component == batch.component
            ),
            None,
        )
        live.append(
            {
                "hospital": hospital.name if hospital else f"Hospital {batch.hospital_id}",
                "location": hospital.city if hospital else "",
                "blood_group": batch.blood_group,
                "component": batch.component,
                "available_units": usable_units(batch),
                "status": alert.classification if alert else "adequate",
                "last_updated": batch.updated_at.isoformat() if batch.updated_at else None,
            }
        )

    return DashboardOverview(
        is_sample=True,
        total_hospitals=hospital_count,
        total_blood_banks=blood_bank_count,
        total_donors=total_donors,
        active_donors=active_donors,
        total_available_units=total_units,
        hospitals_facing_shortages=len(shortage_hospitals),
        hospitals_with_surplus=len(surplus_hospitals),
        units_expiring_soon=expiring,
        pending_requests=pending,
        emergency_requests=emergency,
        active_transfers=active_transfers,
        last_inventory_update=last_update(db),
        group_distribution=[{"name": k, "units": v} for k, v in sorted(group_totals.items())],
        component_distribution=[
            {"name": COMPONENT_LABELS.get(k, k), "units": v} for k, v in component_totals.items()
        ],
        hospital_comparison=list(hospital_totals.values()),
        actual_vs_predicted=actual_vs,
        monthly_consumption=monthly,
        wastage_trends=wastage,
        live_status=live,
    )
