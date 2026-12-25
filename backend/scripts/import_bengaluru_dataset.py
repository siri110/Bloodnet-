"""Register the 12 Bengaluru hospitals in BloodNet's database, bulk-import
`datasets/bengaluru_blood_demand_2024_2026_09.csv` into `historical_demand`,
retrain forecasting models, and refresh shortage alerts.

Usage (run from `backend/`):
    python scripts/import_bengaluru_dataset.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import Base, SessionLocal, engine
from app.ml.pipeline import aggregate_demand, load_demand_frame
from app.models import HistoricalDemand, Hospital
from app.services.alerts import refresh_alerts
from app.services.forecasting import train_and_store

DATASET_PATH = BACKEND_DIR.parent / "datasets" / "bengaluru_blood_demand_2024_2026_09.csv"
SOURCE_TAG = "synthetic_bengaluru_2024_2026"

# (code, name, address, lat, lon, min_reserve_units, priority)
BENGALURU_HOSPITALS = [
    ("BLR-ARV", "Aster RV Hospital", "JP Nagar 1st Phase, Bengaluru", 12.9121, 77.5906, 10, 3),
    ("BLR-MHJ", "Manipal Hospitals Jayanagar", "Jayanagar 9th Block, Bengaluru", 12.9178, 77.5936, 10, 3),
    ("BLR-ASJ", "Apollo Speciality Hospital, Jayanagar", "Jayanagar 3rd Block, Bengaluru", 12.9299, 77.5838, 10, 3),
    ("BLR-ABR", "Apollo Hospitals, Bannerghatta Road", "Bannerghatta Main Road, Bengaluru", 12.8959, 77.5985, 14, 3),
    ("BLR-FBR", "Fortis Hospital, Bannerghatta Road", "Bannerghatta Main Road, Bengaluru", 12.8946, 77.5988, 12, 3),
    ("BLR-SHJ", "Sagar Hospitals, Jayanagar", "Tilaknagar, Jayanagar, Bengaluru", 12.9255, 77.5967, 10, 2),
    ("BLR-UTH", "United Hospital", "Jayanagar 4th Block, Bengaluru", 12.9242, 77.5853, 8, 2),
    ("BLR-JIC", "Jayadeva Institute of Cardiology", "BTM Layout 2nd Stage, Bengaluru", 12.9182, 77.5997, 16, 3),
    ("BLR-NIM", "NIMHANS", "Hosur Road, Lakkasandra, Bengaluru", 12.9432, 77.5964, 14, 3),
    ("BLR-KIO", "Kidwai Memorial Institute of Oncology", "Dr. M.H. Marigowda Road, Bengaluru", 12.9369, 77.5979, 16, 3),
    ("BLR-VIC", "Victoria Hospital", "Fort Road, KR Market, Bengaluru", 12.9634, 77.5736, 20, 3),
    ("BLR-MSR", "M.S. Ramaiah Memorial Hospital", "MSR Nagar, Mathikere, Bengaluru", 13.0285, 77.5698, 15, 3),
]


def main() -> int:
    if not DATASET_PATH.exists():
        print(f"Dataset not found: {DATASET_PATH}", file=sys.stderr)
        return 1

    Base.metadata.create_all(bind=engine)
    df = load_demand_frame(DATASET_PATH.read_bytes(), DATASET_PATH.name)

    with SessionLocal() as db:
        existing_by_code = {h.code: h for h in db.query(Hospital).all()}
        existing_by_name = {h.name.lower(): h for h in existing_by_code.values()}

        added_hospitals = 0
        for code, name, address, lat, lon, reserve, priority in BENGALURU_HOSPITALS:
            if code in existing_by_code or name.lower() in existing_by_name:
                continue
            h = Hospital(
                code=code,
                name=name,
                address=address,
                city="Bengaluru",
                contact_phone="",
                contact_email="",
                latitude=lat,
                longitude=lon,
                min_reserve_units=reserve,
                priority=priority,
                facility_type="hospital",
                is_sample=True,
                is_active=True,
            )
            db.add(h)
            db.flush()
            existing_by_code[code] = h
            existing_by_name[name.lower()] = h
            added_hospitals += 1

        name_to_id = {name.lower(): h.id for name, h in existing_by_name.items()}
        df["hospital_id"] = df["hospital_name"].str.lower().map(name_to_id)
        missing_count = int(df["hospital_id"].isna().sum())
        if missing_count:
            print(f"Warning: {missing_count} rows could not be matched to a hospital.", file=sys.stderr)
        df = df.dropna(subset=["hospital_id"])
        df["hospital_id"] = df["hospital_id"].astype(int)

        agg = aggregate_demand(df)

        # Replace previous rows from the same synthetic source tag for idempotency
        deleted = (
            db.query(HistoricalDemand)
            .filter(HistoricalDemand.source == SOURCE_TAG)
            .delete(synchronize_session=False)
        )
        db.flush()

        mappings = [
            {
                "hospital_id": int(r.hospital_id),
                "demand_date": r.date.date() if hasattr(r.date, "date") else r.date,
                "blood_group": str(r.blood_group),
                "component": str(r.component),
                "units": int(round(r.demand_units)),
                "source": SOURCE_TAG,
            }
            for r in agg.itertuples(index=False)
        ]
        db.bulk_insert_mappings(HistoricalDemand, mappings)
        db.commit()

        print(f"Added {added_hospitals} new Bengaluru hospital(s).")
        print(f"Replaced {deleted:,} old rows and inserted {len(mappings):,} aggregated historical demand rows (source={SOURCE_TAG}).")

        for horizon in (7, 14, 30):
            run = train_and_store(db, horizon=horizon)
            db.commit()
            print(
                f"Trained horizon={horizon}d | model={run.model_name} | rows_used={run.rows_used:,} | "
                f"MAE={run.mae:.3f} | RMSE={run.rmse:.3f} | MAPE={run.mape:.2f}%"
                if run.mape is not None
                else f"Trained horizon={horizon}d | model={run.model_name} | rows_used={run.rows_used:,} | "
                f"MAE={run.mae:.3f} | RMSE={run.rmse:.3f} | MAPE=n/a"
            )

        alerts = refresh_alerts(db, forecast_period_days=7)
        db.commit()
        print(f"Refreshed {len(alerts):,} shortage/surplus alert rows.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
