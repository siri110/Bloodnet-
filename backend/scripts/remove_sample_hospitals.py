"""Remove the 7 seeded 'Sample ...' facilities (IDs 1-7) from `bloodnet.db`,
reassign demo logins and records to the 12 Bengaluru hospitals, seed current
live inventory batches for those 12 hospitals, and refresh shortage alerts.

Run from `backend/`:
    .\.venv\Scripts\python.exe scripts\remove_sample_hospitals.py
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
    SHELF_LIFE_DAYS,
    STORAGE_CONDITIONS,
    TransactionType,
)
from app.database.session import SessionLocal
from app.models import (
    BloodRequest,
    BloodTransfer,
    DonationRecord,
    Donor,
    DonorMatch,
    ForecastResult,
    HistoricalDemand,
    Hospital,
    InventoryBatch,
    InventoryTransaction,
    Notification,
    OptimizationResult,
    ShortageAlert,
    User,
)
from app.services.alerts import refresh_alerts
from app.services.inventory import new_batch_code

# Only target the original seeded sample facilities.
SAMPLE_CODES = {"SCGH", "SRMC", "SNDH", "SCSH", "STEI", "MCBB", "RRBB"}

STOCK_GROUPS = ["O+", "B+", "A+", "AB+", "O-", "B-", "A-", "AB-"]
STOCK_COMPONENTS = [
    BloodComponent.PRBC,
    BloodComponent.WHOLE_BLOOD,
    BloodComponent.PLATELETS,
    BloodComponent.PLASMA,
]


def main() -> int:
    rng = random.Random(2026)
    with SessionLocal() as db:
        sample_hospitals = (
            db.query(Hospital)
            .filter((Hospital.code.in_(SAMPLE_CODES)) | (Hospital.name.ilike("Sample %")))
            .all()
        )
        sample_ids = {h.id for h in sample_hospitals}
        if not sample_ids:
            print("No sample hospitals found; nothing to remove.")
            return 0

        blr_hospitals = (
            db.query(Hospital)
            .filter(Hospital.city == "Bengaluru", ~Hospital.id.in_(sample_ids))
            .order_by(Hospital.id.asc())
            .all()
        )
        if not blr_hospitals:
            print("No Bengaluru hospitals found! Aborting to avoid leaving DB empty.", file=sys.stderr)
            return 1

        by_code = {h.code: h for h in blr_hospitals}
        default_hosp = by_code.get("BLR-ARV", blr_hospitals[0])
        secondary_hosp = by_code.get("BLR-VIC", blr_hospitals[-1])

        # 1. Reassign demo users tied to sample facilities so logins keep working.
        reassigned_users = []
        for u in db.query(User).filter(User.hospital_id.in_(sample_ids)).all():
            target = secondary_hosp if u.role == "blood_bank_admin" else default_hosp
            u.hospital_id = target.id
            reassigned_users.append((u.email, target.name))

        # 2. Update sample donors to Bengaluru city/coordinates near our hospitals.
        for idx, donor in enumerate(db.query(Donor).all()):
            if donor.city and "sample" in donor.city.lower():
                anchor = blr_hospitals[idx % len(blr_hospitals)]
                donor.city = "Bengaluru"
                donor.latitude = round((anchor.latitude or 12.93) + rng.uniform(-0.02, 0.02), 4)
                donor.longitude = round((anchor.longitude or 77.59) + rng.uniform(-0.02, 0.02), 4)

        # 3. Clean up records tied to sample facilities (preserving Bengaluru demand/forecasts).
        db.query(BloodTransfer).filter(
            (BloodTransfer.source_hospital_id.in_(sample_ids))
            | (BloodTransfer.destination_hospital_id.in_(sample_ids))
        ).delete(synchronize_session=False)
        db.query(OptimizationResult).filter(
            (OptimizationResult.source_hospital_id.in_(sample_ids))
            | (OptimizationResult.destination_hospital_id.in_(sample_ids))
        ).delete(synchronize_session=False)

        for req in db.query(BloodRequest).all():
            if req.requesting_hospital_id in sample_ids:
                req.requesting_hospital_id = default_hosp.id
            if req.suggested_source_hospital_id in sample_ids:
                req.suggested_source_hospital_id = secondary_hosp.id
            if req.assigned_source_hospital_id in sample_ids:
                req.assigned_source_hospital_id = secondary_hosp.id

        for dr in db.query(DonationRecord).filter(DonationRecord.hospital_id.in_(sample_ids)).all():
            dr.hospital_id = default_hosp.id
        for dm in db.query(DonorMatch).filter(DonorMatch.hospital_id.in_(sample_ids)).all():
            dm.hospital_id = default_hosp.id

        db.query(Notification).filter(Notification.hospital_id.in_(sample_ids)).delete(synchronize_session=False)
        db.query(InventoryTransaction).filter(
            (InventoryTransaction.hospital_id.in_(sample_ids))
            | (InventoryTransaction.related_hospital_id.in_(sample_ids))
        ).delete(synchronize_session=False)
        db.query(InventoryBatch).filter(InventoryBatch.hospital_id.in_(sample_ids)).delete(synchronize_session=False)
        db.query(HistoricalDemand).filter(HistoricalDemand.hospital_id.in_(sample_ids)).delete(synchronize_session=False)
        db.query(ForecastResult).filter(ForecastResult.hospital_id.in_(sample_ids)).delete(synchronize_session=False)
        db.query(ShortageAlert).filter(ShortageAlert.hospital_id.in_(sample_ids)).delete(synchronize_session=False)
        db.flush()

        # 4. Delete the 7 sample facilities.
        removed_names = [h.name for h in sample_hospitals]
        db.query(Hospital).filter(Hospital.id.in_(sample_ids)).delete(synchronize_session=False)
        db.flush()

        # 5. Ensure every Bengaluru hospital has current usable inventory batches
        #    so Inventory, Overview, Alerts, and Optimization pages look realistic.
        today = date.today()
        existing_batch_hospitals = {hid for (hid,) in db.query(InventoryBatch.hospital_id).distinct().all()}
        created_batches = 0
        for h in blr_hospitals:
            if h.id in existing_batch_hospitals:
                continue
            for bg in ("O+", "B+", "A+", "AB+", "O-"):
                comp = BloodComponent.PRBC if bg != "O+" else rng.choice([BloodComponent.PRBC, BloodComponent.WHOLE_BLOOD])
                shelf = SHELF_LIFE_DAYS[comp]
                age = rng.randint(1, min(14, shelf - 3))
                units = rng.randint(6, 28) if bg in ("O+", "B+", "A+") else rng.randint(2, 10)
                batch = InventoryBatch(
                    batch_code=new_batch_code(h.id),
                    hospital_id=h.id,
                    blood_group=bg,
                    component=comp.value,
                    units=units,
                    collection_date=today - timedelta(days=age),
                    expiry_date=today + timedelta(days=shelf - age),
                    storage_condition=STORAGE_CONDITIONS[comp],
                    status=BatchStatus.AVAILABLE,
                    reserved_units=0,
                    notes="Initial Bengaluru network stock",
                )
                db.add(batch)
                db.flush()
                db.add(
                    InventoryTransaction(
                        hospital_id=h.id,
                        batch_id=batch.id,
                        transaction_type=TransactionType.RECEIVE,
                        blood_group=bg,
                        component=comp.value,
                        units=units,
                        notes="Initial Bengaluru network stock",
                    )
                )
                created_batches += 1
            # Add one platelet batch (some expiring soon for FEFO alerts)
            p_age = rng.choice([1, 2, 3, 4])
            p_units = rng.randint(3, 12)
            p_batch = InventoryBatch(
                batch_code=new_batch_code(h.id),
                hospital_id=h.id,
                blood_group=rng.choice(["O+", "B+", "A+"]),
                component=BloodComponent.PLATELETS.value,
                units=p_units,
                collection_date=today - timedelta(days=p_age),
                expiry_date=today + timedelta(days=SHELF_LIFE_DAYS[BloodComponent.PLATELETS] - p_age),
                storage_condition=STORAGE_CONDITIONS[BloodComponent.PLATELETS],
                status=BatchStatus.AVAILABLE,
                reserved_units=0,
                notes="Initial Bengaluru platelet stock",
            )
            db.add(p_batch)
            db.flush()
            db.add(
                InventoryTransaction(
                    hospital_id=h.id,
                    batch_id=p_batch.id,
                    transaction_type=TransactionType.RECEIVE,
                    blood_group=p_batch.blood_group,
                    component=p_batch.component,
                    units=p_units,
                    notes="Initial Bengaluru platelet stock",
                )
            )
            created_batches += 1

        db.commit()

        alerts = refresh_alerts(db, forecast_period_days=7)
        db.commit()

        print(f"Removed {len(removed_names)} sample facilities:")
        for n in removed_names:
            print(f"  - {n}")
        print(f"Remaining hospitals ({len(blr_hospitals)}):")
        for h in blr_hospitals:
            print(f"  - [{h.code}] {h.name}")
        print(f"Reassigned demo logins: {reassigned_users}")
        print(f"Created {created_batches} initial Bengaluru inventory batches.")
        print(f"Refreshed {len(alerts)} shortage/surplus alert rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
