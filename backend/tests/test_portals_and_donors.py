from tests.test_api_flows import _make_client


def _login(client, email: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": "BloodNet#Demo1"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_donor_registration_matching_accept_and_complete():
    client, _ = _make_client()
    with client:
        # Register a brand-new O- donor
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "newdonor@bloodnet.test",
                "password": "StrongPass#1",
                "full_name": "Test Donor One",
                "blood_group": "O-",
                "city": "Sample Metro City",
                "address": "10 Main St",
                "phone": "+91-99999-11111",
                "latitude": 18.5100,
                "longitude": 73.8600,
                "is_available": True,
            },
        )
        assert reg.status_code == 200, reg.text
        donor_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        profile = client.get("/api/donors/me", headers=donor_hdr)
        assert profile.status_code == 200
        assert profile.json()["blood_group"] == "O-"
        assert profile.json()["is_eligible"] is True

        # Hospital raises a request large enough that no single facility covers it -> triggers donor match
        admin_hdr = _login(client, "admin@bloodnet.demo")
        req = client.post(
            "/api/requests",
            headers=admin_hdr,
            json={
                "hospital_id": 5,
                "blood_group": "O-",
                "component": "prbc",
                "units_requested": 100,
                "urgency": "critical",
                "notes": "Mass trauma shortage",
            },
        )
        assert req.status_code == 200, req.text
        req_id = req.json()["id"]

        matches = client.get(f"/api/donors/request/{req_id}/matches", headers=admin_hdr)
        assert matches.status_code == 200
        assert len(matches.json()) >= 1

        # New donor should see the matched request in /api/donors/me/matches
        my_matches = client.get("/api/donors/me/matches", headers=donor_hdr)
        assert my_matches.status_code == 200
        match_row = next(m for m in my_matches.json() if m["request_id"] == req_id)

        # Donor accepts the match
        resp = client.post(
            f"/api/donors/matches/{match_row['id']}/respond",
            headers=donor_hdr,
            json={"decision": "accepted"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "accepted"

        # Facility/admin completes donation -> updates donation history, cooldown, and adds 1 unit to stock
        done = client.post(f"/api/donors/matches/{match_row['id']}/complete", headers=admin_hdr)
        assert done.status_code == 200
        assert done.json()["status"] == "completed"

        updated_profile = client.get("/api/donors/me", headers=donor_hdr).json()
        assert updated_profile["total_donations"] == 1
        assert updated_profile["is_eligible"] is False
        assert updated_profile["days_until_eligible"] == 90

        history = client.get("/api/donors/me/donations", headers=donor_hdr).json()
        assert len(history) == 1
        assert history[0]["request_id"] == req_id


def test_blood_bank_transfers_location_risk_and_eraktkosh_upload():
    client, _ = _make_client()
    with client:
        bank_hdr = _login(client, "bloodbank@bloodnet.demo")
        hosp_hdr = _login(client, "hospital@citygeneral.demo")
        admin_hdr = _login(client, "admin@bloodnet.demo")

        # Dashboard exposes blood banks, donors, and active transfers
        ov = client.get("/api/dashboard/overview", headers=admin_hdr)
        assert ov.status_code == 200
        ov_data = ov.json()
        assert ov_data["total_hospitals"] == 5
        assert ov_data["total_blood_banks"] == 2
        assert ov_data["total_donors"] >= 5

        # City General requests AB+ plasma; approve from Blood Bank 6 (MCBB) and track via /api/transfers
        created = client.post(
            "/api/requests",
            headers=hosp_hdr,
            json={"blood_group": "AB+", "component": "plasma", "units_requested": 3, "urgency": "urgent"},
        )
        assert created.status_code == 200
        req_id = created.json()["id"]

        approved = client.post(
            f"/api/requests/{req_id}/approve",
            headers=bank_hdr,
            json={"source_hospital_id": 6},
        )
        assert approved.status_code == 200, approved.text

        outgoing = client.get("/api/transfers?direction=outgoing", headers=bank_hdr)
        assert outgoing.status_code == 200
        transfer = next(t for t in outgoing.json() if t["request_id"] == req_id)

        dispatched = client.post(f"/api/transfers/{transfer['id']}/dispatch", headers=bank_hdr)
        assert dispatched.status_code == 200
        assert dispatched.json()["status"] == "in_transit"

        received = client.post(f"/api/transfers/{transfer['id']}/receive", headers=hosp_hdr)
        assert received.status_code == 200
        assert received.json()["status"] == "received"

        # Proactive alerts & location risk
        refreshed = client.post("/api/alerts/refresh", headers=admin_hdr)
        assert refreshed.status_code == 200
        risks = client.get("/api/alerts/location-risk", headers=admin_hdr)
        assert risks.status_code == 200
        assert len(risks.json()) >= 1
        assert risks.json()[0]["city"] == "Sample Metro City"

        # e-RaktKosh column alias CSV upload works
        csv_bytes = (
            b"record_date,hospital_id,blood_bank_name,blood_group,component,issued_units\n"
            b"2026-11-01,6,Sample Metro Central Blood Bank,O+,prbc,5\n"
        )
        up = client.post(
            "/api/ml/upload",
            headers=bank_hdr,
            files={"file": ("eraktkosh.csv", csv_bytes, "text/csv")},
        )
        assert up.status_code == 200
        assert up.json()["rows_ingested"] == 1

        # Admin can create a new blood bank facility
        new_bank = client.post(
            "/api/hospitals",
            headers=admin_hdr,
            json={
                "code": "NBB1",
                "name": "Northside Blood Bank",
                "address": "100 North Ave",
                "city": "Sample Metro City",
                "contact_phone": "+91-020-555-0999",
                "contact_email": "nbb@bloodnet.test",
                "latitude": 18.57,
                "longitude": 73.81,
                "min_reserve_units": 6,
                "priority": 3,
                "facility_type": "blood_bank",
            },
        )
        assert new_bank.status_code == 200
        assert new_bank.json()["facility_type"] == "blood_bank"
