"""Role-aware AEGIS assistant: distinct structured answers, proactive citizen flow."""
import io

import pytest

from app.assistant_engine import AssistantEngine
from app.auth import Principal

pytestmark = pytest.mark.usefixtures("clean_db")

ADMIN_EMAIL = "admin@aegis.test"
ADMIN_PASSWORD = "AdminPass123!"
QUESTION = "What actions should be taken in this emergency?"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _login(client, email, password=ADMIN_PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _register_citizen(client, name="Citizen One", email="citizen1@example.com"):
    res = client.post("/api/v1/auth/register", json={
        "name": name, "email": email, "phone": "+91 98765 43210",
        "password": "Passw0rd!234", "accountType": "citizen",
    })
    assert res.status_code == 201, res.text
    return res.json()


def _provision_department(client, admin_headers, *, name, email, department, role):
    res = client.post("/api/v1/auth/register", json={
        "name": name, "email": email, "phone": "+91 98765 43210",
        "password": "Passw0rd!234", "accountType": "department",
        "department": department, "departmentRole": role,
        "organization": "AEGIS Unit", "location": "Nashik / Maharashtra",
    })
    assert res.status_code == 201, res.text
    pending = client.get("/api/v1/auth/verification-requests", headers=admin_headers).json()["requests"]
    request = next(r for r in pending if r["email"] == email)
    decided = client.post(
        f"/api/v1/auth/verification-requests/{request['id']}/decide",
        json={"decision": "Approved"}, headers=admin_headers,
    )
    assert decided.status_code == 200, decided.text
    ok = _login(client, email, "Passw0rd!234")
    assert ok.status_code == 200, ok.text
    return ok.json()["token"], ok.json()["user"]


def _principals():
    return {
        "citizen": Principal(user_id="c1", role="citizen"),
        "admin": Principal(user_id="a1", role="admin", department="Administration", department_role="Super Admin"),
        "administration": Principal(user_id="ad1", role="department", department="Administration", department_role="District Admin"),
        "rescue": Principal(user_id="r1", role="department", department="Rescue", department_role="Rescue Department Head"),
        "medical": Principal(user_id="m1", role="department", department="Medical", department_role="Medical Department Head"),
        "food-resources": Principal(user_id="f1", role="department", department="Food & Resources", department_role="Food & Resources Department Head"),
        "security": Principal(user_id="s1", role="department", department="Security", department_role="Security Department Head"),
    }


def test_same_question_gives_distinct_role_appropriate_structured_answers():
    principals = _principals()
    answers = {}
    responses = {}
    for role, principal in principals.items():
        reply = AssistantEngine(principal).respond(QUESTION, include_live=False)
        responses[role] = reply
        answers[role] = reply["answer"]
        assert reply["role"] == role
        assert reply["intent"] == "emergency_actions"
        assert reply["structured"]["title"], role
        assert len(reply["structured"]["steps"]) >= 5, role
        # The answer must be a real structured answer, not just a role label prefix.
        assert "1." in reply["answer"], role

    assert len(set(answers.values())) == len(principals), "Every role must get a different answer"
    for role, reply in responses.items():
        for other_role, other in responses.items():
            if role != other_role:
                assert reply["structured"]["title"] != other["structured"]["title"]

    # Role-appropriate content coverage
    assert "112" in answers["citizen"] and "higher ground" in answers["citizen"].lower() or "safe" in answers["citizen"].lower()
    assert "Incident Management" in answers["admin"] and "Assign" in answers["admin"]
    assert "routing" in answers["administration"].lower()
    assert "Team Assignments" in answers["rescue"] or "Assigned Incidents" in answers["rescue"]
    assert "Hospital Availability" in answers["medical"]
    assert "Inventory" in answers["food-resources"] or "Resource Requests" in answers["food-resources"]
    assert "Active Security Incidents" in answers["security"] or "perimeter" in answers["security"].lower()
    assert "Administration Control" not in answers["admin"]


def test_citizen_hazard_specific_step_by_step_guidance():
    citizen = Principal(user_id="c1", role="citizen")
    engine = AssistantEngine(citizen)

    flood = engine.respond("There is a flood happening right now, what should I do?", include_live=False)
    assert flood["hazard"] == "flood"
    steps = flood["structured"]["steps"]
    assert len(steps) >= 6
    assert any("higher ground" in s.lower() or "highest safe" in s.lower() for s in steps)
    assert any("112" in flood["answer"] or "112" in x for x in steps)
    assert flood["structured"]["do_not"]

    fire = engine.respond("Fire in my building, what actions should I take?", include_live=False)
    assert fire["hazard"] == "fire"
    assert any("lift" in s.lower() or "stairs" in s.lower() for s in fire["structured"]["steps"])

    quake = engine.respond("Earthquake right now, what should I do?", include_live=False)
    assert quake["hazard"] == "earthquake"
    assert any("drop" in s.lower() for s in quake["structured"]["steps"])


def test_assistant_chat_api_is_role_aware_for_every_role(client):
    admin_headers = _bearer(_login(client, ADMIN_EMAIL).json()["token"])
    citizen = _register_citizen(client)
    tokens = {"citizen": citizen["token"], "admin": admin_headers["Authorization"].split(" ", 1)[1]}
    for key, email, dep, role in (
        ("administration", "ad@example.com", "Administration", "District Admin"),
        ("rescue", "rescue@example.com", "Rescue", "Rescue Department Head"),
        ("medical", "medical@example.com", "Medical", "Medical Department Head"),
        ("food-resources", "food@example.com", "Food & Resources", "Food & Resources Department Head"),
        ("security", "security@example.com", "Security", "Security Department Head"),
    ):
        token, _ = _provision_department(client, admin_headers, name=key.title(), email=email, department=dep, role=role)
        tokens[key] = token

    seen = {}
    for role, token in tokens.items():
        res = client.post("/api/v1/assistant/chat", json={"message": QUESTION}, headers=_bearer(token))
        assert res.status_code == 200, (role, res.text)
        data = res.json()
        assert data["success"] is True
        assert data["role"] == role, (role, data.get("role"))
        assert data["structured"]["steps"], role
        seen[role] = data["answer"]
    assert len(set(seen.values())) == len(tokens)


def test_greeting_is_role_specific(client):
    admin_headers = _bearer(_login(client, ADMIN_EMAIL).json()["token"])
    admin = client.get("/api/v1/assistant/greeting", headers=admin_headers).json()
    rescue_token, _ = _provision_department(
        client, admin_headers, name="Rescue Head", email="rhead@example.com",
        department="Rescue", role="Rescue Department Head",
    )
    rescue = client.get("/api/v1/assistant/greeting", headers=_bearer(rescue_token)).json()
    assert admin["role"] == "admin" and rescue["role"] == "rescue"
    assert admin["title"] != rescue["title"]
    assert any("dispatch" in p.lower() or "team" in p.lower() for p in rescue["suggested_prompts"])
    assert any("department" in p.lower() or "situation" in p.lower() for p in admin["suggested_prompts"])


def test_public_assistant_chat_works_without_login(client):
    res = client.post("/api/v1/public/assistant/chat", json={
        "message": "There is flooding on my street — what actions should I take?",
    })
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["role"] == "citizen"
    assert data["structured"]["steps"] and len(data["structured"]["steps"]) >= 5
    assert "112" in data["answer"]
    assert data["suggested_prompts"]


def test_proactive_citizen_overview_and_chat(client):
    citizen = _register_citizen(client, name="Asha Patil", email="asha.proactive@example.com")
    headers = _bearer(citizen["token"])
    uid = citizen["user"]["id"]

    incident = client.post("/api/v1/incidents", json={
        "title": "Flood near school", "description": "Water is rising near the school gate.",
        "category": "Flood", "hazard_type": "flood", "severity": "High",
        "latitude": 20.0, "longitude": 73.79, "reporter_id": uid,
    })
    assert incident.status_code == 201, incident.text
    incident_id = incident.json()["incident"]["incident_id"]

    sos = client.post("/api/v1/sos", json={
        "latitude": 20.01, "longitude": 73.80,
        "description": "Trapped on terrace", "emergency_type": "flood",
    }, headers=headers)
    assert sos.status_code == 201, sos.text

    overview = client.get("/api/v1/victim/assistant/overview", headers=headers)
    assert overview.status_code == 200, overview.text
    data = overview.json()
    assert "Asha" in data["greeting"]
    assert any(r["incident_id"] == incident_id for r in data["situation"]["reports"])
    assert data["situation"]["latest_sos"] is not None
    assert any("What happens next with my report" in p for p in data["prompts"])
    assert any("while i wait" in p.lower() for p in data["prompts"])
    assert data["next_steps"]
    # Proactive suggestions were created by the report/SOS event hooks.
    assert any(s.get("event_type") == "REPORT_SUBMITTED" for s in data["suggestions"])

    chat = client.post("/api/v1/victim/assistant/chat", json={
        "message": "What should I do while help is coming?", "language": "en",
    }, headers=headers)
    assert chat.status_code == 200, chat.text
    reply = chat.json()
    assert reply["structured"] and reply["structured"]["steps"]
    assert reply["suggested_prompts"]


def test_incident_image_upload_and_fetch(client):
    created = client.post("/api/v1/incidents", json={
        "description": "Photo test incident", "category": "Flood", "severity": "Medium",
        "latitude": 20.0, "longitude": 73.8,
    })
    assert created.status_code == 201, created.text
    incident_id = created.json()["incident"]["incident_id"]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    upload = client.post(
        f"/api/v1/incidents/{incident_id}/image",
        files={"image": ("evidence.png", io.BytesIO(png), "image/png")},
    )
    assert upload.status_code == 201, upload.text
    assert upload.json()["image_uploaded"] is True
    admin_headers = _bearer(_login(client, ADMIN_EMAIL).json()["token"])
    fetched = client.get(f"/api/v1/incidents/{incident_id}/image", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.content == png
    assert client.post("/api/v1/incidents/NOPE/image", files={"image": ("x.png", io.BytesIO(png), "image/png")}).status_code == 404
