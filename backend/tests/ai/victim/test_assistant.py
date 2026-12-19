"""Tests covering all 6 demonstration scenarios for AEGIS Victim Proactive AI Assistant."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from app.ai.victim.handlers.event_handler import handle_event
from app.ai.victim.handlers.api_handler import lambda_handler
from app.ai.victim.services.assistant_engine import VictimAssistantEngine
from app.ai.victim.services.storage import LocalMemoryStore


def run_all_tests():
    store = LocalMemoryStore()
    engine = VictimAssistantEngine()

    # Scenario 1: Emergency flood SOS (confirmed submission)
    r1 = handle_event({
        "event_id": "EVT-SOS-1",
        "event_type": "SOS_SUBMITTED",
        "victim_id": "VICTIM-001",
        "hazard_type": "flood",
        "report_status": "Received",
        "submission_confirmed": True,
        "language": "en",
    }, engine=engine, store=store)
    assert r1["status"] == "created"
    assert r1["suggestion"]["priority"] == "urgent"
    assert "not confirmed" in r1["suggestion"]["message"].lower()

    # Deduplication check
    r1_dup = handle_event({
        "event_id": "EVT-SOS-1",
        "event_type": "SOS_SUBMITTED",
        "victim_id": "VICTIM-001",
    }, engine=engine, store=store)
    assert r1_dup["status"] == "duplicate_skipped"

    # Scenario 2: Family member found (verified)
    r2 = handle_event({
        "event_id": "EVT-FAM-1",
        "event_type": "FAMILY_LOCATION_UPDATED",
        "victim_id": "VICTIM-001",
        "family_member_label": "Your father",
        "verification_status": "verified",
        "authorized_data": {"relief_centre_name": "Civic Centre Relief Camp", "authorized_contact": "1077"},
        "language": "en",
    }, engine=engine, store=store)
    assert r2["suggestion"]["verification_status"] == "verified"
    assert "Civic Centre Relief Camp" in r2["suggestion"]["message"]

    # Scenario 3: Unverified family location
    r3 = handle_event({
        "event_id": "EVT-FAM-2",
        "event_type": "FAMILY_LOCATION_UPDATED",
        "victim_id": "VICTIM-001",
        "family_member_label": "Your brother",
        "verification_status": "unverified",
        "language": "en",
    }, engine=engine, store=store)
    assert r3["suggestion"]["source_type"] == "unverified_report"
    assert "not been confirmed" in r3["suggestion"]["message"].lower()

    # Scenario 4: Official evacuation alert in Marathi
    r4 = handle_event({
        "event_id": "EVT-ALERT-1",
        "event_type": "OFFICIAL_ALERT_ISSUED",
        "victim_id": "VICTIM-001",
        "authorized_data": {"alert_text": "कृपया सखल भागातून सुरक्षित ठिकाणी स्थलांतर करा."},
        "language": "mr",
    }, engine=engine, store=store)
    assert r4["suggestion"]["source_type"] == "official_instruction"
    assert r4["suggestion"]["language"] == "mr"

    # Scenario 5: Conversational assistance
    chat_resp = lambda_handler({
        "httpMethod": "POST",
        "path": "/chat",
        "body": '{"victim_id":"VICTIM-001","message":"What if my phone battery is running low?","language":"en"}',
    }, engine=engine, store=store)
    assert chat_resp["statusCode"] == 200
    assert "battery" in chat_resp["body"].lower()

    # Scenario 6: Failed SOS submission (must NOT falsely claim receipt)
    r6 = handle_event({
        "event_id": "EVT-SOS-FAIL",
        "event_type": "SOS_FAILED",
        "victim_id": "VICTIM-001",
        "submission_confirmed": False,
        "language": "hi",
    }, engine=engine, store=store)
    assert r6["suggestion"]["verification_status"] == "awaiting_confirmation"
    assert "पुष्टि सर्वर से नहीं" in r6["suggestion"]["message"]

    print("ALL 6 SCENARIO TESTS + DEDUPLICATION PASSED")


if __name__ == "__main__":
    run_all_tests()


def test_all_scenarios():
    run_all_tests()
