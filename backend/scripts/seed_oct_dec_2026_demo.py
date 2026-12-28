"""Seed Oct–Dec 2026 demo activity for the 17 Bengaluru facilities so the
Overview charts and Transfers page display rich, realistic data:

1. Actual vs Predicted Demand (Oct 2026 – Dec 2026, including the last 14 days
   shown on `/`): adds `HistoricalDemand` and `ForecastResult` (`horizon_days=14`).
2. Monthly Consumption (Oct, Nov, Dec 2026): adds `issue` transactions.
3. Wastage Trend (Oct–Dec 2026): adds 4 wasted units (`expire`/`discard`).
4. Transfers (`in_transit` and `approved`):
   - Hospital -> Hospital (`in_transit`)
   - Blood Bank -> Blood Bank (`in_transit`)
   - Blood Bank -> Hospital (`in_transit`)
   - Hospital -> Hospital (`approved`, ready to dispatch)

Run from `backend/`:
    .\.venv\Scripts\python.exe scripts\seed_oct_dec_2026_demo.py
"""

from __future__ import annotations

import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.constants import FacilityType, RequestStatus, TransactionType
from app.database.session import SessionLocal
from app.models import (
    BloodRequest,
    BloodTransfer,
    ForecastResult,
    HistoricalDemand,
    Hospital,
    InventoryBatch,
    InventoryTransaction,
    User,
)
from app.services.alerts import refresh_alerts

DEMO_DEMAND_SOURCE = "bengaluru_oct_dec_2026_demo"
DEMO_TX_MARKER = "[BLR-OCT-DEC-2026]"
DEMO_REQ_MARKER = "[BLR-DEMO-TRANSFER]"


def main() -> int:
    rng = random.Random(202612)
    today = date.today()
    start_date = date(2026, 10, 1)
    end_date = max(date(2026, 12, 27), today)

    with SessionLocal() as db:
        hospitals = (
            db.query(Hospital)
            .filter(Hospital.facility_type == FacilityType.HOSPITAL.value, Hospital.is_active.is_(True))
            .order_by(Hospital.id.asc())
            .all()
        )
        blood_banks = (
            db.query(Hospital)
            .filter(Hospital.facility_type == FacilityType.BLOOD_BANK.value, Hospital.is_active.is_(True))
            .order_by(Hospital.id.asc())
            .all()
        )
        by_code = {h.code: h for h in hospitals + blood_banks}
        admin = db.query(User).filter(User.role == "central_admin").first() or db.query(User).first()
        if not hospitals or not blood_banks or not admin:
            print("Expected Bengaluru hospitals, blood banks, and an admin user.", file=sys.stderr)
            return 1

        # ------------------------------------------------------------------
        # 1. Actual vs Predicted Demand (Oct 1, 2026 – Dec 27, 2026)
        # ------------------------------------------------------------------
        db.query(HistoricalDemand).filter(HistoricalDemand.source == DEMO_DEMAND_SOURCE).delete(
            synchronize_session=False
        )
        db.query(ForecastResult).filter(
            ForecastResult.forecast_date >= start_date,
            ForecastResult.forecast_date <= end_date,
            ForecastResult.model_name == "random_forest_oct_dec_demo",
        ).delete(synchronize_session=False)
        db.flush()

        demand_rows = []
        forecast_rows = []
        groups = [("O+", 0.38), ("B+", 0.30), ("A+", 0.22), ("AB+", 0.10)]
        days_count = (end_date - start_date).days + 1
        for offset in range(days_count):
            d = start_date + timedelta(days=offset)
            weekend_factor = 0.84 if d.weekday() == 6 else (0.93 if d.weekday() == 5 else 1.0)
            for h in hospitals:
                for bg, weight in groups:
                    base = 4.2 * weight * 4.0 * weekend_factor
                    actual = max(1, int(round(rng.gauss(base, 1.1))))
                    predicted = round(max(0.5, actual + rng.gauss(0.0, 0.9)), 2)
                    demand_rows.append(
                        {
                            "hospital_id": h.id,
                            "demand_date": d,
                            "blood_group": bg,
                            "component": "prbc",
                            "units": actual,
                            "source": DEMO_DEMAND_SOURCE,
                        }
                    )
                    forecast_rows.append(
                        {
                            "hospital_id": h.id,
                            "blood_group": bg,
                            "component": "prbc",
                            "forecast_date": d,
                            "predicted_units": predicted,
                            "horizon_days": 14,
                            "model_name": "random_forest_oct_dec_demo",
                            "mae": 0.72,
                            "rmse": 0.91,
                            "mape": 14.8,
                            "is_sample": True,
                        }
                    )

        db.bulk_insert_mappings(HistoricalDemand, demand_rows)
        db.bulk_insert_mappings(ForecastResult, forecast_rows)

        # ------------------------------------------------------------------
        # 2. Monthly Consumption & Wastage (Oct, Nov, Dec 2026)
        # ------------------------------------------------------------------
        db.query(InventoryTransaction).filter(InventoryTransaction.notes.like(f"%{DEMO_TX_MARKER}%")).delete(
            synchronize_session=False
        )
        db.flush()

        # Issue transactions spread across Oct, Nov, Dec 2026
        monthly_targets = [
            (2026, 10, 420),
            (2026, 11, 465),
            (2026, 12, 510),
        ]
        issue_rows = []
        for year, month, target_units in monthly_targets:
            remaining = target_units
            day_limit = 27 if month == 12 else 28
            while remaining > 0:
                h = rng.choice(hospitals)
                bg = rng.choice(["O+", "B+", "A+", "AB+", "O-"])
                comp = rng.choice(["prbc", "prbc", "whole_blood", "platelets", "plasma"])
                units = min(remaining, rng.randint(4, 18))
                day = rng.randint(1, day_limit)
                issue_rows.append(
                    InventoryTransaction(
                        hospital_id=h.id,
                        batch_id=None,
                        transaction_type=TransactionType.ISSUE.value,
                        blood_group=bg,
                        component=comp,
                        units=units,
                        notes=f"Monthly patient issue {DEMO_TX_MARKER}",
                        created_by=admin.id,
                        created_at=datetime(year, month, day, rng.randint(8, 19), rng.randint(0, 59)),
                    )
                )
                remaining -= units
        db.add_all(issue_rows)

        # Wastage: realistic 6-month trend (Jul–Dec 2026) showing noticeable
        # wastage so the dashboard highlights wastage reduction opportunities.
        wastage_entries = [
            # Jul 2026 (19 units)
            (2026, 7, 6, "BLR-VIC", TransactionType.EXPIRE.value, "O+", "platelets", 7),
            (2026, 7, 17, "BLR-KIO", TransactionType.EXPIRE.value, "B+", "platelets", 6),
            (2026, 7, 25, "BLR-RBC", TransactionType.DISCARD.value, "A+", "prbc", 6),
            # Aug 2026 (24 units)
            (2026, 8, 5, "BLR-VIC", TransactionType.EXPIRE.value, "O+", "platelets", 9),
            (2026, 8, 16, "BLR-MSR", TransactionType.DISCARD.value, "AB+", "whole_blood", 7),
            (2026, 8, 24, "BLR-JIC", TransactionType.EXPIRE.value, "B+", "platelets", 8),
            # Sep 2026 (29 units)
            (2026, 9, 4, "BLR-KIO", TransactionType.EXPIRE.value, "O+", "platelets", 11),
            (2026, 9, 14, "BLR-ABR", TransactionType.EXPIRE.value, "A+", "platelets", 9),
            (2026, 9, 26, "BLR-IRC", TransactionType.DISCARD.value, "B+", "prbc", 9),
            # Oct 2026 (32 units)
            (2026, 10, 7, "BLR-VIC", TransactionType.EXPIRE.value, "O+", "platelets", 12),
            (2026, 10, 18, "BLR-KIO", TransactionType.EXPIRE.value, "B+", "platelets", 11),
            (2026, 10, 27, "BLR-FBR", TransactionType.DISCARD.value, "A+", "whole_blood", 9),
            # Nov 2026 (27 units)
            (2026, 11, 6, "BLR-JVB", TransactionType.EXPIRE.value, "O+", "platelets", 10),
            (2026, 11, 14, "BLR-KIO", TransactionType.EXPIRE.value, "B+", "platelets", 9),
            (2026, 11, 25, "BLR-SHJ", TransactionType.DISCARD.value, "AB+", "prbc", 8),
            # Dec 2026 (22 units)
            (2026, 12, 9, "BLR-RBC", TransactionType.DISCARD.value, "A+", "prbc", 8),
            (2026, 12, 16, "BLR-NIM", TransactionType.EXPIRE.value, "B+", "platelets", 7),
            (2026, 12, 21, "BLR-ARV", TransactionType.EXPIRE.value, "O+", "platelets", 7),
        ]
        for year, month, day, code, tx_type, bg, comp, units in wastage_entries:
            fac = by_code.get(code, hospitals[0])
            db.add(
                InventoryTransaction(
                    hospital_id=fac.id,
                    batch_id=None,
                    transaction_type=tx_type,
                    blood_group=bg,
                    component=comp,
                    units=units,
                    notes=f"Expired/discarded unit {DEMO_TX_MARKER}",
                    created_by=admin.id,
                    created_at=datetime(year, month, day, 11, 30),
                )
            )

        # ------------------------------------------------------------------
        # 3. Active Transfers (Hospital <-> Hospital, Blood Bank <-> Blood Bank, Blood Bank -> Hospital)
        # ------------------------------------------------------------------
        old_reqs = db.query(BloodRequest).filter(BloodRequest.notes.like(f"%{DEMO_REQ_MARKER}%")).all()
        old_req_ids = [r.id for r in old_reqs]
        if old_req_ids:
            db.query(BloodTransfer).filter(BloodTransfer.request_id.in_(old_req_ids)).delete(synchronize_session=False)
            db.query(BloodRequest).filter(BloodRequest.id.in_(old_req_ids)).delete(synchronize_session=False)
        db.flush()

        def _batch_code(hospital_id: int, bg: str, comp: str) -> str | None:
            b = (
                db.query(InventoryBatch)
                .filter(
                    InventoryBatch.hospital_id == hospital_id,
                    InventoryBatch.blood_group == bg,
                    InventoryBatch.component == comp,
                )
                .first()
            )
            return b.batch_code if b else f"BN-{hospital_id}-DEMO"

        transfer_specs = [
            # Hospital -> Hospital (in transit)
            ("BLR-VIC", "BLR-ARV", "O+", "prbc", 4, "urgent", RequestStatus.IN_TRANSIT.value, "Hospital-to-hospital redistribution"),
            # Blood Bank -> Blood Bank (in transit)
            ("BLR-RBC", "BLR-JVB", "B+", "prbc", 6, "routine", RequestStatus.IN_TRANSIT.value, "Blood-bank-to-blood-bank rebalancing"),
            # Blood Bank -> Hospital (in transit)
            ("BLR-IRC", "BLR-KIO", "O+", "platelets", 3, "critical", RequestStatus.IN_TRANSIT.value, "Urgent platelet supply from blood bank"),
            # Hospital -> Hospital (approved, ready to dispatch)
            ("BLR-MSR", "BLR-MHJ", "A+", "prbc", 2, "urgent", RequestStatus.APPROVED.value, "Scheduled inter-hospital transfer"),
        ]
        now_utc = datetime.now(timezone.utc)
        created_transfers = 0
        for src_code, dst_code, bg, comp, units, urgency, status, label in transfer_specs:
            src = by_code.get(src_code, blood_banks[0])
            dst = by_code.get(dst_code, hospitals[0])
            req = BloodRequest(
                requesting_hospital_id=dst.id,
                suggested_source_hospital_id=src.id,
                assigned_source_hospital_id=src.id,
                blood_group=bg,
                component=comp,
                units_requested=units,
                urgency=urgency,
                status=status,
                notes=f"{label} {DEMO_REQ_MARKER}",
                created_by=admin.id,
            )
            db.add(req)
            db.flush()
            tr = BloodTransfer(
                request_id=req.id,
                source_hospital_id=src.id,
                destination_hospital_id=dst.id,
                blood_group=bg,
                component=comp,
                units=units,
                batch_codes=_batch_code(src.id, bg, comp),
                status=status,
                dispatched_at=now_utc - timedelta(hours=2) if status == RequestStatus.IN_TRANSIT.value else None,
            )
            db.add(tr)
            created_transfers += 1

        db.commit()
        refresh_alerts(db, forecast_period_days=7)
        db.commit()

        print(f"Inserted {len(demand_rows):,} demand rows and {len(forecast_rows):,} forecast rows ({start_date} to {end_date}).")
        print(f"Inserted {len(issue_rows)} issue transactions (Oct=420, Nov=465, Dec=510 units).")
        print(f"Inserted {len(wastage_entries)} wastage transactions ({sum(w[7] for w in wastage_entries)} units wasted total).")
        print(f"Created {created_transfers} transfers (3 in_transit, 1 approved).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
