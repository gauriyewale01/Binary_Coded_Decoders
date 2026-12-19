"""Shared fixtures for integrated AEGIS API tests (requires a PostgreSQL DATABASE_URL)."""
import os
import sys

import pytest

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)


def _database_configured() -> bool:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BACKEND_ROOT, ".env"))
    return bool(os.getenv("DATABASE_URL", "").strip())


@pytest.fixture(scope="session")
def client():
    if not _database_configured():
        pytest.skip("DATABASE_URL is not configured; skipping PostgreSQL integration tests.")
    os.environ.setdefault("AEGIS_AUTH_MODE", "local")
    os.environ.setdefault("AEGIS_JWT_SECRET", "test-secret-0123456789abcdef0123456789")
    os.environ.setdefault("AEGIS_SERVICE_TOKEN", "svc-secret")
    os.environ.setdefault("AEGIS_BOOTSTRAP_ADMIN_EMAIL", "admin@aegis.test")
    os.environ.setdefault("AEGIS_BOOTSTRAP_ADMIN_PASSWORD", "AdminPass123!")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def clean_db(client):
    from app.db import get_connection
    with get_connection() as conn:
        conn.execute(
            "TRUNCATE incidents, sos_requests, family_assistance, department_records, aegis_notifications, "
            "audit_logs, incident_status_history, satellite_analysis_jobs, verification_requests, victim_ai_chat, "
            "victim_ai_suggestions, medical_ai_snapshots, medical_ai_reviews, medical_audit_log, "
            "medical_coordination_requests, medical_field_updates, medical_transfers, medical_resources, "
            "medical_ambulances, medical_hospital_availability, medical_hospitals RESTART IDENTITY CASCADE"
        )
        conn.execute("DELETE FROM users WHERE id <> 'aegis-bootstrap-super-admin'")
    yield
