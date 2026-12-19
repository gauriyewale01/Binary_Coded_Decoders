"""Medical AI test fixtures (integrated layout: shared local JWT auth + real PostgreSQL)."""
import json
import os
import sys

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND_ROOT, ".env"))
os.environ.setdefault("DB_SSLMODE", "disable")
os.environ["AEGIS_AUTH_MODE"] = "local"
os.environ.setdefault("AEGIS_JWT_SECRET", "test-secret-0123456789abcdef0123456789")
os.environ["AEGIS_SERVICE_TOKEN"] = "svc-secret"

import pytest

from app.auth import create_access_token


def tok(id="u-1", role="citizen", department="", departmentRole=""):
    token = create_access_token(
        user_id=id, email=f"{id}@aegis.test", name=id,
        role=role, department=department, department_role=departmentRole,
    )
    return {"Authorization": f"Bearer {token}"}


HEAD = tok(id="u-head", role="department", department="Medical", departmentRole="Medical Department Head")
STAFF = tok(id="u-staff", role="department", department="Medical", departmentRole="Medical Staff")
ADMIN = tok(id="u-admin", role="admin")
CITIZEN = tok(id="u-cit", role="citizen")
RESCUE = tok(id="u-res", role="department", department="Rescue", departmentRole="Rescue Team Head")


@pytest.fixture(scope="session")
def client():
    if not os.getenv("DATABASE_URL", "").strip():
        pytest.skip("DATABASE_URL is not configured; skipping Medical AI PostgreSQL tests.")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def clean(client):
    from app.db import get_connection
    with get_connection() as conn:
        conn.execute("TRUNCATE medical_ai_snapshots, medical_ai_reviews, medical_audit_log, medical_coordination_requests, "
                     "medical_field_updates, medical_transfers, medical_resources, medical_ambulances, "
                     "medical_hospital_availability, medical_hospitals, incidents, sos_requests, "
                     "victim_ai_suggestions, victim_ai_chat RESTART IDENTITY CASCADE")
    yield
