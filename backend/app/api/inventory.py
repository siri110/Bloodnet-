from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.constants import TransactionType, UserRole
from app.core.deps import get_current_user, require_roles, scoped_hospital_id
from app.core.ws import manager
from app.database.session import get_db
from app.models import Hospital, InventoryBatch, InventoryTransaction, User
from app.schemas import BatchOut, ExpireDiscardIn, IssueStockIn, ReceiveStockIn, TransactionOut
from app.services.inventory import (
    expire_overdue_batches,
    issue_stock,
    receive_stock,
    record_expire_or_discard,
    serialize_batch,
)

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


def _hospital_name(db: Session, hospital_id: int) -> str | None:
    hospital = db.get(Hospital, hospital_id)
    return hospital.name if hospital else None


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    hospital_id: int | None = None,
    blood_group: str | None = None,
    component: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    expire_overdue_batches(db)
    scoped = scoped_hospital_id(hospital_id, user)
    query = db.query(InventoryBatch)
    if scoped:
        query = query.filter(InventoryBatch.hospital_id == scoped)
    elif user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN}:
        query = query.filter(InventoryBatch.hospital_id == user.hospital_id)
    if blood_group:
        query = query.filter(InventoryBatch.blood_group == blood_group)
    if component:
        query = query.filter(InventoryBatch.component == component)
    rows = query.order_by(InventoryBatch.expiry_date.asc()).all()
    return [BatchOut(**serialize_batch(b, _hospital_name(db, b.hospital_id))) for b in rows]


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(
    hospital_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped = scoped_hospital_id(hospital_id, user)
    query = db.query(InventoryTransaction)
    if scoped:
        query = query.filter(InventoryTransaction.hospital_id == scoped)
    rows = query.order_by(InventoryTransaction.created_at.desc()).limit(300).all()
    return [
        TransactionOut(
            id=r.id,
            hospital_id=r.hospital_id,
            hospital_name=_hospital_name(db, r.hospital_id),
            transaction_type=r.transaction_type,
            blood_group=r.blood_group,
            component=r.component,
            units=r.units,
            notes=r.notes,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/receive", response_model=BatchOut)
async def receive(
    payload: ReceiveStockIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    hospital_id = scoped_hospital_id(payload.hospital_id, user)
    if not hospital_id:
        raise HTTPException(status_code=400, detail="hospital_id is required")
    batch = receive_stock(
        db,
        hospital_id=hospital_id,
        blood_group=payload.blood_group,
        component=payload.component,
        units=payload.units,
        collection_date=payload.collection_date,
        expiry_date=payload.expiry_date,
        user=user,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(batch)
    await manager.broadcast({"type": "inventory", "action": "receive", "hospital_id": hospital_id})
    return BatchOut(**serialize_batch(batch, _hospital_name(db, hospital_id)))


@router.post("/issue")
async def issue(
    payload: IssueStockIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    hospital_id = scoped_hospital_id(payload.hospital_id, user)
    if not hospital_id:
        raise HTTPException(status_code=400, detail="hospital_id is required")
    try:
        issue_stock(
            db,
            hospital_id=hospital_id,
            blood_group=payload.blood_group,
            component=payload.component,
            units=payload.units,
            user=user,
            notes=payload.notes,
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    await manager.broadcast({"type": "inventory", "action": "issue", "hospital_id": hospital_id})
    return {"ok": True, "principle": "FEFO"}


@router.post("/expire")
async def expire(
    payload: ExpireDiscardIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    hospital_id = scoped_hospital_id(payload.hospital_id, user)
    if not hospital_id:
        raise HTTPException(status_code=400, detail="hospital_id is required")
    record_expire_or_discard(
        db,
        hospital_id=hospital_id,
        batch_id=payload.batch_id,
        units=payload.units,
        user=user,
        kind=TransactionType.EXPIRE,
        notes=payload.notes,
    )
    db.commit()
    await manager.broadcast({"type": "inventory", "action": "expire", "hospital_id": hospital_id})
    return {"ok": True}


@router.post("/discard")
async def discard(
    payload: ExpireDiscardIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    hospital_id = scoped_hospital_id(payload.hospital_id, user)
    if not hospital_id:
        raise HTTPException(status_code=400, detail="hospital_id is required")
    record_expire_or_discard(
        db,
        hospital_id=hospital_id,
        batch_id=payload.batch_id,
        units=payload.units,
        user=user,
        kind=TransactionType.DISCARD,
        notes=payload.notes,
    )
    db.commit()
    await manager.broadcast({"type": "inventory", "action": "discard", "hospital_id": hospital_id})
    return {"ok": True}
