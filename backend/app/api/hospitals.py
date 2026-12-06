from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models import Hospital, ShortageAlert, User
from app.schemas import HospitalOut, HospitalSummary
from app.services.inventory import current_usable_map

router = APIRouter(prefix="/api/hospitals", tags=["hospitals"])


def _summaries(db: Session, q: str | None = None, city: str | None = None) -> list[HospitalSummary]:
    query = db.query(Hospital).filter(Hospital.is_active.is_(True))
    if q:
        like = f"%{q}%"
        query = query.filter(Hospital.name.ilike(like) | Hospital.address.ilike(like))
    if city:
        query = query.filter(Hospital.city.ilike(f"%{city}%"))
    hospitals = query.order_by(Hospital.name.asc()).all()
    usable = current_usable_map(db)
    alerts = db.query(ShortageAlert).all()
    shortage_ids = {a.hospital_id for a in alerts if a.potential_shortage > 0}
    surplus_ids = {a.hospital_id for a in alerts if a.surplus_units > 0 and a.potential_shortage <= 0}
    payload = []
    for hospital in hospitals:
        total = sum(v for (hid, _, _), v in usable.items() if hid == hospital.id)
        status = "adequate"
        if hospital.id in shortage_ids:
            status = "shortage"
        elif hospital.id in surplus_ids:
            status = "surplus"
        payload.append(
            HospitalSummary(
                **HospitalOut.model_validate(hospital).model_dump(),
                total_units=total,
                shortage_count=sum(1 for a in alerts if a.hospital_id == hospital.id and a.potential_shortage > 0),
                surplus_count=sum(1 for a in alerts if a.hospital_id == hospital.id and a.surplus_units > 0),
                status=status,
            )
        )
    return payload


@router.get("", response_model=list[HospitalSummary])
def list_hospitals(
    q: str | None = None,
    city: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return _summaries(db, q, city)


@router.get("/{hospital_id}", response_model=HospitalSummary)
def get_hospital(hospital_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    match = next((h for h in _summaries(db) if h.id == hospital_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return match
