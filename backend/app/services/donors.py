from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import (
    DONATION_COOLDOWN_DAYS,
    BloodComponent,
    DonorMatchStatus,
    UserRole,
    compatible_recipient_groups,
)
from app.models import BloodRequest, DonationRecord, Donor, DonorMatch, Hospital, User
from app.services.geo import haversine_km
from app.services.inventory import notify, receive_stock

URGENCY_WEIGHTS = {
    "critical": 40.0,
    "urgent": 20.0,
    "routine": 5.0,
}


def donor_eligibility(donor: Donor, today: date | None = None) -> tuple[bool, int]:
    today = today or date.today()
    if not donor.last_donation_date:
        return True, 0
    elapsed = (today - donor.last_donation_date).days
    if elapsed >= DONATION_COOLDOWN_DAYS:
        return True, 0
    return False, DONATION_COOLDOWN_DAYS - elapsed


def serialize_donor(db: Session, donor: Donor) -> dict:
    user = db.get(User, donor.user_id)
    eligible, wait_days = donor_eligibility(donor)
    return {
        "id": donor.id,
        "user_id": donor.user_id,
        "full_name": user.full_name if user else f"Donor #{donor.id}",
        "email": user.email if user else "",
        "blood_group": donor.blood_group,
        "city": donor.city,
        "address": donor.address,
        "phone": donor.phone,
        "latitude": donor.latitude,
        "longitude": donor.longitude,
        "is_available": donor.is_available,
        "is_eligible": eligible,
        "days_until_eligible": wait_days,
        "last_donation_date": donor.last_donation_date,
        "total_donations": donor.total_donations,
        "is_sample": donor.is_sample,
    }


def serialize_match(db: Session, match: DonorMatch) -> dict:
    donor = db.get(Donor, match.donor_id)
    donor_user = db.get(User, donor.user_id) if donor else None
    hospital = db.get(Hospital, match.hospital_id)
    req = db.get(BloodRequest, match.request_id)
    return {
        "id": match.id,
        "request_id": match.request_id,
        "donor_id": match.donor_id,
        "donor_name": donor_user.full_name if donor_user else f"Donor #{match.donor_id}",
        "donor_blood_group": donor.blood_group if donor else match.blood_group,
        "donor_city": donor.city if donor else "",
        "donor_phone": donor.phone if donor else "",
        "hospital_id": match.hospital_id,
        "hospital_name": hospital.name if hospital else f"Hospital #{match.hospital_id}",
        "hospital_city": hospital.city if hospital else "",
        "blood_group": match.blood_group,
        "component": match.component,
        "urgency": req.urgency if req else "urgent",
        "units_requested": req.units_requested if req else 1,
        "distance_km": round(match.distance_km, 2),
        "match_score": round(match.match_score, 2),
        "status": match.status,
        "responded_at": match.responded_at,
        "created_at": match.created_at,
    }


def match_donors_for_request(db: Session, req: BloodRequest, limit: int = 5) -> list[DonorMatch]:
    hospital = db.get(Hospital, req.requesting_hospital_id)
    if not hospital:
        return []
    existing_donor_ids = {
        m.donor_id for m in db.query(DonorMatch).filter(DonorMatch.request_id == req.id).all()
    }
    donors = db.query(Donor).filter(Donor.is_available.is_(True)).all()
    scored: list[tuple[float, float, Donor]] = []
    for donor in donors:
        if donor.id in existing_donor_ids:
            continue
        eligible, _ = donor_eligibility(donor)
        if not eligible:
            continue
        if req.blood_group not in compatible_recipient_groups(donor.blood_group, req.component):
            continue
        dist = haversine_km(donor.latitude, donor.longitude, hospital.latitude, hospital.longitude)
        exact_bonus = 30.0 if donor.blood_group == req.blood_group else 10.0
        urgency_bonus = URGENCY_WEIGHTS.get(req.urgency, 10.0)
        proximity_bonus = max(0.0, 30.0 - dist)
        score = exact_bonus + urgency_bonus + proximity_bonus
        scored.append((score, -dist, donor))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    created: list[DonorMatch] = []
    for score, neg_dist, donor in scored[:limit]:
        dist = -neg_dist
        match = DonorMatch(
            request_id=req.id,
            donor_id=donor.id,
            hospital_id=req.requesting_hospital_id,
            blood_group=req.blood_group,
            component=req.component,
            distance_km=round(dist, 2),
            match_score=round(score, 2),
            status=DonorMatchStatus.NOTIFIED,
        )
        db.add(match)
        db.flush()
        notify(
            db,
            f"Urgent {req.blood_group} requirement nearby",
            f"An {req.urgency} request for {req.units_requested} units of {req.blood_group} {req.component} is active at {hospital.name} ({dist:.1f} km away).",
            hospital_id=None,
            user_id=donor.user_id,
        )
        created.append(match)
    if created:
        notify(
            db,
            "Matching donors alerted",
            f"{len(created)} eligible donor(s) matched and notified for Request #{req.id} ({req.blood_group} {req.component}).",
            hospital_id=req.requesting_hospital_id,
        )
    return created


def respond_to_match(db: Session, match_id: int, donor: Donor, decision: str) -> DonorMatch:
    match = db.get(DonorMatch, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Donor match not found")
    if match.donor_id != donor.id:
        raise HTTPException(status_code=403, detail="Not allowed to respond to another donor's request")
    if match.status not in {DonorMatchStatus.NOTIFIED, DonorMatchStatus.ACCEPTED, DonorMatchStatus.DECLINED}:
        raise HTTPException(status_code=400, detail=f"Match is already {match.status}")
    match.status = decision
    match.responded_at = datetime.now(timezone.utc)
    donor_user = db.get(User, donor.user_id)
    donor_name = donor_user.full_name if donor_user else f"Donor #{donor.id}"
    notify(
        db,
        f"Donor {decision} request",
        f"{donor_name} ({donor.blood_group}) {decision} Request #{match.request_id}.",
        hospital_id=match.hospital_id,
    )
    db.flush()
    return match


def complete_donor_match(db: Session, match_id: int, user: User) -> DonorMatch:
    match = db.get(DonorMatch, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Donor match not found")
    if match.status != DonorMatchStatus.ACCEPTED:
        raise HTTPException(status_code=400, detail="Donor must accept the request before recording donation")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id != match.hospital_id:
        raise HTTPException(status_code=403, detail="Only the requesting facility or central admin can complete this donation")
    donor = db.get(Donor, match.donor_id)
    if not donor:
        raise HTTPException(status_code=404, detail="Donor not found")

    today = date.today()
    match.status = DonorMatchStatus.COMPLETED
    donor.last_donation_date = today
    donor.total_donations += 1

    record = DonationRecord(
        donor_id=donor.id,
        hospital_id=match.hospital_id,
        request_id=match.request_id,
        blood_group=donor.blood_group,
        component=match.component,
        units=1,
        donation_date=today,
        notes=f"Matched donation for Request #{match.request_id}",
    )
    db.add(record)
    receive_stock(
        db,
        hospital_id=match.hospital_id,
        blood_group=donor.blood_group,
        component=BloodComponent(match.component).value,
        units=1,
        collection_date=today,
        expiry_date=None,
        user=user,
        notes=f"Donor fulfillment (Donor #{donor.id}) for Request #{match.request_id}",
    )
    notify(
        db,
        "Donation recorded",
        f"Thank you! Your donation for Request #{match.request_id} has been recorded.",
        hospital_id=None,
        user_id=donor.user_id,
    )
    db.flush()
    return match
