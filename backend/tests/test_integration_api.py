"""End-to-end integration tests: unified auth, department permissions and live AI data flow."""
import json

import pytest

pytestmark = pytest.mark.usefixtures("clean_db")

ADMIN_EMAIL = "admin@aegis.test"
ADMIN_PASSWORD = "AdminPass123!"


def register(client, *, name, email, password="Passw0rd!234", account_type="citizen", department=None, role=None):
    body = {
        "name": name, "email": email, "phone": "+91 98765 43210", "password": password,
        "accountType": account_type,
    }
    if account_type == "department":
        body.update({
            "department": department, "departmentRole": role,
            "organization": "AEGIS Unit", "location": "Nashik / Maharashtra",
        })
    return client.post("/api/v1/auth/register", json=body)


def login(client, email, password=ADMIN_PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(client):
    res = login(client, ADMIN_EMAIL)
    assert res.status_code == 200, res.text
    return bearer(res.json()["token"])


def provision_department_user(client, admin_headers, *, name, email, department, role):
    res = register(client, name=name, email=email, account_type="department", department=department, role=role)
    assert res.status_code == 201, res.text
    assert res.json()["pending"] is True
    # login is blocked while pending
    assert login(client, email).status_code == 403
    pending = client.get("/api/v1/auth/verification-requests", headers=admin_headers)
    assert pending.status_code == 200
    request = next((r for r in pending.json()["requests"] if r["email"] == email), None)
    assert request is not None
    decided = client.post(
        f"/api/v1/auth/verification-requests/{request['id']}/decide",
        json={"decision": "Approved"}, headers=admin_headers,
    )
    assert decided.status_code == 200, decided.text
    ok = login(client, email, "Passw0rd!234")
    assert ok.status_code == 200, ok.text
    return bearer(ok.json()["token"]), ok.json()["user"]


# ---------------------------------------------------------------------------
# Authentication and hierarchy
# ---------------------------------------------------------------------------
def test_registration_login_profile_and_duplicate_email(client):
    r = register(client, name="Asha Patil", email="asha@example.com")
    assert r.status_code == 201
    data = r.json()
    assert data["user"]["role"] == "citizen" and data["token"]
    assert register(client, name="Asha Patil", email="asha@example.com").status_code == 409
    assert login(client, "asha@example.com", "wrong-password").status_code == 401
    assert login(client, "nobody@example.com").status_code == 401
    headers = bearer(data["token"])
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["user"]["email"] == "asha@example.com"
    upd = client.patch("/api/v1/auth/profile", json={"name": "Asha P.", "phone": "+91 90000 00000"}, headers=headers)
    assert upd.status_code == 200 and upd.json()["user"]["name"] == "Asha P."
    assert client.get("/api/v1/auth/me", headers=bearer(upd.json()["token"])).json()["user"]["name"] == "Asha P."


def test_department_registration_requires_hierarchical_approval(client, admin_headers):
    # State Admin is approved by National Admin, not by Super Admin through a lower role
    state_headers, state_user = provision_department_user(
        client, admin_headers, name="State Officer", email="state@example.com",
        department="Administration", role="State Admin",
    )
    assert state_user["departmentRole"] == "State Admin"
    # Rescue Team Member must be approved by a Rescue Team Head - create both
    team_head_headers, _ = provision_department_user(
        client, admin_headers, name="Rescue Head", email="rhead@example.com",
        department="Rescue", role="Rescue Team Head",
    )
    reg = register(client, name="Rescue Member", email="rmember@example.com",
                   account_type="department", department="Rescue", role="Rescue Team Member")
    assert reg.status_code == 201
    member_request = next(
        r for r in client.get("/api/v1/auth/verification-requests", headers=team_head_headers).json()["requests"]
        if r["email"] == "rmember@example.com"
    )
    # A Food & Resources head cannot review a Rescue request.
    food_headers, _ = provision_department_user(
        client, admin_headers, name="Food Head", email="fhead@example.com",
        department="Food & Resources", role="Food & Resources Department Head",
    )
    denied = client.post(
        f"/api/v1/auth/verification-requests/{member_request['id']}/decide",
        json={"decision": "Approved"}, headers=food_headers,
    )
    assert denied.status_code == 403
    approved = client.post(
        f"/api/v1/auth/verification-requests/{member_request['id']}/decide",
        json={"decision": "Approved"}, headers=team_head_headers,
    )
    assert approved.status_code == 200
    assert login(client, "rmember@example.com", "Passw0rd!234").status_code == 200


def test_invalid_registration_is_rejected(client):
    assert register(client, name="X", email="bad", account_type="citizen").status_code == 422
    assert register(client, name="Too Short Pass", email="ok@example.com", password="short").status_code == 422
    assert register(client, name="No Dept", email="d@example.com", account_type="department",
                    department="Unknown", role="X").status_code == 422


def test_ai_endpoints_require_authentication(client, admin_headers):
    paths = [
        "/api/v1/admin/ai/summary", "/api/v1/resources/ai/summary", "/api/v1/rescue/ai/summary",
        "/api/v1/security/ai/summary", "/api/v1/medical/ai/overview",
        "/api/v1/victim/assistant/suggestions",
    ]
    for path in paths:
        assert client.get(path).status_code == 401, path
        assert client.get(path, headers=bearer("garbage")).status_code == 401, path
    # service token may trigger events only, never read data
    assert client.get("/api/v1/medical/ai/overview", headers={"X-AEGIS-Service-Token": "svc-secret"}).status_code == 403
    assert client.post("/api/v1/victim/assistant/events", headers={"X-AEGIS-Service-Token": "svc-secret"}, json={
        "event_id": "EVT-1", "event_type": "OFFICIAL_ALERT_ISSUED", "victim_id": "nobody", "language": "en"
    }).status_code == 200


def test_department_permissions_matrix(client, admin_headers):
    rescue_headers, _ = provision_department_user(client, admin_headers, name="Rescue User", email="rescue@example.com",
                                                  department="Rescue", role="Rescue Department Head")
    food_headers, _ = provision_department_user(client, admin_headers, name="Food User", email="food@example.com",
                                                department="Food & Resources", role="Food & Resources Department Head")
    medical_headers, _ = provision_department_user(client, admin_headers, name="Med User", email="med@example.com",
                                                   department="Medical", role="Medical Department Head")
    security_headers, _ = provision_department_user(client, admin_headers, name="Sec User", email="sec@example.com",
                                                    department="Security", role="Security Department Head")
    admin_dept_headers, _ = provision_department_user(client, admin_headers, name="State Admin", email="stateadmin@example.com",
                                                      department="Administration", role="State Admin")
    citizen = register(client, name="Citizen", email="citizen@example.com").json()
    citizen_headers = bearer(citizen["token"])

    endpoints = {
        "admin": ("/api/v1/admin/ai/summary", admin_headers, admin_dept_headers),
        "food": ("/api/v1/resources/ai/summary", food_headers, None),
        "rescue": ("/api/v1/rescue/ai/summary", rescue_headers, None),
        "security": ("/api/v1/security/ai/summary", security_headers, None),
        "medical": ("/api/v1/medical/ai/overview", medical_headers, None),
    }
    own_headers = {
        "admin": [admin_headers, admin_dept_headers],
        "food": [food_headers], "rescue": [rescue_headers], "security": [security_headers], "medical": [medical_headers],
    }
    for module, (path, _, _) in endpoints.items():
        for other, headers_list in own_headers.items():
            if other == module:
                continue
            for headers in headers_list:
                expected = 200 if headers is admin_headers else 403  # Super Admin has oversight across departments
                assert client.get(path, headers=headers).status_code == expected, f"{other} access to {module}"
        assert client.get(path, headers=citizen_headers).status_code == 403, module
        for headers in own_headers[module]:
            assert client.get(path, headers=headers).status_code == 200, f"{module} own access"

    # Medical writers depend on role; admins are read-only.
    assert client.post("/api/v1/medical/hospitals", json={"name": "H"}, headers=admin_headers).status_code == 403
    assert client.post("/api/v1/medical/hospitals", json={"name": "H"}, headers=medical_headers).status_code == 201

    # Operational records: department scope and staff-only.
    assert client.get("/api/v1/operations/rescue/teams").status_code == 401
    assert client.get("/api/v1/operations/rescue/teams", headers=citizen_headers).status_code == 403
    assert client.get("/api/v1/operations/rescue/teams", headers=food_headers).status_code == 403
    assert client.get("/api/v1/operations/rescue/teams", headers=rescue_headers).status_code == 200
    assert client.get("/api/v1/admin/teams", headers=rescue_headers).status_code == 200
    assert client.get("/api/v1/admin/teams", headers=citizen_headers).status_code == 403


# ---------------------------------------------------------------------------
# End-to-end data flow through every module
# ---------------------------------------------------------------------------
def _seed_operational_data(client, headers_by_department, admin_headers, citizen):
    citizen_id = citizen["user"]["id"]
    incident = client.post("/api/v1/incidents", json={
        "title": "Flood in Godavari bridge area",
        "description": "Two people are trapped on a roof. Family needs drinking water, food packets and blankets. "
                       "An injured person is bleeding heavily.",
        "category": "Flood", "hazard_type": "flood", "severity": "Critical",
        "latitude": 20.005, "longitude": 73.79, "address": "Godavari Bridge, Nashik", "reporter_id": citizen_id,
    })
    assert incident.status_code == 201, incident.text
    incident_id = incident.json()["incident"]["incident_id"]

    sos = client.post("/api/v1/sos", json={
        "latitude": 20.01, "longitude": 73.80, "description": "Trapped family on terrace, flooded house",
        "emergency_type": "Flood", "reporter_id": citizen_id,
    })
    assert sos.status_code == 201, sos.text

    fam = client.post("/api/v1/family-assistance", json={
        "requester_id": citizen_id, "full_name": "Asha Patil", "contact": "+91 98765 43210",
        "person_name": "Ravi Patil", "last_seen": "Godavari Bridge, Nashik", "description": "Separated during evacuation",
    })
    assert fam.status_code == 201, fam.text

    def op(dept, resource, body):
        res = client.post(f"/api/v1/operations/{dept}/{resource}", json=body, headers=headers_by_department[dept])
        assert res.status_code == 201, (dept, resource, res.text)
        return res.json()["record"]

    # Food & Resources records
    op("food-resources", "inventory", {
        "title": "Drinking water stock", "status": "Available", "location": "Nashik Central Warehouse",
        "data": {"category": "water", "quantity_available": 500, "unit": "litres",
                 "warehouse_name": "Nashik Central Warehouse", "last_updated": "2026-12-19T00:00:00Z",
                 "verified": True, "latitude": 20.01, "longitude": 73.78},
    })
    op("food-resources", "inventory", {
        "title": "Food packets stock", "status": "Available", "location": "Nashik Central Warehouse",
        "data": {"category": "food", "quantity_available": 200, "warehouse_name": "Nashik Central Warehouse",
                 "last_updated": "2026-12-19T00:00:00Z", "verified": False},
    })
    op("food-resources", "requests", {
        "title": "Food packets needed at Godavari Bridge camp", "status": "Open", "priority": "High",
        "location": "Godavari Bridge, Nashik", "incident_id": incident_id,
        "data": {"category": "food", "quantity_requested": 150, "urgency": "High",
                 "latitude": 20.005, "longitude": 73.79},
    })
    op("food-resources", "distributions", {
        "title": "Water distribution to relief camp", "status": "Dispatched", "location": "Godavari Bridge, Nashik",
        "data": {"category": "water", "quantity_allocated": 100, "quantity_dispatched": 100, "quantity_delivered": 0},
    })
    op("food-resources", "deliveries", {
        "title": "Food delivery to Godavari Bridge", "status": "Dispatched", "location": "Godavari Bridge, Nashik",
        "data": {"category": "food", "quantity_delivered": 50},
    })
    op("rescue", "coordination-requests", {
        "title": "Crowd cordon support at evacuation staging area", "status": "Open",
        "data": {"from_department": "Rescue", "to_department": "Security", "need_type": "crowd_control", "details": "Cordon support"},
    })
    op("food-resources", "coordination-requests", {
        "title": "Boats required for food delivery", "status": "Open",
        "data": {"from_department": "Food & Resources", "to_department": "Rescue", "need_type": "boat", "quantity": 2,
                 "category": "food", "details": "Waterlogged access route"},
    })
    # Rescue team + field update
    op("rescue", "teams", {
        "title": "Boat Unit 1", "status": "Available", "location": "Nashik",
        "data": {"team_name": "Boat Unit 1", "capabilities": ["water_rescue"], "latitude": 20.01, "longitude": 73.79},
    })
    op("rescue", "field-updates", {
        "title": "Team approaching Godavari Bridge", "status": "In Progress", "incident_id": incident_id,
        "data": {"note": "Boat launched", "team_label": "Boat Unit 1"},
    })
    # Security evacuation notice + task
    op("security", "evacuations", {
        "title": "Evacuate low-lying Godavari wards", "status": "Active", "location": "Godavari ward 4",
        "data": {"shelter": "Civic Centre Relief Camp", "instruction": "Move to higher ground"},
    })
    op("security", "assignments", {
        "title": "Cordon at bridge approach", "status": "Pending", "incident_id": incident_id,
        "data": {"notes": "Standby at bridge"},
    })

    # Medical registry (domain tables)
    med = headers_by_department["medical"]
    hospital = client.post("/api/v1/medical/hospitals", json={
        "name": "Nashik Civil Hospital", "district": "Nashik", "total_beds": 300, "icu_beds": 20,
        "latitude": 20.0, "longitude": 73.78,
    }, headers=med)
    assert hospital.status_code == 201, hospital.text
    hospital_id = hospital.json()["hospital"]["hospital_id"]
    assert client.post(f"/api/v1/medical/hospitals/{hospital_id}/availability", json={
        "status": "Limited", "beds_available": 12, "icu_available": 2, "verified": True,
    }, headers=med).status_code == 201
    assert client.post("/api/v1/medical/ambulances", json={
        "callsign": "AMB-1", "status": "Available", "latitude": 20.01, "longitude": 73.79,
    }, headers=med).status_code == 201
    assert client.post("/api/v1/medical/resources", json={
        "name": "Oxygen cylinders", "category": "Oxygen", "quantity_available": 3, "minimum_required": 10,
    }, headers=med).status_code == 201

    return incident_id


def test_live_data_flow_through_all_ai_modules(client, admin_headers):
    rescue_headers, _ = provision_department_user(client, admin_headers, name="Rescue User", email="r@example.com",
                                                  department="Rescue", role="Rescue Department Head")
    food_headers, _ = provision_department_user(client, admin_headers, name="Food User", email="f@example.com",
                                                department="Food & Resources", role="Food & Resources Department Head")
    medical_headers, _ = provision_department_user(client, admin_headers, name="Med User", email="m@example.com",
                                                   department="Medical", role="Medical Department Head")
    security_headers, _ = provision_department_user(client, admin_headers, name="Sec User", email="s@example.com",
                                                    department="Security", role="Security Department Head")
    admin_dept_headers, _ = provision_department_user(client, admin_headers, name="State Admin", email="sa@example.com",
                                                      department="Administration", role="State Admin")
    citizen = register(client, name="Citizen One", email="c1@example.com").json()
    citizen_headers = bearer(citizen["token"])

    headers_by_department = {
        "rescue": rescue_headers, "food-resources": food_headers,
        "medical": medical_headers, "security": security_headers, "administration": admin_dept_headers,
    }
    incident_id = _seed_operational_data(client, headers_by_department, admin_headers, citizen)

    # --- Administration AI ---
    admin_res = client.get("/api/v1/admin/ai/summary", headers=admin_dept_headers)
    assert admin_res.status_code == 200, admin_res.text
    admin_ai = admin_res.json()["intelligence"]
    assert admin_ai["total_unique_incidents"] >= 1
    assert admin_ai["total_sos_reports"] >= 1
    assert admin_ai["department_summaries"]["medical"]["status"] == "connected"
    assert admin_ai["department_summaries"]["food_resources"]["status"] == "connected"
    assert admin_ai["department_summaries"]["rescue"]["status"] == "connected"
    assert admin_ai["department_summaries"]["security"]["status"] == "connected"
    # No bundled sample output is shipped; satellite intelligence appears only after a real run.
    assert admin_ai["satellite_summary"]["available"] is False
    assert admin_ai["satellite_summary"]["count"] == 0
    assert admin_res.json()["meta"]["data_source_detail"] == "aegis_postgresql"
    # AI never issues assignments or dispatches
    assert "never" in admin_ai["disclaimer"].lower()
    chat = client.post("/api/v1/admin/ai/chat", json={"question": "What are the top priorities?"}, headers=admin_dept_headers)
    assert chat.status_code == 200 and chat.json()["answer"]
    assert client.post("/api/v1/admin/ai/chat", json={"question": "  "}, headers=admin_dept_headers).status_code >= 400

    # --- Rescue AI ---
    rescue_res = client.get("/api/v1/rescue/ai/summary", headers=rescue_headers)
    assert rescue_res.status_code == 200, rescue_res.text
    rescue_ai = rescue_res.json()["intelligence"]
    assert rescue_ai["data_source"] == "aegis_postgresql"
    assert rescue_ai["total_incidents_analyzed"] >= 2
    assert rescue_ai["priority_queue"], "incidents should be prioritised from live data"
    assert rescue_ai["category_counts"]
    matches = rescue_ai.get("suggested_team_matches") or []
    assert any(m.get("suggested_team_id") for m in matches), "Boat Unit 1 should be suggested, never assigned"
    assert all(m.get("autonomous_dispatch") is False for m in matches if "autonomous_dispatch" in m)
    rescue_chat = client.post("/api/v1/rescue/ai/analyze", json={"victim_reports": []}, headers=rescue_headers)
    assert rescue_chat.status_code == 200

    # --- Food & Resources AI ---
    food_res = client.get("/api/v1/resources/ai/summary", headers=food_headers)
    assert food_res.status_code == 200, food_res.text
    food_ai = food_res.json()["analysis"]
    assert food_ai["data_status"] in ("ok", "partial")
    assert food_ai["available_inventory"], "inventory rows must come from live department records"
    assert food_ai["total_reported_demand"].get("food", 0) >= 150
    assert food_ai["shortages_and_surplus"]
    allocations = food_ai.get("suggested_allocations") or []
    assert allocations and all(a.get("requires_officer_approval", True) for a in allocations)
    food_chat = client.post("/api/v1/resources/ai/chat", json={"question": "Which items are short?"}, headers=food_headers)
    assert food_chat.status_code == 200 and food_chat.json()["answer"]

    # --- Security AI ---
    security_res = client.get("/api/v1/security/ai/summary", headers=security_headers)
    assert security_res.status_code == 200, security_res.text
    security_ai = security_res.json()["intelligence"]
    assert security_ai["input_source"] == "aegis_database"
    assert security_ai["total_incidents_analyzed"] >= 2
    assert security_ai["situation_report"]
    assert security_ai["sources"]["database"]["status"] == "ok"

    # --- Medical AI ---
    med_res = client.get("/api/v1/medical/ai/overview", headers=medical_headers)
    assert med_res.status_code == 200, med_res.text
    med_summary = med_res.json()["summary"]
    assert med_summary["overview"]["open_flagged_requests"] >= 1
    assert med_summary["capacity"]["hospitals"]["registered"] == 1
    med_report = client.get("/api/v1/medical/ai/report", headers=medical_headers)
    assert med_report.status_code == 200 and "decision support" in med_report.json()["report"].lower()

    # --- Victim Proactive AI Assistant ---
    suggestions = client.get("/api/v1/victim/assistant/suggestions", headers=citizen_headers)
    assert suggestions.status_code == 200, suggestions.text
    items = suggestions.json()["suggestions"]
    assert len(items) >= 2  # SOS_SUBMITTED + REPORT_SUBMITTED (+ family update)
    first = items[0]
    assert first["victim_id"] == citizen["user"]["id"]
    marked = client.post("/api/v1/victim/assistant/suggestions/read",
                         json={"suggestion_id": first["suggestion_id"]}, headers=citizen_headers)
    assert marked.status_code == 200 and marked.json()["suggestion"]["read_status"] is True
    chat = client.post("/api/v1/victim/assistant/chat",
                       json={"message": "What if my phone battery is running low?", "language": "en"}, headers=citizen_headers)
    assert chat.status_code == 200 and "battery" in chat.json()["answer"].lower()
    history = client.get("/api/v1/victim/assistant/chat/history", headers=citizen_headers)
    assert history.status_code == 200 and len(history.json()["history"]) == 2
    # Another citizen cannot see these suggestions.
    other = register(client, name="Citizen Two", email="c2@example.com").json()
    other_items = client.get("/api/v1/victim/assistant/suggestions", headers=bearer(other["token"])).json()["suggestions"]
    assert other_items == []

    # --- Incident status change feeds notifications, audit and victim updates ---
    patch = client.patch(f"/api/v1/incidents/{incident_id}/status",
                         json={"status": "Assigned", "actor_id": "ignored", "note": "Rescue assigned"}, headers=rescue_headers)
    assert patch.status_code == 200, patch.text
    updated = client.get("/api/v1/victim/assistant/suggestions", headers=citizen_headers).json()["suggestions"]
    assert any(s.get("event_type") == "REPORT_STATUS_CHANGED" for s in updated)
    audit = client.get("/api/v1/admin/audit-logs", headers=admin_dept_headers)
    assert audit.status_code == 200 and audit.json()["count"] >= 1


def test_error_contracts_are_machine_readable(client, admin_headers):
    missing = client.get("/api/v1/admin/ai/summary")
    body = missing.json()
    assert body["success"] is False and isinstance(body["error"], str) and body["detail"]
    validation = client.post("/api/v1/admin/ai/chat", json={}, headers=admin_headers)
    assert validation.status_code == 422
    vb = validation.json()
    assert vb["success"] is False and vb["error"] and isinstance(vb["detail"], list)

    rescue_headers, _ = provision_department_user(client, admin_headers, name="Rescue User", email="r2@example.com",
                                                  department="Rescue", role="Rescue Department Head")
    bad = client.post("/api/v1/rescue/ai/analyze",
                      json={"victim_reports": [{"incident_id": "BAD", "trapped_persons": -2}]}, headers=rescue_headers)
    assert bad.status_code == 400 and bad.json()["success"] is False and bad.json()["error"]
    wrong_method = client.delete("/api/v1/admin/ai/summary", headers=admin_headers)
    assert wrong_method.status_code == 405 and wrong_method.json()["success"] is False


def test_public_feeds_are_safe_and_live(client, admin_headers):
    citizen = register(client, name="Public Citizen", email="pub@example.com").json()
    incident = client.post("/api/v1/incidents", json={
        "title": "Private title with phone 9876543210", "description": "Call 9876543210, victim at Secret Lane 5",
        "category": "Flood", "hazard_type": "flood", "severity": "Critical",
        "latitude": 20.00512, "longitude": 73.79012, "address": "Secret Lane 5", "reporter_id": citizen["user"]["id"],
    }).json()["incident"]
    # A brand-new unreviewed report is not published publicly.
    assert client.get("/api/v1/public/incidents").json()["incidents"] == []
    # Once an officer verifies it, a privacy-safe public marker appears.
    assert client.patch(f"/api/v1/incidents/{incident['incident_id']}/status",
                        json={"status": "Verified"}, headers=bearer(citizen["token"])).status_code == 403
    assert client.patch(f"/api/v1/incidents/{incident['incident_id']}/status",
                        json={"status": "Verified"}, headers=admin_headers).status_code == 200
    listed = client.get("/api/v1/public/incidents").json()["incidents"]
    assert len(listed) == 1
    item = listed[0]
    assert item["incident_id"] == incident["incident_id"] and item["approximate"] is True
    blob = json.dumps(item)
    assert "Secret Lane" not in blob and "9876543210" not in blob and "Private title" not in blob
    assert item["latitude"] == 20.01 and item["longitude"] == 73.79

    # Relief centre feed reads active evacuation/shelter records.
    assert client.get("/api/v1/public/relief-centres").json()["centres"] == []
    sec_headers, _ = provision_department_user(client, admin_headers, name="Sec Relief", email="srel@example.com",
                                               department="Security", role="Security Department Head")
    res = client.post("/api/v1/operations/security/evacuations", headers=sec_headers, json={
        "title": "Shelter opened", "status": "Active", "location": "Civic Centre, Nashik",
        "data": {"shelter": "Civic Centre Relief Camp", "contact_phone": "+91 253 000 0000"},
    })
    assert res.status_code == 201, res.text
    centres = client.get("/api/v1/public/relief-centres").json()["centres"]
    assert len(centres) == 1 and centres[0]["name"] == "Civic Centre Relief Camp"

    # Sensitive internal reads require staff authentication.
    assert client.get("/api/v1/incidents").status_code == 401
    assert client.get(f"/api/v1/incidents/{incident['incident_id']}").status_code == 401
    assert client.get("/api/v1/sos").status_code == 401
    assert client.get("/api/v1/sos", headers=bearer(citizen["token"])).status_code == 403
    assert client.get("/api/v1/sos", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/notifications").status_code == 401
    assert client.get("/api/v1/notifications", headers=admin_headers).status_code == 200

    # Announcements: staff publish, the public feed lists them.
    assert client.post("/api/v1/admin/announcements", json={"title": "Alert", "body": "Move to higher ground"}).status_code == 401
    created = client.post("/api/v1/admin/announcements", json={"title": "Alert", "body": "Move to higher ground"},
                          headers=sec_headers)
    assert created.status_code == 201, created.text
    announcements = client.get("/api/v1/public/announcements").json()["announcements"]
    assert len(announcements) == 1 and announcements[0]["title"] == "Alert"
