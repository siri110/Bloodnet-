from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.constants import BloodComponent, BloodGroup, TransactionType, UserRole
from app.core.security import hash_password
from app.database.session import Base
from app.models import Hospital, InventoryBatch, User
from app.services.inventory import issue_stock, receive_stock, remaining_shelf_life, usable_units


def _session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    hospital = Hospital(
        code="T1",
        name="Test Hospital",
        address="x",
        city="Sample Metro City",
        contact_phone="0",
        contact_email="t@t.sample",
        latitude=18.5,
        longitude=73.8,
        min_reserve_units=2,
        priority=1,
        is_sample=True,
    )
    db.add(hospital)
    db.flush()
    user = User(
        email="t@t.sample",
        full_name="Tester",
        hashed_password=hash_password("x"),
        role=UserRole.HOSPITAL_ADMIN,
        hospital_id=hospital.id,
    )
    db.add(user)
    db.commit()
    return db, hospital, user


def test_fefo_issues_earliest_expiry_first():
    db, hospital, user = _session()
    later = receive_stock(
        db,
        hospital_id=hospital.id,
        blood_group="O+",
        component=BloodComponent.PRBC,
        units=5,
        collection_date=date.today() - timedelta(days=2),
        expiry_date=date.today() + timedelta(days=30),
        user=user,
    )
    sooner = receive_stock(
        db,
        hospital_id=hospital.id,
        blood_group="O+",
        component=BloodComponent.PRBC,
        units=5,
        collection_date=date.today() - timedelta(days=10),
        expiry_date=date.today() + timedelta(days=8),
        user=user,
    )
    issue_stock(db, hospital_id=hospital.id, blood_group="O+", component=BloodComponent.PRBC, units=6, user=user)
    db.refresh(sooner)
    db.refresh(later)
    assert sooner.units == 0
    assert later.units == 4


def test_issue_cannot_go_negative():
    db, hospital, user = _session()
    receive_stock(
        db,
        hospital_id=hospital.id,
        blood_group="A+",
        component=BloodComponent.PLATELETS,
        units=2,
        collection_date=date.today(),
        expiry_date=date.today() + timedelta(days=4),
        user=user,
    )
    try:
        issue_stock(db, hospital_id=hospital.id, blood_group="A+", component=BloodComponent.PLATELETS, units=5, user=user)
        assert False, "should have raised"
    except Exception as exc:
        assert "Insufficient" in str(exc.detail)


def test_component_shelf_life_differs():
    assert remaining_shelf_life(date.today() + timedelta(days=5)) == 5
    from app.core.constants import SHELF_LIFE_DAYS

    assert SHELF_LIFE_DAYS[BloodComponent.PLATELETS] != SHELF_LIFE_DAYS[BloodComponent.PRBC]
    assert SHELF_LIFE_DAYS[BloodComponent.PLASMA] > SHELF_LIFE_DAYS[BloodComponent.WHOLE_BLOOD]
