from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import (
    SHELF_LIFE_DAYS,
    BloodComponent,
    BloodGroup,
    FacilityType,
    RequestStatus,
    TransactionType,
    UserRole,
    compatible_recipient_groups,
)
from app.models import BloodRequest, BloodTransfer, Hospital, InventoryBatch, User
from app.services.geo import haversine_km
from app.services.inventory import (
    available_units,
    consume_reservations,
    is_expiring_soon,
    log_tx,
    notify,
    receive_stock,
    release_reservations,
    reserve_compatible_stock,
    usable_units,
)


def _facility_expiring_units(db: Session, hospital_id: int, blood_group: str, component: str) -> int:
    batches = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.hospital_id == hospital_id,
            InventoryBatch.blood_group == blood_group,
            InventoryBatch.component == component,
            InventoryBatch.status == "available",
        )
        .all()
    )
    return sum(usable_units(b) for b in batches if is_expiring_soon(b))


def _best_source_with_qty(db: Session, dest_hospital_id: int, blood_group: str, component: str, units: int) -> tuple[int | None, int]:
    dest = db.get(Hospital, dest_hospital_id)
    hospitals = db.query(Hospital).filter(Hospital.is_active.is_(True), Hospital.id != dest_hospital_id).all()
    best_id: int | None = None
    best_qty = 0
    best_score = (-1, -1, -1, -1.0)
    for hospital in hospitals:
        dist = haversine_km(
            hospital.latitude,
            hospital.longitude,
            dest.latitude if dest else None,
            dest.longitude if dest else None,
        )
        is_bank = 1 if hospital.facility_type == FacilityType.BLOOD_BANK else 0
        for donor_group, recipients in _candidate_groups(blood_group, component):
            if blood_group not in recipients:
                continue
            qty = available_units(db, hospital.id, donor_group, component)
            transferable = max(qty - hospital.min_reserve_units, 0)
            if transferable <= 0:
                continue
            exact = 1 if donor_group == blood_group else 0
            enough = 1 if transferable >= units else 0
            expiring = 1 if _facility_expiring_units(db, hospital.id, donor_group, component) > 0 else 0
            score = (enough, exact, expiring + is_bank, transferable - 0.1 * dist)
            if score > best_score:
                best_score = score
                best_id = hospital.id
                best_qty = transferable
    return best_id, best_qty


def suggest_source(db: Session, dest_hospital_id: int, blood_group: str, component: str, units: int) -> int | None:
    best_id, _ = _best_source_with_qty(db, dest_hospital_id, blood_group, component, units)
    return best_id


def _candidate_groups(needed_group: str, component: str):
    for donor in BloodGroup:
        yield donor.value, compatible_recipient_groups(donor.value, component)


def create_request(db: Session, user: User, hospital_id: int, payload) -> BloodRequest:
    from app.services.donors import match_donors_for_request

    suggested, best_transferable = _best_source_with_qty(
        db, hospital_id, payload.blood_group, payload.component, payload.units_requested
    )
    req = BloodRequest(
        requesting_hospital_id=hospital_id,
        suggested_source_hospital_id=suggested,
        blood_group=payload.blood_group,
        component=payload.component,
        units_requested=payload.units_requested,
        urgency=payload.urgency,
        status=RequestStatus.PENDING,
        notes=payload.notes,
        created_by=user.id,
    )
    db.add(req)
    db.flush()
    req_hospital = db.get(Hospital, hospital_id)
    req_name = req_hospital.name if req_hospital else f"Hospital #{hospital_id}"
    notify(
        db,
        "Blood request submitted",
        f"{payload.units_requested} units of {payload.blood_group} {payload.component} requested ({payload.urgency}).",
        hospital_id=hospital_id,
    )
    if suggested:
        src_hospital = db.get(Hospital, suggested)
        src_name = src_hospital.name if src_hospital else f"Facility #{suggested}"
        notify(
            db,
            "Incoming blood request",
            f"{req_name} requested {payload.units_requested} units of {payload.blood_group} {payload.component} ({payload.urgency}).",
            hospital_id=suggested,
        )
        notify(
            db,
            "Source match identified",
            f"Your {payload.blood_group} requirement (#{req.id}) has been matched with {src_name}.",
            hospital_id=hospital_id,
        )
    if not suggested or best_transferable < payload.units_requested:
        match_donors_for_request(db, req)
    return req


def approve_request(db: Session, request_id: int, user: User, source_hospital_id: int | None) -> BloodRequest:
    req = db.get(BloodRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    if req.status != RequestStatus.PENDING:
        raise HTTPException(status_code=400, detail="Only pending requests can be approved")
    source_id = source_hospital_id or req.suggested_source_hospital_id
    if not source_id:
        raise HTTPException(status_code=400, detail="No source hospital available")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id not in {source_id, req.requesting_hospital_id}:
        raise HTTPException(status_code=403, detail="Not allowed to approve this request")
    reserved_group, codes = reserve_compatible_stock(
        db,
        hospital_id=source_id,
        needed_group=req.blood_group,
        component=req.component,
        units=req.units_requested,
        user=user,
        request_id=req.id,
        notes="Reserved on approval",
    )
    req.assigned_source_hospital_id = source_id
    req.status = RequestStatus.APPROVED
    transfer = BloodTransfer(
        request_id=req.id,
        source_hospital_id=source_id,
        destination_hospital_id=req.requesting_hospital_id,
        blood_group=reserved_group,
        component=req.component,
        units=req.units_requested,
        batch_codes=",".join(codes),
        status=RequestStatus.APPROVED,
    )
    db.add(transfer)
    note_suffix = f" using compatible {reserved_group}" if reserved_group != req.blood_group else ""
    notify(
        db,
        "Request approved",
        f"Request #{req.id} approved{note_suffix}. Destination stock is unchanged until receipt.",
        req.requesting_hospital_id,
    )
    notify(
        db,
        "Transfer reserved",
        f"Reserved {req.units_requested} units of {reserved_group} {req.component} for Request #{req.id}.",
        source_id,
    )
    return req


def reject_request(db: Session, request_id: int, user: User, notes: str | None) -> BloodRequest:
    req = db.get(BloodRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    if req.status in {RequestStatus.IN_TRANSIT, RequestStatus.COMPLETED, RequestStatus.REJECTED}:
        raise HTTPException(status_code=400, detail=f"Cannot reject a {req.status} request")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id not in {
        req.requesting_hospital_id,
        req.assigned_source_hospital_id,
        req.suggested_source_hospital_id,
    }:
        raise HTTPException(status_code=403, detail="Not allowed to reject this request")
    transfer = db.query(BloodTransfer).filter(BloodTransfer.request_id == req.id).order_by(BloodTransfer.id.desc()).first()
    if req.status == RequestStatus.APPROVED and req.assigned_source_hospital_id:
        reserved_group = transfer.blood_group if transfer else req.blood_group
        release_reservations(db, req.assigned_source_hospital_id, reserved_group, req.component, req.units_requested, user)
    if transfer:
        transfer.status = RequestStatus.REJECTED
    req.status = RequestStatus.REJECTED
    if notes:
        req.notes = (req.notes or "") + f" | Rejected: {notes}"
    notify(db, "Request rejected", f"Request #{req.id} was rejected.", req.requesting_hospital_id)
    return req


def dispatch_request(db: Session, request_id: int, user: User) -> BloodRequest:
    req = db.get(BloodRequest, request_id)
    if not req or req.status != RequestStatus.APPROVED:
        raise HTTPException(status_code=400, detail="Request must be approved before dispatch")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id not in {
        req.assigned_source_hospital_id,
        req.requesting_hospital_id,
    }:
        raise HTTPException(status_code=403, detail="Not allowed to dispatch this request")
    transfer = db.query(BloodTransfer).filter(BloodTransfer.request_id == req.id).order_by(BloodTransfer.id.desc()).first()
    transfer_group = transfer.blood_group if transfer else req.blood_group
    consume_reservations(
        db,
        hospital_id=req.assigned_source_hospital_id,
        blood_group=transfer_group,
        component=req.component,
        units=req.units_requested,
        user=user,
        related_hospital_id=req.requesting_hospital_id,
        request_id=req.id,
    )
    req.status = RequestStatus.IN_TRANSIT
    if transfer:
        transfer.status = RequestStatus.IN_TRANSIT
        transfer.dispatched_at = datetime.now(timezone.utc)
    notify(db, "Transfer in transit", f"Request #{req.id} is in transit. Destination inventory is not yet updated.", req.requesting_hospital_id)
    if req.assigned_source_hospital_id:
        notify(db, "Transfer dispatched", f"Request #{req.id} dispatched from source inventory.", req.assigned_source_hospital_id)
    return req


def receive_request(db: Session, request_id: int, user: User) -> BloodRequest:
    req = db.get(BloodRequest, request_id)
    if not req or req.status != RequestStatus.IN_TRANSIT:
        raise HTTPException(status_code=400, detail="Only in-transit transfers can be received")
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN} and user.hospital_id != req.requesting_hospital_id:
        raise HTTPException(status_code=403, detail="Only the destination hospital can confirm receipt")

    transfer = db.query(BloodTransfer).filter(BloodTransfer.request_id == req.id).order_by(BloodTransfer.id.desc()).first()
    transfer_group = transfer.blood_group if transfer else req.blood_group
    component = BloodComponent(req.component)

    collection_date = date.today() - timedelta(days=1)
    expiry_date = date.today() + timedelta(days=max(SHELF_LIFE_DAYS[component] - 2, 1))
    if transfer and transfer.batch_codes:
        codes = [c.strip() for c in transfer.batch_codes.split(",") if c.strip()]
        source_batches = (
            db.query(InventoryBatch)
            .filter(InventoryBatch.batch_code.in_(codes))
            .order_by(InventoryBatch.expiry_date.asc())
            .all()
        )
        if source_batches:
            collection_date = min(b.collection_date for b in source_batches)
            expiry_date = min(b.expiry_date for b in source_batches)

    receive_stock(
        db,
        hospital_id=req.requesting_hospital_id,
        blood_group=transfer_group,
        component=component,
        units=req.units_requested,
        collection_date=collection_date,
        expiry_date=expiry_date,
        user=user,
        notes=f"Received transfer for request #{req.id}",
    )
    log_tx(
        db,
        hospital_id=req.requesting_hospital_id,
        batch_id=None,
        transaction_type=TransactionType.TRANSFER_IN,
        blood_group=transfer_group,
        component=req.component,
        units=req.units_requested,
        user=user,
        related_hospital_id=req.assigned_source_hospital_id,
        request_id=req.id,
        notes="Destination inventory updated on confirmed receipt",
    )
    req.status = RequestStatus.COMPLETED
    if transfer:
        transfer.status = RequestStatus.RECEIVED
        transfer.received_at = datetime.now(timezone.utc)
    notify(db, "Transfer received", f"Request #{req.id} received. Destination inventory updated.", req.requesting_hospital_id)
    if req.assigned_source_hospital_id:
        notify(db, "Transfer completed", f"Request #{req.id} confirmed received by destination.", req.assigned_source_hospital_id)
    return req
