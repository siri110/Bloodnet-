import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.constants import RequestStatus, UserRole
from app.core.deps import get_current_user, require_roles
from app.core.ws import manager
from app.database.session import get_db
from app.models import BloodRequest, BloodTransfer, Hospital, OptimizationResult, OptimizationRun, User
from app.schemas import OptimizationRunOut, OptimizationRow
from app.services.inventory import notify, reserve_compatible_stock
from app.services.optimization import run_optimization

router = APIRouter(prefix="/api/optimization", tags=["optimization"])


def _serialize(db: Session, run: OptimizationRun) -> OptimizationRunOut:
    names = {h.id: h.name for h in db.query(Hospital).all()}
    results = (
        db.query(OptimizationResult).filter(OptimizationResult.run_id == run.id).all()
        if run.id
        else run.results
    )
    return OptimizationRunOut(
        id=run.id,
        objective_value=run.objective_value,
        weights=json.loads(run.weights_json),
        created_at=run.created_at,
        results=[
            OptimizationRow(
                id=r.id,
                source_hospital=names.get(r.source_hospital_id, str(r.source_hospital_id)),
                destination_hospital=names.get(r.destination_hospital_id, str(r.destination_hospital_id)),
                blood_group=r.blood_group,
                component=r.component,
                recommended_units=r.recommended_units,
                reason=r.reason,
                distance_km=r.distance_km,
                status=r.status,
            )
            for r in results
        ],
    )


@router.post("/run", response_model=OptimizationRunOut)
def run(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN))):
    run = run_optimization(db, user.id)
    db.commit()
    db.refresh(run)
    return _serialize(db, run)


@router.get("/latest", response_model=OptimizationRunOut | None)
def latest(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    run = db.query(OptimizationRun).order_by(OptimizationRun.id.desc()).first()
    if not run:
        return None
    return _serialize(db, run)


@router.post("/{result_id}/approve")
async def approve_result(
    result_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN)),
):
    row = db.get(OptimizationResult, result_id)
    if not row:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if row.status != "pending":
        raise HTTPException(status_code=400, detail=f"Recommendation is already {row.status}")

    req = BloodRequest(
        requesting_hospital_id=row.destination_hospital_id,
        suggested_source_hospital_id=row.source_hospital_id,
        assigned_source_hospital_id=row.source_hospital_id,
        blood_group=row.blood_group,
        component=row.component,
        units_requested=row.recommended_units,
        urgency="urgent",
        status=RequestStatus.APPROVED,
        notes=f"Created from optimization recommendation #{row.id}",
        created_by=user.id,
    )
    db.add(req)
    db.flush()

    reserved_group, codes = reserve_compatible_stock(
        db,
        hospital_id=row.source_hospital_id,
        needed_group=row.blood_group,
        component=row.component,
        units=row.recommended_units,
        user=user,
        request_id=req.id,
        notes=f"Reserved for optimization transfer #{row.id}",
    )
    transfer = BloodTransfer(
        request_id=req.id,
        optimization_result_id=row.id,
        source_hospital_id=row.source_hospital_id,
        destination_hospital_id=row.destination_hospital_id,
        blood_group=reserved_group,
        component=row.component,
        units=row.recommended_units,
        batch_codes=",".join(codes),
        status=RequestStatus.APPROVED,
    )
    db.add(transfer)
    row.status = "approved"
    notify(
        db,
        "Optimization transfer approved",
        f"Transfer #{req.id} of {row.recommended_units} units ({reserved_group} {row.component}) approved and reserved for dispatch.",
        row.destination_hospital_id,
    )
    notify(
        db,
        "Outbound transfer reserved",
        f"Reserved {row.recommended_units} units ({reserved_group} {row.component}) for transfer #{req.id}.",
        row.source_hospital_id,
    )
    db.commit()
    await manager.broadcast({"type": "request", "action": "approved", "id": req.id})
    return {
        "ok": True,
        "request_id": req.id,
        "note": "Stock reserved at source and transfer request created. Inventory updates when dispatched and received.",
    }


@router.post("/{result_id}/reject")
def reject_result(
    result_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.CENTRAL_ADMIN)),
):
    row = db.get(OptimizationResult, result_id)
    if not row:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if row.status != "pending":
        raise HTTPException(status_code=400, detail=f"Recommendation is already {row.status}")
    row.status = "rejected"
    db.commit()
    return {"ok": True}
