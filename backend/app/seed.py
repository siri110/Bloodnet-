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
    DonorMatchStatus,
    FacilityType,
    RequestStatus,
    SHELF_LIFE_DAYS,
    STORAGE_CONDITIONS,
    TransactionType,
    UserRole,
)
from app.core.security import hash_password
from app.database.session import SessionLocal
from app.models import (
    BloodRequest,
    DonationRecord,
    Donor,
    DonorMatch,
    HistoricalDemand,
    Hospital,
    InventoryBatch,
    InventoryTransaction,
    User,
)
from app.services.forecasting import train_and_store
from app.services.inventory import new_batch_code, notify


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

SAMPLE_BLOOD_BANKS = [
    {
        "code": "MCBB",
        "name": "Sample Metro Central Blood Bank",
        "address": "45 Central Blood Bank Road",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0201",
        "contact_email": "dispatch@metrobloodbank.sample",
        "latitude": 18.5285,
        "longitude": 73.8475,
        "min_reserve_units": 10,
        "priority": 3,
        "facility_type": FacilityType.BLOOD_BANK.value,
    },
    {
        "code": "RRBB",
        "name": "Sample RedCross Regional Blood Bank",
        "address": "19 Regional Hub Lane",
        "city": "Sample Metro City",
        "contact_phone": "+91-020-555-0202",
        "contact_email": "ops@redcrossregional.sample",
        "latitude": 18.5122,
        "longitude": 73.8810,
        "min_reserve_units": 8,
        "priority": 3,
        "facility_type": FacilityType.BLOOD_BANK.value,
    },
]

SAMPLE_DONORS = [
    ("donor@bloodnet.demo", "Sample Registered Donor — Aarav Mehta", "O-", "Sample Metro City", "14 FC Road", "+91-98000-00001", 18.5220, 73.8420),
    ("donor.opos@bloodnet.demo", "Sample Donor — Priya Nair", "O+", "Sample Metro City", "22 Koregaon Park", "+91-98000-00002", 18.5365, 73.8930),
    ("donor.apos@bloodnet.demo", "Sample Donor — Rohan Kulkarni", "A+", "Sample Metro City", "9 Kothrud Stand", "+91-98000-00003", 18.5074, 73.8090),
    ("donor.bpos@bloodnet.demo", "Sample Donor — Sneha Joshi", "B+", "Sample Metro City", "31 Baner Road", "+91-98000-00004", 18.5600, 73.7860),
    ("donor.abneg@bloodnet.demo", "Sample Donor — Vikram Rao", "AB-", "Sample Metro City", "5 Camp Area", "+91-98000-00005", 18.5150, 73.8790),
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
    city, river, north, child, trauma = hospitals[:5]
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

    if len(hospitals) >= 7:
        mcbb, rrbb = hospitals[5], hospitals[6]
        _add_batch(db, mcbb.id, "O+", BloodComponent.PRBC, 36, 12)
        _add_batch(db, mcbb.id, "O-", BloodComponent.PRBC, 14, 7)
        _add_batch(db, mcbb.id, "A+", BloodComponent.PRBC, 24, 9)
        _add_batch(db, mcbb.id, "O+", BloodComponent.PLATELETS, 10, 3)
        _add_batch(db, mcbb.id, "AB+", BloodComponent.PLASMA, 18, 25)

        _add_batch(db, rrbb.id, "B+", BloodComponent.PRBC, 22, 10)
        _add_batch(db, rrbb.id, "B-", BloodComponent.PRBC, 9, 6)
        _add_batch(db, rrbb.id, "AB-", BloodComponent.PLASMA, 12, 18)
        _add_batch(db, rrbb.id, "O+", BloodComponent.WHOLE_BLOOD, 14, 30)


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
        for item in SAMPLE_BLOOD_BANKS:
            bank = Hospital(**item, is_sample=True, is_active=True)
            db.add(bank)
            db.flush()
            hospitals.append(bank)
        admin_user = User(
            email="admin@bloodnet.demo",
            full_name="Sample Central Administrator",
            hashed_password=password,
            role=UserRole.CENTRAL_ADMIN,
            hospital_id=None,
        )
        db.add_all(
            [
                admin_user,
                User(
                    email="hospital@citygeneral.demo",
                    full_name="Sample Hospital Administrator — City General",
                    hashed_password=password,
                    role=UserRole.HOSPITAL_ADMIN,
                    hospital_id=hospitals[0].id,
                ),
                User(
                    email="bloodbank@bloodnet.demo",
                    full_name="Sample Blood Bank Manager — Metro Central",
                    hashed_password=password,
                    role=UserRole.BLOOD_BANK_ADMIN,
                    hospital_id=hospitals[5].id,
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
        db.flush()

        donors: list[Donor] = []
        for idx, (email, full_name, bg, city, addr, phone, lat, lon) in enumerate(SAMPLE_DONORS):
            d_user = User(
                email=email,
                full_name=full_name,
                hashed_password=password,
                role=UserRole.DONOR,
                hospital_id=None,
            )
            db.add(d_user)
            db.flush()
            last_don = (date.today() - timedelta(days=120)) if idx == 0 else None
            donor = Donor(
                user_id=d_user.id,
                blood_group=bg,
                city=city,
                address=addr,
                phone=phone,
                latitude=lat,
                longitude=lon,
                is_available=True,
                last_donation_date=last_don,
                total_donations=2 if idx == 0 else 0,
                is_sample=True,
            )
            db.add(donor)
            db.flush()
            donors.append(donor)

        _seed_inventory(db, hospitals)
        _seed_demand(db, hospitals)

        # Seed a sample historical donation and active emergency request matched to sample donor
        db.add(
            DonationRecord(
                donor_id=donors[0].id,
                hospital_id=hospitals[5].id,
                blood_group=donors[0].blood_group,
                component=BloodComponent.WHOLE_BLOOD.value,
                units=1,
                donation_date=date.today() - timedelta(days=120),
                notes="SAMPLE past voluntary donation",
            )
        )
        sample_req = BloodRequest(
            requesting_hospital_id=hospitals[4].id,
            suggested_source_hospital_id=hospitals[5].id,
            blood_group="O-",
            component=BloodComponent.PRBC.value,
            units_requested=4,
            urgency="critical",
            status=RequestStatus.PENDING,
            notes="SAMPLE urgent trauma requirement",
            created_by=admin_user.id,
        )
        db.add(sample_req)
        db.flush()
        db.add(
            DonorMatch(
                request_id=sample_req.id,
                donor_id=donors[0].id,
                hospital_id=hospitals[4].id,
                blood_group="O-",
                component=BloodComponent.PRBC.value,
                distance_km=2.8,
                match_score=97.2,
                status=DonorMatchStatus.NOTIFIED.value,
            )
        )
        notify(
            db,
            "Urgent O- requirement nearby",
            f"A critical request for 4 units of O- prbc is active at {hospitals[4].name} (2.8 km away).",
            hospital_id=None,
            user_id=donors[0].user_id,
        )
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
