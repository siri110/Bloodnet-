from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.deps import get_current_user, require_roles, scoped_hospital_id
from app.core.ws import manager
from app.database.session import get_db
from app.models import BloodRequest, Hospital, User
from app.schemas import RequestActionIn, RequestIn, RequestOut
from app.services import requests as request_service

router = APIRouter(prefix="/api/requests", tags=["requests"])


def _out(db: Session, req: BloodRequest) -> RequestOut:
    names = {h.id: h.name for h in db.query(Hospital).all()}
    return RequestOut(
        id=req.id,
        requesting_hospital_id=req.requesting_hospital_id,
        requesting_hospital_name=names.get(req.requesting_hospital_id),
        assigned_source_hospital_id=req.assigned_source_hospital_id,
        assigned_source_hospital_name=names.get(req.assigned_source_hospital_id) if req.assigned_source_hospital_id else None,
        suggested_source_hospital_id=req.suggested_source_hospital_id,
        suggested_source_hospital_name=names.get(req.suggested_source_hospital_id) if req.suggested_source_hospital_id else None,
        blood_group=req.blood_group,
        component=req.component,
        units_requested=req.units_requested,
        urgency=req.urgency,
        status=req.status,
        notes=req.notes,
        created_at=req.created_at,
    )


@router.get("", response_model=list[RequestOut])
def list_requests(
    hospital_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped = scoped_hospital_id(hospital_id, user)
    query = db.query(BloodRequest)
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN}:
        query = query.filter(
            (BloodRequest.requesting_hospital_id == user.hospital_id)
            | (BloodRequest.assigned_source_hospital_id == user.hospital_id)
            | (BloodRequest.suggested_source_hospital_id == user.hospital_id)
        )
    elif scoped:
        query = query.filter(BloodRequest.requesting_hospital_id == scoped)
    rows = query.order_by(BloodRequest.created_at.desc()).all()
    return [_out(db, r) for r in rows]


@router.post("", response_model=RequestOut)
async def create_request(
    payload: RequestIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    hospital_id = scoped_hospital_id(payload.hospital_id, user)
    if not hospital_id:
        raise HTTPException(status_code=400, detail="hospital_id is required")
    req = request_service.create_request(db, user, hospital_id, payload)
    db.commit()
    db.refresh(req)
    await manager.broadcast({"type": "request", "action": "created", "id": req.id})
    return _out(db, req)


@router.post("/{request_id}/approve", response_model=RequestOut)
async def approve(
    request_id: int,
    payload: RequestActionIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    req = request_service.approve_request(db, request_id, user, payload.source_hospital_id)
    db.commit()
    db.refresh(req)
    await manager.broadcast({"type": "request", "action": "approved", "id": req.id})
    return _out(db, req)


@router.post("/{request_id}/reject", response_model=RequestOut)
async def reject(
    request_id: int,
    payload: RequestActionIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    req = request_service.reject_request(db, request_id, user, payload.notes)
    db.commit()
    db.refresh(req)
    await manager.broadcast({"type": "request", "action": "rejected", "id": req.id})
    return _out(db, req)


@router.post("/{request_id}/dispatch", response_model=RequestOut)
async def dispatch(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    req = request_service.dispatch_request(db, request_id, user)
    db.commit()
    db.refresh(req)
    await manager.broadcast({"type": "inventory", "action": "dispatch", "id": req.id})
    return _out(db, req)


@router.post("/{request_id}/receive", response_model=RequestOut)
async def receive(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    req = request_service.receive_request(db, request_id, user)
    db.commit()
    db.refresh(req)
    await manager.broadcast({"type": "inventory", "action": "receive_transfer", "id": req.id})
    return _out(db, req)
