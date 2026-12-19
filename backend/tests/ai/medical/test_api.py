"""API tests against a real PostgreSQL: auth/RBAC, CRUD, privacy, snapshots, hooks, JWT."""
import base64, json, time
import pytest
from tests.ai.medical.conftest import ADMIN, CITIZEN, HEAD, RESCUE, STAFF, tok

pytestmark = pytest.mark.usefixtures("clean")
B = "/api/v1/medical"


def sos(client, text, **kw):
    r = client.post("/api/v1/incidents", json={"description": text, "category": "Other", "severity": "Critical",
                                              "latitude": 20.0, "longitude": 73.78, "reporter_id": "citizen-1", "address": "Secret Lane 5", **kw})
    assert r.status_code == 201, r.text
    return r.json()["incident"]["incident_id"]


def test_auth_fail_closed_and_roles(client):
    assert client.get(f"{B}/ai/overview").status_code == 401
    assert client.get(f"{B}/ai/overview", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get(f"{B}/ai/overview", headers=CITIZEN).status_code == 403
    assert client.get(f"{B}/ai/overview", headers=RESCUE).status_code == 403
    assert client.get(f"{B}/ai/overview", headers=tok(id="x", role="citizen", department="Medical")).status_code == 403
    assert client.get(f"{B}/ai/overview", headers=HEAD).status_code == 200
    assert client.get(f"{B}/ai/overview", headers=ADMIN).status_code == 200
    assert client.post(f"{B}/hospitals", json={"name": "H"}, headers=ADMIN).status_code == 403   # admin read-only
    assert client.post(f"{B}/hospitals", json={"name": "H"}, headers=STAFF).status_code == 403   # staff cannot edit registry


def test_unconfigured_auth_returns_503(client, monkeypatch):
    monkeypatch.setenv("AEGIS_AUTH_MODE", "bogus")
    assert client.get(f"{B}/ai/overview", headers=HEAD).status_code == 503
    monkeypatch.setenv("AEGIS_AUTH_MODE", "local"); monkeypatch.setenv("AEGIS_JWT_SECRET", "")
    assert client.get(f"{B}/ai/overview", headers=HEAD).status_code == 503


def test_empty_system_is_honest(client):
    s = client.get(f"{B}/ai/overview", headers=HEAD).json()["summary"]
    assert s["overview"]["open_flagged_requests"] == 0
    assert s["capacity"]["hospitals"]["registered"] == 0 and s["capacity"]["gaps"] == []
    assert "No hospitals are registered in the system." in s["data_quality"]
    assert client.get(f"{B}/hospitals", headers=HEAD).json()["hospitals"] == []


def test_registry_crud_and_validation(client):
    h = client.post(f"{B}/hospitals", json={"name": "Civil Hospital", "district": "Nashik", "total_beds": 100}, headers=HEAD)
    assert h.status_code == 201
    hid = h.json()["hospital"]["hospital_id"]
    assert client.post(f"{B}/hospitals", json={"name": ""}, headers=HEAD).status_code == 422
    assert client.post(f"{B}/hospitals", json={"name": "X", "bogus": 1}, headers=HEAD).status_code == 422
    assert client.post(f"{B}/hospitals/{hid}/availability", json={"status": "Limited", "beds_available": -3}, headers=HEAD).status_code == 422
    assert client.post(f"{B}/hospitals/NOPE/availability", json={"status": "Full"}, headers=HEAD).status_code == 404
    assert client.post(f"{B}/hospitals/{hid}/availability", json={"status": "Limited", "beds_available": 4}, headers=HEAD).status_code == 201
    av = client.get(f"{B}/hospitals/availability", headers=STAFF).json()["availability"]
    assert av[0]["beds_available"] == 4 and av[0]["name"] == "Civil Hospital"
    a = client.post(f"{B}/ambulances", json={"callsign": "AMB-1", "status": "Available", "latitude": 20.0, "longitude": 73.8}, headers=HEAD).json()["ambulance"]
    assert client.patch(f"{B}/ambulances/{a['ambulance_id']}/status", json={"status": "On Duty"}, headers=HEAD).json()["ambulance"]["status"] == "On Duty"
    assert client.patch(f"{B}/ambulances/NOPE/status", json={"status": "On Duty"}, headers=HEAD).status_code == 404
    assert client.post(f"{B}/ambulances", json={"callsign": "Z", "base_hospital_id": "NOPE"}, headers=HEAD).status_code == 422
    r = client.post(f"{B}/resources", json={"name": "Insulin", "category": "Medicine", "quantity_available": 2, "minimum_required": 10}, headers=HEAD)
    assert r.status_code == 201
    assert client.post(f"{B}/resources", json={"name": "Bad", "quantity_available": -1}, headers=HEAD).status_code == 422


def test_end_to_end_flow_and_privacy(client):
    ref = sos(client, "My father is bleeding heavily and cannot breathe, 3 people trapped")
    sos(client, "food shortage at camp")                       # not medical -> excluded
    coarse = client.get(f"{B}/ai/requests", headers=STAFF).json()
    assert len(coarse["requests"]) == 1 and coarse["requests"][0]["review_level"] == "urgent_review"
    blob = json.dumps(coarse)
    for secret in ("Secret Lane", "citizen-1", "bleeding heavily"):
        assert secret not in blob
    det = client.get(f"{B}/ai/requests/{ref}", headers=STAFF).json()["request"]
    assert det["detail"]["address"] == "Secret Lane 5" and det["verification"]["clinically_verified"] is False
    assert client.get(f"{B}/ai/requests/{ref}", headers=CITIZEN).status_code == 403
    assert client.get(f"{B}/ai/requests/NOPE", headers=STAFF).status_code == 404
    # audit trail written
    from app.db import get_connection
    with get_connection() as c:
        n = c.execute("SELECT count(*) AS n FROM medical_audit_log WHERE action='detail_read'").fetchone()["n"]
    assert n == 1
    # officer review -> verification only via explicit record
    assert client.post(f"{B}/ai/requests/{ref}/review", json={"decision": "dismiss_flag", "clinically_verified": True}, headers=STAFF).status_code == 422
    assert client.post(f"{B}/ai/requests/{ref}/review", json={"decision": "confirm_flag", "clinically_verified": True}, headers=STAFF).status_code == 201
    assert client.get(f"{B}/ai/requests/{ref}", headers=STAFF).json()["request"]["verification"]["clinically_verified"] is True
    # medical action recorded -> acknowledged; dispatch only if recorded
    r = client.get(f"{B}/ai/requests/{ref}", headers=STAFF).json()["request"]
    assert r["medical_acknowledged"] is False and r["ambulance_dispatch_recorded"] is False
    assert client.post(f"{B}/field-updates", json={"request_ref": ref, "update_type": "ambulance_dispatched"}, headers=STAFF).status_code == 201
    r = client.get(f"{B}/ai/requests/{ref}", headers=STAFF).json()["request"]
    assert r["medical_acknowledged"] and r["ambulance_dispatch_recorded"]
    # suggestion -> officer confirms -> counted as existing
    sug = client.get(f"{B}/ai/capacity", headers=STAFF).json()["coordination"]["suggestions"]
    assert any(s["department"] == "Rescue" and not s["already_requested"] for s in sug)
    c = client.post(f"{B}/coordination-requests", json={"to_department": "Rescue", "related_request_ref": ref, "need_type": "Extrication", "from_ai_suggestion": True}, headers=STAFF)
    assert c.status_code == 201 and c.json()["request"]["origin"] == "ai_suggestion_confirmed_by_officer"
    sug = client.get(f"{B}/ai/capacity", headers=STAFF).json()["coordination"]["suggestions"]
    assert [s for s in sug if s["department"] == "Rescue"][0]["already_requested"] is True
    rep = client.get(f"{B}/ai/report", headers=STAFF).json()
    assert "Secret Lane" not in rep["report"] and "decision support" in rep["report"].lower()


def test_transfers_and_stalled(client):
    hid = client.post(f"{B}/hospitals", json={"name": "H"}, headers=HEAD).json()["hospital"]["hospital_id"]
    t = client.post(f"{B}/transfers", json={"patient_ref": "PT-17", "to_hospital_id": hid, "to_label": "H"}, headers=STAFF).json()["transfer"]
    assert client.post(f"{B}/transfers", json={"patient_ref": "x", "to_hospital_id": "NOPE"}, headers=STAFF).status_code == 422
    from app.db import get_connection
    with get_connection() as c:
        c.execute("UPDATE medical_transfers SET updated_at = NOW() - interval '2 hours'")
    ov = client.get(f"{B}/ai/overview", headers=STAFF).json()["summary"]
    assert ov["overview"]["pending_transfers"] == 1 and ov["overview"]["stalled_transfers"] == 1
    assert "PT-17" not in json.dumps(ov)                                   # no patient ref in summaries
    assert client.patch(f"{B}/transfers/{t['transfer_id']}/status", json={"status": "Completed"}, headers=STAFF).status_code == 200
    assert client.get(f"{B}/ai/overview", headers=STAFF).json()["summary"]["overview"]["pending_transfers"] == 0


def test_snapshot_only_on_change_and_hook(client):
    sos(client, "injured person, need ambulance")
    time.sleep(0.5)                                                         # background hook ran
    from app.db import get_connection
    with get_connection() as c:
        n1 = c.execute("SELECT count(*) AS n FROM medical_ai_snapshots").fetchone()["n"]
    assert n1 == 1
    assert client.get(f"{B}/ai/overview", headers=STAFF).json()["snapshot_saved"] is False   # unchanged data
    sos(client, "another injured person")
    time.sleep(0.5)
    with get_connection() as c:
        assert c.execute("SELECT count(*) AS n FROM medical_ai_snapshots").fetchone()["n"] == 2
    assert len(client.get(f"{B}/ai/reports", headers=STAFF).json()["reports"]) == 2


def test_events_endpoint_service_token(client):
    assert client.post(f"{B}/ai/events").status_code == 401
    assert client.post(f"{B}/ai/events", headers={"X-AEGIS-Service-Token": "wrong"}).status_code == 401
    assert client.post(f"{B}/ai/events", headers={"X-AEGIS-Service-Token": "svc-secret"}).status_code == 200
    assert client.get(f"{B}/ai/overview", headers={"X-AEGIS-Service-Token": "svc-secret"}).status_code == 403  # service token cannot read data
    assert client.post(f"{B}/ai/events", headers=CITIZEN).status_code == 403


def test_hook_failure_never_breaks_incident_creation(client, monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "refresh_quietly", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert client.post("/api/v1/incidents", json={"description": "x y z", "category": "Other", "severity": "Low", "latitude": 1, "longitude": 1}).status_code == 201


def test_cognito_jwt_verification(client, monkeypatch):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    import app.auth as sec
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setenv("AEGIS_AUTH_MODE", "cognito")
    for k, v in (("COGNITO_REGION", "ap-south-1"), ("COGNITO_USER_POOL_ID", "ap-south-1_TEST"), ("COGNITO_APP_CLIENT_ID", "client123")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(sec, "_signing_key", lambda t: key.public_key())
    monkeypatch.setattr(sec, "_jwk_client", None)
    iss = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TEST"
    def mk(k=key, **o):
        c = {"sub": "u1", "iss": iss, "aud": "client123", "exp": int(time.time()) + 600, "custom:role": "department",
             "custom:department": "Medical", "custom:departmentRole": "Medical Staff", **o}
        return {"Authorization": "Bearer " + jwt.encode(c, k, algorithm="RS256")}
    assert client.get(f"{B}/ai/overview", headers=mk()).status_code == 200
    assert client.get(f"{B}/ai/overview", headers=mk(exp=int(time.time()) - 10)).status_code == 401
    assert client.get(f"{B}/ai/overview", headers=mk(aud="other")).status_code == 401
    assert client.get(f"{B}/ai/overview", headers=mk(iss="https://evil")).status_code == 401
    assert client.get(f"{B}/ai/overview", headers=mk(k=other)).status_code == 401
    assert client.get(f"{B}/ai/overview", headers=mk(**{"custom:department": "Rescue"})).status_code == 403
    assert client.get(f"{B}/ai/overview", headers=tok(id="u", role="admin")).status_code == 401  # dev token rejected in cognito mode
