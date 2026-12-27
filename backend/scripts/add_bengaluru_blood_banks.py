"""Add the 5 requested Bengaluru blood banks with sample inventory batches
to `bloodnet.db`, point the demo blood_bank_admin login to Rashtrotthana Blood Centre,
and refresh shortage/surplus alerts.

Usage (run from `backend/`):
    .\.venv\Scripts\python.exe scripts\add_bengaluru_blood_banks.py
"""

from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.constants import (
    BatchStatus,
    BloodComponent,
    FacilityType,
    SHELF_LIFE_DAYS,
    STORAGE_CONDITIONS,
    TransactionType,
)
from app.database.session import SessionLocal
from app.models import Hospital, InventoryBatch, InventoryTransaction, User
from app.services.alerts import refresh_alerts
from app.services.inventory import new_batch_code

# (code, name, address, lat, lon, min_reserve_units, priority, phone, email)
BENGALURU_BLOOD_BANKS = [
    (
        "BLR-RBC",
        "Rashtrotthana Blood Centre",
        "Kempegowda Nagar, Chamarajpet, Bengaluru",
        12.9507,
        77.5656,
        15,
        3,
        "+91-080-2661-2730",
        "bloodcentre@rashtrotthana.sample",
    ),
    (
        "BLR-IRC",
        "Indian Red Cross Society, Karnataka State Branch",
        "No. 26, Red Cross Bhavan, Race Course Road, Bengaluru",
        12.9801,
        77.5815,
        18,
        3,
        "+91-080-2226-8435",
        "bloodbank@redcrosskar.sample",
    ),
    (
        "BLR-JVB",
        "Jayanagar Voluntary Blood Bank",
        "Jayanagar, Bengaluru",
        12.9279,
        77.5831,
        12,
        2,
        "+91-080-2663-0101",
        "info@jayanagarvbb.sample",
    ),
    (
        "BLR-LCB",
        "Life Care Blood Bank",
        "Basavanagudi / South Bengaluru",
        12.9410,
        77.5738,
        12,
        2,
        "+91-080-2660-0202",
        "info@lifecarebb.sample",
    ),
    (
        "BLR-JRV",
        "Jeevaraksha Voluntary Blood Bank",
        "Bengaluru",
        12.9352,
        77.5880,
        12,
        2,
        "+91-080-2664-0303",
        "info@jeevaraksha.sample",
    ),
]

COMMON_GROUPS = ("O+", "B+", "A+", "AB+")
RARE_GROUPS = ("O-", "B-", "A-", "AB-")


def main() -> int:
    rng = random.Random(2027)
    today = date.today()

    with SessionLocal() as db:
        existing_by_code = {h.code: h for h in db.query(Hospital).all()}
        existing_by_name = {h.name.lower(): h for h in existing_by_code.values()}

        added: list[Hospital] = []
        created_batches = 0
        total_units = 0

        for code, name, address, lat, lon, reserve, priority, phone, email in BENGALURU_BLOOD_BANKS:
            if code in existing_by_code or name.lower() in existing_by_name:
                bank = existing_by_code.get(code) or existing_by_name[name.lower()]
            else:
                bank = Hospital(
                    code=code,
                    name=name,
                    address=address,
                    city="Bengaluru",
                    contact_phone=phone,
                    contact_email=email,
                    latitude=lat,
                    longitude=lon,
                    min_reserve_units=reserve,
                    priority=priority,
                    facility_type=FacilityType.BLOOD_BANK.value,
                    is_sample=True,
                    is_active=True,
                )
                db.add(bank)
                db.flush()
                existing_by_code[code] = bank
                existing_by_name[name.lower()] = bank
                added.append(bank)

            has_batches = db.query(InventoryBatch).filter(InventoryBatch.hospital_id == bank.id).count() > 0
            if has_batches:
                continue

            # Seed strong blood-bank surplus stock across all 8 groups & 4 components.
            for bg in COMMON_GROUPS + RARE_GROUPS:
                is_common = bg in COMMON_GROUPS
                for comp in (
                    BloodComponent.PRBC,
                    BloodComponent.WHOLE_BLOOD,
                    BloodComponent.PLASMA,
                ):
                    if not is_common and comp == BloodComponent.WHOLE_BLOOD and rng.random() < 0.4:
                        continue
                    shelf = SHELF_LIFE_DAYS[comp]
                    age = rng.randint(1, min(14, shelf - 5))
                    units = rng.randint(18, 45) if is_common else rng.randint(6, 16)
                    batch = InventoryBatch(
                        batch_code=new_batch_code(bank.id),
                        hospital_id=bank.id,
                        blood_group=bg,
                        component=comp.value,
                        units=units,
                        collection_date=today - timedelta(days=age),
                        expiry_date=today + timedelta(days=shelf - age),
                        storage_condition=STORAGE_CONDITIONS[comp],
                        status=BatchStatus.AVAILABLE,
                        reserved_units=0,
                        notes="Seeded Bengaluru blood bank sample stock",
                    )
                    db.add(batch)
                    db.flush()
                    db.add(
                        InventoryTransaction(
                            hospital_id=bank.id,
                            batch_id=batch.id,
                            transaction_type=TransactionType.RECEIVE,
                            blood_group=bg,
                            component=comp.value,
                            units=units,
                            notes="Seeded Bengaluru blood bank sample stock",
                        )
                    )
                    created_batches += 1
                    total_units += units

            # Platelets (short 5-day shelf life) for common groups.
            for bg in COMMON_GROUPS:
                p_age = rng.randint(1, 3)
                p_units = rng.randint(6, 18)
                p_batch = InventoryBatch(
                    batch_code=new_batch_code(bank.id),
                    hospital_id=bank.id,
                    blood_group=bg,
                    component=BloodComponent.PLATELETS.value,
                    units=p_units,
                    collection_date=today - timedelta(days=p_age),
                    expiry_date=today + timedelta(days=SHELF_LIFE_DAYS[BloodComponent.PLATELETS] - p_age),
                    storage_condition=STORAGE_CONDITIONS[BloodComponent.PLATELETS],
                    status=BatchStatus.AVAILABLE,
                    reserved_units=0,
                    notes="Seeded Bengaluru blood bank platelet stock",
                )
                db.add(p_batch)
                db.flush()
                db.add(
                    InventoryTransaction(
                        hospital_id=bank.id,
                        batch_id=p_batch.id,
                        transaction_type=TransactionType.RECEIVE,
                        blood_group=bg,
                        component=BloodComponent.PLATELETS.value,
                        units=p_units,
                        notes="Seeded Bengaluru blood bank platelet stock",
                    )
                )
                created_batches += 1
                total_units += p_units

        # Reassign the demo blood_bank_admin login to Rashtrotthana Blood Centre.
        rbc = existing_by_code.get("BLR-RBC")
        bb_user = db.query(User).filter(User.email == "bloodbank@bloodnet.demo").first()
        reassigned = None
        if bb_user and rbc:
            bb_user.hospital_id = rbc.id
            reassigned = (bb_user.email, rbc.name)

        db.commit()

        alerts = refresh_alerts(db, forecast_period_days=7)
        db.commit()

        total_hospitals = db.query(Hospital).filter(Hospital.facility_type == FacilityType.HOSPITAL.value).count()
        total_banks = db.query(Hospital).filter(Hospital.facility_type == FacilityType.BLOOD_BANK.value).count()

        print(f"Added {len(added)} new blood bank(s):")
        for b in added:
            print(f"  - [{b.code}] {b.name}")
        print(f"Created {created_batches} sample inventory batches ({total_units:,} units).")
        if reassigned:
            print(f"Reassigned demo blood bank login: {reassigned[0]} -> {reassigned[1]}")
        print(f"Total facilities now: {total_hospitals + total_banks} ({total_hospitals} hospitals + {total_banks} blood banks)")
        print(f"Refreshed {len(alerts)} shortage/surplus alert rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
