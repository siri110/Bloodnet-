from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.constants import RequestStatus, UserRole
from app.core.deps import get_current_user, require_roles
from app.core.ws import manager
from app.database.session import get_db
from app.models import BloodRequest, DonationRecord, Donor, DonorMatch, Hospital, User
from app.schemas import (
    DonationRecordOut,
    DonorMatchOut,
    DonorOut,
    DonorRespondIn,
    DonorUpdateIn,
)
from app.services.donors import (
    complete_donor_match,
    match_donors_for_request,
    respond_to_match,
    serialize_donor,
    serialize_match,
)

router = APIRouter(prefix="/api/donors", tags=["donors"])


def _get_donor_for_user(db: Session, user: User) -> Donor:
    donor = db.query(Donor).filter(Donor.user_id == user.id).first()
    if not donor:
        raise HTTPException(status_code=404, detail="Donor profile not found for this user")
    return donor


@router.get("", response_model=list[DonorOut])
def list_donors(
    blood_group: str | None = None,
    city: str | None = None,
    available_only: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN, UserRole.READ_ONLY)),
):
    query = db.query(Donor)
    if blood_group:
        query = query.filter(Donor.blood_group == blood_group)
    if city:
        query = query.filter(Donor.city.ilike(f"%{city}%"))
    if available_only:
        query = query.filter(Donor.is_available.is_(True))
    donors = query.order_by(Donor.id.asc()).all()
    return [DonorOut(**serialize_donor(db, d)) for d in donors]


@router.get("/me", response_model=DonorOut)
def my_profile(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.DONOR))):
    donor = _get_donor_for_user(db, user)
    return DonorOut(**serialize_donor(db, donor))


@router.patch("/me", response_model=DonorOut)
def update_my_profile(
    payload: DonorUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.DONOR)),
):
    donor = _get_donor_for_user(db, user)
    for field in ("blood_group", "city", "address", "phone", "latitude", "longitude", "is_available"):
        value = getattr(payload, field)
        if value is not None:
            setattr(donor, field, value)
    db.commit()
    db.refresh(donor)
    return DonorOut(**serialize_donor(db, donor))


@router.get("/me/donations", response_model=list[DonationRecordOut])
def my_donations(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.DONOR))):
    donor = _get_donor_for_user(db, user)
    hospitals = {h.id: h.name for h in db.query(Hospital).all()}
    rows = (
        db.query(DonationRecord)
        .filter(DonationRecord.donor_id == donor.id)
        .order_by(DonationRecord.donation_date.desc(), DonationRecord.id.desc())
        .all()
    )
    return [
        DonationRecordOut(
            id=r.id,
            donor_id=r.donor_id,
            hospital_id=r.hospital_id,
            hospital_name=hospitals.get(r.hospital_id),
            request_id=r.request_id,
            blood_group=r.blood_group,
            component=r.component,
            units=r.units,
            donation_date=r.donation_date,
            notes=r.notes,
        )
        for r in rows
    ]


@router.get("/me/matches", response_model=list[DonorMatchOut])
def my_matches(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.DONOR))):
    donor = _get_donor_for_user(db, user)
    rows = (
        db.query(DonorMatch)
        .filter(DonorMatch.donor_id == donor.id)
        .order_by(DonorMatch.created_at.desc(), DonorMatch.id.desc())
        .all()
    )
    return [DonorMatchOut(**serialize_match(db, m)) for m in rows]


@router.post("/matches/{match_id}/respond", response_model=DonorMatchOut)
async def respond(
    match_id: int,
    payload: DonorRespondIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.DONOR)),
):
    donor = _get_donor_for_user(db, user)
    match = respond_to_match(db, match_id, donor, payload.decision)
    db.commit()
    db.refresh(match)
    await manager.broadcast({"type": "donor_match", "action": payload.decision, "id": match.id})
    return DonorMatchOut(**serialize_match(db, match))


@router.post("/matches/{match_id}/complete", response_model=DonorMatchOut)
async def complete(
    match_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    match = complete_donor_match(db, match_id, user)
    db.commit()
    db.refresh(match)
    await manager.broadcast({"type": "inventory", "action": "donor_fulfilled", "id": match.id})
    return DonorMatchOut(**serialize_match(db, match))


@router.post("/match-request/{request_id}", response_model=list[DonorMatchOut])
async def trigger_donor_match(
    request_id: int,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    req = db.get(BloodRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    if req.status in {RequestStatus.COMPLETED, RequestStatus.REJECTED}:
        raise HTTPException(status_code=400, detail=f"Cannot match donors for a {req.status} request")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id != req.requesting_hospital_id:
        raise HTTPException(status_code=403, detail="Only the requesting facility or central admin can trigger donor matching")
    match_donors_for_request(db, req, limit=limit)
    db.commit()
    rows = db.query(DonorMatch).filter(DonorMatch.request_id == request_id).order_by(DonorMatch.match_score.desc()).all()
    await manager.broadcast({"type": "donor_match", "action": "matched", "request_id": request_id})
    return [DonorMatchOut(**serialize_match(db, m)) for m in rows]


@router.get("/request/{request_id}/matches", response_model=list[DonorMatchOut])
def request_matches(
    request_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = db.query(DonorMatch).filter(DonorMatch.request_id == request_id).order_by(DonorMatch.match_score.desc()).all()
    return [DonorMatchOut(**serialize_match(db, m)) for m in rows]
