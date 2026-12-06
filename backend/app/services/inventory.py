from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import (
    EXPIRING_SOON_DAYS,
    SHELF_LIFE_DAYS,
    STORAGE_CONDITIONS,
    BatchStatus,
    BloodComponent,
    TransactionType,
)
from app.models import Hospital, InventoryBatch, InventoryTransaction, Notification, User


def _now() -> datetime:
    return datetime.now(timezone.utc)


def remaining_shelf_life(expiry: date, today: date | None = None) -> int:
    today = today or date.today()
    return (expiry - today).days


def usable_units(batch: InventoryBatch) -> int:
    if batch.status != BatchStatus.AVAILABLE:
        return 0
    if remaining_shelf_life(batch.expiry_date) < 0:
        return 0
    return max(batch.units - batch.reserved_units, 0)


def is_expiring_soon(batch: InventoryBatch) -> bool:
    days = remaining_shelf_life(batch.expiry_date)
    threshold = EXPIRING_SOON_DAYS.get(BloodComponent(batch.component), 7)
    return 0 <= days <= threshold


def new_batch_code(hospital_id: int) -> str:
    return f"BN-{hospital_id}-{uuid4().hex[:8].upper()}"


def log_tx(
    db: Session,
    *,
    hospital_id: int,
    batch_id: int | None,
    transaction_type: str,
    blood_group: str,
    component: str,
    units: int,
    user: User | None,
    notes: str | None = None,
    related_hospital_id: int | None = None,
    request_id: int | None = None,
) -> InventoryTransaction:
    row = InventoryTransaction(
        hospital_id=hospital_id,
        batch_id=batch_id,
        transaction_type=transaction_type,
        blood_group=blood_group,
        component=component,
        units=units,
        related_hospital_id=related_hospital_id,
        request_id=request_id,
        notes=notes,
        created_by=user.id if user else None,
    )
    db.add(row)
    return row


def notify(db: Session, title: str, message: str, hospital_id: int | None = None, user_id: int | None = None) -> None:
    db.add(Notification(title=title, message=message, hospital_id=hospital_id, user_id=user_id))


def expire_overdue_batches(db: Session) -> int:
    today = date.today()
    rows = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.status == BatchStatus.AVAILABLE,
            InventoryBatch.expiry_date < today,
            InventoryBatch.units > 0,
        )
        .all()
    )
    count = 0
    for batch in rows:
        units = usable_units(batch) + batch.reserved_units
        if units <= 0:
            batch.status = BatchStatus.EXPIRED
            continue
        batch.units = 0
        batch.reserved_units = 0
        batch.status = BatchStatus.EXPIRED
        log_tx(
            db,
            hospital_id=batch.hospital_id,
            batch_id=batch.id,
            transaction_type=TransactionType.EXPIRE,
            blood_group=batch.blood_group,
            component=batch.component,
            units=units,
            user=None,
            notes="Automatic expiry of unusable units",
        )
        count += 1
    if rows:
        db.flush()
    return count


def receive_stock(
    db: Session,
    *,
    hospital_id: int,
    blood_group: str,
    component: str,
    units: int,
    collection_date: date,
    expiry_date: date | None,
    user: User,
    notes: str | None = None,
) -> InventoryBatch:
    if units <= 0:
        raise HTTPException(status_code=400, detail="Units must be positive")
    hospital = db.get(Hospital, hospital_id)
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    shelf = SHELF_LIFE_DAYS[BloodComponent(component)]
    expiry = expiry_date or (collection_date + timedelta(days=shelf))
    if expiry <= collection_date:
        raise HTTPException(status_code=400, detail="Expiry date must be after collection date")
    if remaining_shelf_life(expiry) < 0:
        raise HTTPException(status_code=400, detail="Cannot receive already expired stock")
    max_life = collection_date + timedelta(days=shelf + 5)
    if expiry > max_life:
        raise HTTPException(
            status_code=400,
            detail=f"{component} expiry exceeds typical shelf life of {shelf} days from collection",
        )
    batch = InventoryBatch(
        batch_code=new_batch_code(hospital_id),
        hospital_id=hospital_id,
        blood_group=blood_group,
        component=component,
        units=units,
        collection_date=collection_date,
        expiry_date=expiry,
        storage_condition=STORAGE_CONDITIONS[BloodComponent(component)],
        status=BatchStatus.AVAILABLE,
        reserved_units=0,
        notes=notes,
    )
    db.add(batch)
    db.flush()
    log_tx(
        db,
        hospital_id=hospital_id,
        batch_id=batch.id,
        transaction_type=TransactionType.RECEIVE,
        blood_group=blood_group,
        component=component,
        units=units,
        user=user,
        notes=notes or "Received new stock",
    )
    notify(db, "Stock received", f"{units} units of {blood_group} {component} received at {hospital.name}.", hospital_id)
    return batch


def _fefo_batches(db: Session, hospital_id: int, blood_group: str, component: str) -> list[InventoryBatch]:
    expire_overdue_batches(db)
    return (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.hospital_id == hospital_id,
            InventoryBatch.blood_group == blood_group,
            InventoryBatch.component == component,
            InventoryBatch.status == BatchStatus.AVAILABLE,
            InventoryBatch.units > 0,
        )
        .order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc())
        .all()
    )


def available_units(db: Session, hospital_id: int, blood_group: str, component: str) -> int:
    return sum(usable_units(b) for b in _fefo_batches(db, hospital_id, blood_group, component))


def issue_stock(
    db: Session,
    *,
    hospital_id: int,
    blood_group: str,
    component: str,
    units: int,
    user: User | None,
    notes: str | None = None,
    transaction_type: str = TransactionType.ISSUE,
    related_hospital_id: int | None = None,
    request_id: int | None = None,
) -> list[InventoryBatch]:
    if units <= 0:
        raise HTTPException(status_code=400, detail="Units must be positive")
    batches = _fefo_batches(db, hospital_id, blood_group, component)
    remaining = units
    touched: list[InventoryBatch] = []
    for batch in batches:
        take = min(usable_units(batch), remaining)
        if take <= 0:
            continue
        batch.units -= take
        if batch.units == 0:
            batch.status = BatchStatus.ISSUED if transaction_type == TransactionType.ISSUE else BatchStatus.TRANSFERRED
        log_tx(
            db,
            hospital_id=hospital_id,
            batch_id=batch.id,
            transaction_type=transaction_type,
            blood_group=blood_group,
            component=component,
            units=take,
            user=user,
            notes=notes or f"FEFO {transaction_type}",
            related_hospital_id=related_hospital_id,
            request_id=request_id,
        )
        remaining -= take
        touched.append(batch)
        if remaining == 0:
            break
    if remaining > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient usable stock. Requested {units}, short by {remaining}. Negative inventory is not allowed.",
        )
    db.flush()
    return touched


def reserve_stock(
    db: Session,
    *,
    hospital_id: int,
    blood_group: str,
    component: str,
    units: int,
    user: User | None,
    notes: str | None = None,
    request_id: int | None = None,
) -> list[str]:
    batches = _fefo_batches(db, hospital_id, blood_group, component)
    remaining = units
    codes: list[str] = []
    for batch in batches:
        take = min(usable_units(batch), remaining)
        if take <= 0:
            continue
        batch.reserved_units += take
        codes.append(batch.batch_code)
        log_tx(
            db,
            hospital_id=hospital_id,
            batch_id=batch.id,
            transaction_type=TransactionType.RESERVE,
            blood_group=blood_group,
            component=component,
            units=take,
            user=user,
            notes=notes or "Reserved for approved transfer",
            request_id=request_id,
        )
        remaining -= take
        if remaining == 0:
            break
    if remaining > 0:
        raise HTTPException(status_code=400, detail="Insufficient stock to reserve for transfer")
    db.flush()
    return codes


def reserve_compatible_stock(
    db: Session,
    *,
    hospital_id: int,
    needed_group: str,
    component: str,
    units: int,
    user: User | None,
    notes: str | None = None,
    request_id: int | None = None,
) -> tuple[str, list[str]]:
    """Reserve exact blood group first; fall back to a compatible donor group with sufficient stock."""
    from app.core.constants import BloodGroup, compatible_recipient_groups

    candidates = [needed_group] + [
        g.value
        for g in BloodGroup
        if g.value != needed_group and needed_group in compatible_recipient_groups(g.value, component)
    ]
    for donor_group in candidates:
        if available_units(db, hospital_id, donor_group, component) >= units:
            codes = reserve_stock(
                db,
                hospital_id=hospital_id,
                blood_group=donor_group,
                component=component,
                units=units,
                user=user,
                notes=notes,
                request_id=request_id,
            )
            return donor_group, codes
    raise HTTPException(status_code=400, detail="Insufficient compatible stock to reserve for transfer")


def release_reservations(db: Session, hospital_id: int, blood_group: str, component: str, units: int, user: User | None) -> None:
    batches = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.hospital_id == hospital_id,
            InventoryBatch.blood_group == blood_group,
            InventoryBatch.component == component,
            InventoryBatch.reserved_units > 0,
        )
        .order_by(InventoryBatch.expiry_date.desc())
        .all()
    )
    remaining = units
    for batch in batches:
        take = min(batch.reserved_units, remaining)
        batch.reserved_units -= take
        remaining -= take
        log_tx(
            db,
            hospital_id=hospital_id,
            batch_id=batch.id,
            transaction_type=TransactionType.UNRESERVE,
            blood_group=blood_group,
            component=component,
            units=take,
            user=user,
            notes="Released reservation",
        )
        if remaining == 0:
            db.flush()
            return
    db.flush()


def consume_reservations(
    db: Session,
    *,
    hospital_id: int,
    blood_group: str,
    component: str,
    units: int,
    user: User | None,
    related_hospital_id: int | None,
    request_id: int | None,
) -> list[InventoryBatch]:
    batches = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.hospital_id == hospital_id,
            InventoryBatch.blood_group == blood_group,
            InventoryBatch.component == component,
            InventoryBatch.reserved_units > 0,
        )
        .order_by(InventoryBatch.expiry_date.asc())
        .all()
    )
    remaining = units
    touched: list[InventoryBatch] = []
    for batch in batches:
        take = min(batch.reserved_units, remaining)
        batch.reserved_units -= take
        batch.units -= take
        if batch.units < 0:
            raise HTTPException(status_code=409, detail="Inventory integrity error")
        if batch.units == 0:
            batch.status = BatchStatus.TRANSFERRED
        log_tx(
            db,
            hospital_id=hospital_id,
            batch_id=batch.id,
            transaction_type=TransactionType.TRANSFER_OUT,
            blood_group=blood_group,
            component=component,
            units=take,
            user=user,
            notes="Transfer dispatched / source deducted",
            related_hospital_id=related_hospital_id,
            request_id=request_id,
        )
        remaining -= take
        touched.append(batch)
        if remaining == 0:
            break
    if remaining > 0:
        raise HTTPException(status_code=409, detail="Reserved units no longer available")
    db.flush()
    return touched


def record_expire_or_discard(
    db: Session,
    *,
    hospital_id: int,
    batch_id: int,
    units: int | None,
    user: User,
    kind: str,
    notes: str | None,
) -> InventoryBatch:
    batch = db.get(InventoryBatch, batch_id)
    if not batch or batch.hospital_id != hospital_id:
        raise HTTPException(status_code=404, detail="Batch not found")
    available = usable_units(batch)
    take = units or available
    if take <= 0 or take > available:
        raise HTTPException(status_code=400, detail="Invalid unit quantity for this batch")
    batch.units -= take
    status = BatchStatus.EXPIRED if kind == TransactionType.EXPIRE else BatchStatus.DISCARDED
    if batch.units == 0:
        batch.status = status
    log_tx(
        db,
        hospital_id=hospital_id,
        batch_id=batch.id,
        transaction_type=kind,
        blood_group=batch.blood_group,
        component=batch.component,
        units=take,
        user=user,
        notes=notes,
    )
    db.flush()
    return batch


def serialize_batch(batch: InventoryBatch, hospital_name: str | None = None) -> dict:
    days = remaining_shelf_life(batch.expiry_date)
    return {
        "id": batch.id,
        "batch_code": batch.batch_code,
        "hospital_id": batch.hospital_id,
        "hospital_name": hospital_name,
        "blood_group": batch.blood_group,
        "component": batch.component,
        "units": batch.units,
        "reserved_units": batch.reserved_units,
        "usable_units": usable_units(batch),
        "collection_date": batch.collection_date,
        "expiry_date": batch.expiry_date,
        "days_to_expiry": days,
        "storage_condition": batch.storage_condition,
        "status": batch.status,
        "expiring_soon": is_expiring_soon(batch),
    }


def current_usable_map(db: Session) -> dict[tuple[int, str, str], int]:
    expire_overdue_batches(db)
    batches = db.query(InventoryBatch).filter(InventoryBatch.status == BatchStatus.AVAILABLE).all()
    totals: dict[tuple[int, str, str], int] = {}
    for batch in batches:
        key = (batch.hospital_id, batch.blood_group, batch.component)
        totals[key] = totals.get(key, 0) + usable_units(batch)
    return totals


def last_update(db: Session) -> datetime | None:
    return db.query(func.max(InventoryTransaction.created_at)).scalar()
