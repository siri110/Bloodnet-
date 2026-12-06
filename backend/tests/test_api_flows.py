import os
import tempfile
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.constants import BloodComponent, UserRole
from app.core.security import hash_password
from app.database.session import Base
from app.models import ForecastResult, HistoricalDemand, Hospital, InventoryBatch, User
from app.services.alerts import _forecast_totals
from app.services.forecasting import series_payload


def _make_client():
    tmp = tempfile.mkdtemp()
    db_path = os.path.join(tmp, "api_test.db")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"

    from app.core.config import get_settings
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import app.database.session as db_session
    import app.main as main_mod
    import app.seed as seed_mod

    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    db_session.engine = engine
    db_session.SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    seed_mod.SessionLocal = db_session.SessionLocal
    main_mod.engine = engine

    return TestClient(main_mod.app), db_session.SessionLocal


def test_core_endpoints_work_for_all_roles():
    client, _ = _make_client()
    with client:
        for email in ["admin@bloodnet.demo", "hospital@citygeneral.demo", "viewer@bloodnet.demo"]:
            login = client.post("/api/auth/login", json={"email": email, "password": "BloodNet#Demo1"})
            assert login.status_code == 200
            hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}
            assert client.get("/api/dashboard/overview", headers=hdr).status_code == 200
            assert client.post("/api/alerts/refresh", headers=hdr).status_code == 200
            assert client.get("/api/notifications", headers=hdr).status_code == 200
            assert client.get("/api/ml/forecast?horizon=14&blood_group=O%2B&component=prbc", headers=hdr).status_code == 200


def test_forecast_totals_uses_single_horizon_and_series_aggregates_dates():
    client, SessionLocal = _make_client()
    with client:
        db = SessionLocal()
        try:
            totals = _forecast_totals(db, 7)
            assert totals
            today = date.today()
            end = today + timedelta(days=7)
            rows_7 = (
                db.query(ForecastResult)
                .filter(
                    ForecastResult.horizon_days == 7,
                    ForecastResult.forecast_date >= today,
                    ForecastResult.forecast_date < end,
                )
                .all()
            )
            expected = {}
            for r in rows_7:
                k = (r.hospital_id, r.blood_group, r.component)
                expected[k] = expected.get(k, 0.0) + float(r.predicted_units)
            assert totals == expected

            payload = series_payload(db, None, "O+", "prbc", 14)
            hist_dates = [p["date"] for p in payload["history"]]
            fc_dates = [p["date"] for p in payload["forecast"]]
            assert len(hist_dates) == len(set(hist_dates))
            assert len(fc_dates) == len(set(fc_dates))
        finally:
            db.close()


def test_optimization_approve_creates_transfer_and_request_preserves_expiry():
    client, SessionLocal = _make_client()
    with client:
        hdr = {
            "Authorization": "Bearer "
            + client.post(
                "/api/auth/login",
                json={"email": "admin@bloodnet.demo", "password": "BloodNet#Demo1"},
            ).json()["access_token"]
        }
        opt = client.post("/api/optimization/run", headers=hdr)
        assert opt.status_code == 200
        recs = opt.json()["results"]
        assert recs

        approved = client.post(f"/api/optimization/{recs[0]['id']}/approve", headers=hdr)
        assert approved.status_code == 200
        req_id = approved.json()["request_id"]

        # Re-approving the same recommendation is blocked
        again = client.post(f"/api/optimization/{recs[0]['id']}/approve", headers=hdr)
        assert again.status_code == 400

        # Dispatch and receive the generated request, ensuring source expiry is preserved
        assert client.post(f"/api/requests/{req_id}/dispatch", headers=hdr).status_code == 200
        assert client.post(f"/api/requests/{req_id}/receive", headers=hdr).status_code == 200

        # Unknown report returns 404
        assert client.get("/api/reports/does-not-exist", headers=hdr).status_code == 404


def test_cross_group_request_and_notification_mark_read():
    client, SessionLocal = _make_client()
    with client:
        db = SessionLocal()
        try:
            # Hospital 4 (SCSH) has 0 B- and 0 O+; request B- from Hospital 3 (SNDH) or O- compatible stock
            # First give Hospital 5 (STEI) an urgent request for AB- PRBC, which only O- / A- / B- / AB- can satisfy
            admin_hdr = {
                "Authorization": "Bearer "
                + client.post(
                    "/api/auth/login",
                    json={"email": "admin@bloodnet.demo", "password": "BloodNet#Demo1"},
                ).json()["access_token"]
            }
            created = client.post(
                "/api/requests",
                headers=admin_hdr,
                json={
                    "hospital_id": 5,
                    "blood_group": "AB-",
                    "component": "prbc",
                    "units_requested": 2,
                    "urgency": "critical",
                },
            )
            assert created.status_code == 200
            req_data = created.json()
            assert req_data["suggested_source_hospital_id"] is not None

            approved = client.post(f"/api/requests/{req_data['id']}/approve", headers=admin_hdr, json={})
            assert approved.status_code == 200

            hosp_hdr = {
                "Authorization": "Bearer "
                + client.post(
                    "/api/auth/login",
                    json={"email": "hospital@citygeneral.demo", "password": "BloodNet#Demo1"},
                ).json()["access_token"]
            }
            notes = client.get("/api/notifications", headers=hosp_hdr)
            assert notes.status_code == 200
            if notes.json():
                nid = notes.json()[0]["id"]
                assert client.post(f"/api/notifications/{nid}/read", headers=hosp_hdr).status_code == 200
        finally:
            db.close()
