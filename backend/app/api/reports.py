import csv
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models import (
    BloodTransfer,
    ForecastResult,
    HistoricalDemand,
    Hospital,
    InventoryBatch,
    InventoryTransaction,
    OptimizationResult,
    ShortageAlert,
    User,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _csv(filename: str, headers: list[str], rows: list[list]) -> StreamingResponse:
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows(rows)
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/{report_type}")
def report(
    report_type: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    names = {h.id: h.name for h in db.query(Hospital).all()}
    if report_type == "daily-consumption":
        rows = [
            [r.created_at.date(), names.get(r.hospital_id), r.blood_group, r.component, r.units]
            for r in db.query(InventoryTransaction).filter(InventoryTransaction.transaction_type == "issue").all()
        ]
        return _csv("daily_consumption.csv", ["date", "hospital", "blood_group", "component", "units"], rows)
    if report_type == "weekly-demand":
        rows = [[r.demand_date, names.get(r.hospital_id), r.blood_group, r.component, r.units] for r in db.query(HistoricalDemand).all()]
        return _csv("weekly_demand.csv", ["date", "hospital", "blood_group", "component", "units"], rows)
    if report_type == "monthly-demand":
        rows = [[r.demand_date.strftime("%Y-%m"), names.get(r.hospital_id), r.blood_group, r.component, r.units] for r in db.query(HistoricalDemand).all()]
        return _csv("monthly_demand.csv", ["month", "hospital", "blood_group", "component", "units"], rows)
    if report_type == "group-inventory":
        rows = [[b.blood_group, b.component, names.get(b.hospital_id), b.units, b.status] for b in db.query(InventoryBatch).all()]
        return _csv("group_inventory.csv", ["blood_group", "component", "hospital", "units", "status"], rows)
    if report_type == "component-inventory":
        rows = [[b.component, b.blood_group, names.get(b.hospital_id), b.units] for b in db.query(InventoryBatch).all()]
        return _csv("component_inventory.csv", ["component", "blood_group", "hospital", "units"], rows)
    if report_type == "hospital-stock":
        rows = [[names.get(b.hospital_id), b.blood_group, b.component, b.units, b.expiry_date] for b in db.query(InventoryBatch).all()]
        return _csv("hospital_stock.csv", ["hospital", "blood_group", "component", "units", "expiry"], rows)
    if report_type == "predicted-vs-actual":
        hist = {(r.hospital_id, r.demand_date, r.blood_group, r.component): r.units for r in db.query(HistoricalDemand).all()}
        rows = []
        for f in db.query(ForecastResult).all():
            actual = hist.get((f.hospital_id, f.forecast_date, f.blood_group, f.component), "")
            rows.append([f.forecast_date, names.get(f.hospital_id), f.blood_group, f.component, actual, f.predicted_units])
        return _csv("predicted_vs_actual.csv", ["date", "hospital", "blood_group", "component", "actual", "predicted"], rows)
    if report_type == "shortage-incidents":
        rows = [
            [names.get(a.hospital_id), a.blood_group, a.component, a.classification, a.potential_shortage]
            for a in db.query(ShortageAlert).all()
        ]
        return _csv("shortage_incidents.csv", ["hospital", "blood_group", "component", "class", "shortage"], rows)
    if report_type == "expired-discarded":
        rows = [
            [r.created_at, names.get(r.hospital_id), r.transaction_type, r.blood_group, r.component, r.units]
            for r in db.query(InventoryTransaction).filter(InventoryTransaction.transaction_type.in_(["expire", "discard"])).all()
        ]
        return _csv("expired_discarded.csv", ["when", "hospital", "type", "blood_group", "component", "units"], rows)
    if report_type == "transfer-history":
        rows = [
            [t.created_at, names.get(t.source_hospital_id), names.get(t.destination_hospital_id), t.blood_group, t.component, t.units, t.status]
            for t in db.query(BloodTransfer).all()
        ]
        return _csv("transfer_history.csv", ["created", "source", "destination", "blood_group", "component", "units", "status"], rows)
    if report_type == "optimization-results":
        rows = [
            [r.id, names.get(r.source_hospital_id), names.get(r.destination_hospital_id), r.blood_group, r.component, r.recommended_units, r.status, r.reason]
            for r in db.query(OptimizationResult).all()
        ]
        return _csv("optimization_results.csv", ["id", "source", "destination", "blood_group", "component", "units", "status", "reason"], rows)
    raise HTTPException(status_code=404, detail="Unknown report type")
