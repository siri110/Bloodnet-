from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.deps import get_current_user, require_roles, scoped_hospital_id
from app.core.ws import manager
from app.database.session import get_db
from app.models import BloodTransfer, Hospital, User
from app.schemas import TransferOut
from app.services import requests as request_service

router = APIRouter(prefix="/api/transfers", tags=["transfers"])


def _serialize(names: dict[int, str], t: BloodTransfer) -> TransferOut:
    return TransferOut(
        id=t.id,
        request_id=t.request_id,
        optimization_result_id=t.optimization_result_id,
        source_hospital_id=t.source_hospital_id,
        source_hospital_name=names.get(t.source_hospital_id, f"Facility #{t.source_hospital_id}"),
        destination_hospital_id=t.destination_hospital_id,
        destination_hospital_name=names.get(t.destination_hospital_id, f"Facility #{t.destination_hospital_id}"),
        blood_group=t.blood_group,
        component=t.component,
        units=t.units,
        batch_codes=t.batch_codes,
        status=t.status,
        created_at=t.created_at,
        dispatched_at=t.dispatched_at,
        received_at=t.received_at,
    )


@router.get("", response_model=list[TransferOut])
def list_transfers(
    hospital_id: int | None = None,
    direction: str = Query("all", pattern="^(all|incoming|outgoing)$"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped = scoped_hospital_id(hospital_id, user)
    query = db.query(BloodTransfer)
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN}:
        if direction == "incoming":
            query = query.filter(BloodTransfer.destination_hospital_id == user.hospital_id)
        elif direction == "outgoing":
            query = query.filter(BloodTransfer.source_hospital_id == user.hospital_id)
        else:
            query = query.filter(
                (BloodTransfer.source_hospital_id == user.hospital_id)
                | (BloodTransfer.destination_hospital_id == user.hospital_id)
            )
    elif scoped:
        if direction == "incoming":
            query = query.filter(BloodTransfer.destination_hospital_id == scoped)
        elif direction == "outgoing":
            query = query.filter(BloodTransfer.source_hospital_id == scoped)
        else:
            query = query.filter(
                (BloodTransfer.source_hospital_id == scoped)
                | (BloodTransfer.destination_hospital_id == scoped)
            )
    rows = query.order_by(BloodTransfer.created_at.desc(), BloodTransfer.id.desc()).all()
    names = {h.id: h.name for h in db.query(Hospital).all()}
    return [_serialize(names, r) for r in rows]


@router.post("/{transfer_id}/dispatch", response_model=TransferOut)
async def dispatch_transfer(
    transfer_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    transfer = db.get(BloodTransfer, transfer_id)
    if not transfer or not transfer.request_id:
        raise HTTPException(status_code=404, detail="Transfer not found")
    request_service.dispatch_request(db, transfer.request_id, user)
    db.commit()
    db.refresh(transfer)
    names = {h.id: h.name for h in db.query(Hospital).all()}
    await manager.broadcast({"type": "inventory", "action": "dispatch", "id": transfer.id})
    return _serialize(names, transfer)


@router.post("/{transfer_id}/receive", response_model=TransferOut)
async def receive_transfer(
    transfer_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    transfer = db.get(BloodTransfer, transfer_id)
    if not transfer or not transfer.request_id:
        raise HTTPException(status_code=404, detail="Transfer not found")
    request_service.receive_request(db, transfer.request_id, user)
    db.commit()
    db.refresh(transfer)
    names = {h.id: h.name for h in db.query(Hospital).all()}
    await manager.broadcast({"type": "inventory", "action": "receive_transfer", "id": transfer.id})
    return _serialize(names, transfer)
