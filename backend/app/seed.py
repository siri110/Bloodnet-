from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import (
    BloodComponent,
    BloodGroup,
    SHELF_LIFE_DAYS,
    STORAGE_CONDITIONS,
    TransactionType,
    UserRole,
)
from app.core.security import hash_password
from app.database.session import SessionLocal
from app.models import HistoricalDemand, Hospital, InventoryBatch, InventoryTransaction, User
from app.services.forecasting import train_and_store
from app.services.inventory import new_batch_code


SAMPLE_HOSPITALS = [
    {
        "code": "SCGH",
        "name": "Sample City General Hospital",
        "address": "12 Demo Medical Road, Sample Ward",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0101",
        "contact_email": "bloodbank@citygeneral.sample",
        "latitude": 18.5204,
        "longitude": 73.8567,
        "min_reserve_units": 10,
        "priority": 3,
    },
    {
        "code": "SRMC",
        "name": "Sample Riverside Medical Centre",
        "address": "88 Riverside Sample Avenue",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0102",
        "contact_email": "inventory@riverside.sample",
        "latitude": 18.5362,
        "longitude": 73.8938,
        "min_reserve_units": 8,
        "priority": 2,
    },
    {
        "code": "SNDH",
        "name": "Sample North District Hospital",
        "address": "4 North District Sample Campus",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0103",
        "contact_email": "bb@northdistrict.sample",
        "latitude": 18.5679,
        "longitude": 73.7818,
        "min_reserve_units": 8,
        "priority": 2,
    },
    {
        "code": "SCSH",
        "name": "Sample Children's Specialty Hospital",
        "address": "21 Paediatric Sample Boulevard",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0104",
        "contact_email": "blood@childrens.sample",
        "latitude": 18.5074,
        "longitude": 73.8077,
        "min_reserve_units": 6,
        "priority": 4,
    },
    {
        "code": "STEI",
        "name": "Sample Trauma & Emergency Institute",
        "address": "1 Emergency Sample Circle",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0105",
        "contact_email": "trauma-bb@emergency.sample",
        "latitude": 18.5018,
        "longitude": 73.8636,
        "min_reserve_units": 12,
        "priority": 5,
    },
]


def _add_batch(db: Session, hospital_id: int, group: str, component: BloodComponent, units: int, collected_days_ago: int) -> None:
    collected = date.today() - timedelta(days=collected_days_ago)
    expiry = collected + timedelta(days=SHELF_LIFE_DAYS[component])
    batch = InventoryBatch(
        batch_code=new_batch_code(hospital_id),
        hospital_id=hospital_id,
        blood_group=group,
        component=component.value,
        units=units,
        collection_date=collected,
        expiry_date=expiry,
        storage_condition=STORAGE_CONDITIONS[component],
        status="available",
        reserved_units=0,
        notes="SAMPLE seeded batch",
    )
    db.add(batch)
    db.flush()
    db.add(
        InventoryTransaction(
            hospital_id=hospital_id,
            batch_id=batch.id,
            transaction_type=TransactionType.RECEIVE,
            blood_group=group,
            component=component.value,
            units=units,
            notes="SAMPLE seed receipt",
        )
    )


def _seed_inventory(db: Session, hospitals: list[Hospital]) -> None:
    # Intentional imbalance: trauma + children's short on O-/platelets; city general surplus PRBC.
    city, river, north, child, trauma = hospitals
    _add_batch(db, city.id, "O+", BloodComponent.PRBC, 42, 8)
    _add_batch(db, city.id, "O-", BloodComponent.PRBC, 18, 6)
    _add_batch(db, city.id, "A+", BloodComponent.PRBC, 28, 10)
    _add_batch(db, city.id, "B+", BloodComponent.PRBC, 22, 4)
    _add_batch(db, city.id, "AB+", BloodComponent.PLASMA, 16, 20)
    _add_batch(db, city.id, "O+", BloodComponent.WHOLE_BLOOD, 12, 3)
    _add_batch(db, city.id, "O+", BloodComponent.PLATELETS, 9, 1)

    _add_batch(db, river.id, "A+", BloodComponent.PRBC, 14, 12)
    _add_batch(db, river.id, "A-", BloodComponent.PRBC, 6, 5)
    _add_batch(db, river.id, "O+", BloodComponent.PRBC, 10, 7)
    _add_batch(db, river.id, "AB+", BloodComponent.PLASMA, 11, 40)
    _add_batch(db, river.id, "B+", BloodComponent.PLATELETS, 4, 2)

    _add_batch(db, north.id, "B+", BloodComponent.PRBC, 20, 9)
    _add_batch(db, north.id, "B-", BloodComponent.PRBC, 7, 2)
    _add_batch(db, north.id, "O+", BloodComponent.PRBC, 8, 15)
    _add_batch(db, north.id, "O+", BloodComponent.WHOLE_BLOOD, 6, 20)
    _add_batch(db, north.id, "A+", BloodComponent.PLASMA, 9, 30)

    _add_batch(db, child.id, "O-", BloodComponent.PRBC, 3, 4)
    _add_batch(db, child.id, "A+", BloodComponent.PRBC, 5, 11)
    _add_batch(db, child.id, "O+", BloodComponent.PLATELETS, 2, 3)
    _add_batch(db, child.id, "AB-", BloodComponent.PLASMA, 4, 12)

    _add_batch(db, trauma.id, "O+", BloodComponent.PRBC, 6, 1)
    _add_batch(db, trauma.id, "O-", BloodComponent.PRBC, 2, 2)
    _add_batch(db, trauma.id, "A+", BloodComponent.WHOLE_BLOOD, 4, 6)
    _add_batch(db, trauma.id, "O+", BloodComponent.PLATELETS, 1, 4)
    _add_batch(db, trauma.id, "AB+", BloodComponent.PLASMA, 5, 8)

    # One batch approaching platelet expiry
    _add_batch(db, river.id, "O+", BloodComponent.PLATELETS, 5, 4)


def _seed_demand(db: Session, hospitals: list[Hospital]) -> None:
    rng = random.Random(42)
    groups = list(BloodGroup)
    components = list(BloodComponent)
    baselines = {
        (hospitals[0].id, "O+", "prbc"): 6,
        (hospitals[0].id, "A+", "prbc"): 4,
        (hospitals[1].id, "A+", "prbc"): 3,
        (hospitals[2].id, "B+", "prbc"): 3,
        (hospitals[3].id, "O-", "prbc"): 2,
        (hospitals[4].id, "O+", "prbc"): 8,
        (hospitals[4].id, "O+", "platelets"): 3,
        (hospitals[3].id, "O+", "platelets"): 2,
        (hospitals[0].id, "O+", "whole_blood"): 2,
        (hospitals[2].id, "A+", "plasma"): 2,
        (hospitals[1].id, "AB+", "plasma"): 2,
        (hospitals[4].id, "O-", "prbc"): 3,
    }
    today = date.today()
    for key, base in baselines.items():
        hospital_id, group, component = key
        for day in range(120, 0, -1):
            d = today - timedelta(days=day)
            weekly = 1.25 if d.weekday() in {0, 5, 6} else 1.0
            noise = rng.uniform(0.7, 1.3)
            trend = 1 + 0.08 * math.sin(day / 18)
            units = max(0, int(round(base * weekly * noise * trend)))
            db.add(
                HistoricalDemand(
                    hospital_id=hospital_id,
                    demand_date=d,
                    blood_group=group,
                    component=component,
                    units=units,
                    source="sample_csv",
                )
            )
    extra_path = Path(__file__).resolve().parents[2] / "datasets" / "sample_historical_demand.csv"
    extra_path.parent.mkdir(parents=True, exist_ok=True)
    if not extra_path.exists():
        lines = ["date,hospital_id,hospital_name,blood_group,component,demand_units"]
        for row in db.query(HistoricalDemand).all():
            hospital = next(h for h in hospitals if h.id == row.hospital_id)
            lines.append(
                f"{row.demand_date},{row.hospital_id},{hospital.name},{row.blood_group},{row.component},{row.units}"
            )
        extra_path.write_text("\n".join(lines), encoding="utf-8")


def seed_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.query(User).first():
            return
        settings = get_settings()
        password = hash_password(settings.demo_password)
        hospitals: list[Hospital] = []
        for item in SAMPLE_HOSPITALS:
            hospital = Hospital(**item, is_sample=True, is_active=True)
            db.add(hospital)
            db.flush()
            hospitals.append(hospital)
        db.add_all(
            [
                User(
                    email="admin@bloodnet.demo",
                    full_name="Sample Central Administrator",
                    hashed_password=password,
                    role=UserRole.CENTRAL_ADMIN,
                    hospital_id=None,
                ),
                User(
                    email="hospital@citygeneral.demo",
                    full_name="Sample Hospital Administrator — City General",
                    hashed_password=password,
                    role=UserRole.HOSPITAL_ADMIN,
                    hospital_id=hospitals[0].id,
                ),
                User(
                    email="viewer@bloodnet.demo",
                    full_name="Sample Read-Only User",
                    hashed_password=password,
                    role=UserRole.READ_ONLY,
                    hospital_id=None,
                ),
            ]
        )
        _seed_inventory(db, hospitals)
        _seed_demand(db, hospitals)
        db.commit()
        try:
            train_and_store(db, horizon=14)
            train_and_store(db, horizon=7)
            train_and_store(db, horizon=30)
            db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
