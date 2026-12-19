"""Comprehensive automated test suite for AEGIS Rescue AI (Fixed)."""
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from app.ai.rescue.services.classifier import classify_sos
from app.ai.rescue.services.analyzer import RescueAIAnalyzer
from app.ai.rescue.handlers.api_handler import lambda_handler
from app.ai.rescue.adapters.aegis_client import AegisBackendError

VALID_RESCUE_CLAIMS = {
    "requestContext": {
        "authorizer": {
            "claims": {
                "department": "Rescue",
                "departmentRole": "Rescue Team Head",
                "role": "department",
            }
        }
    }
}

class TestClassification(unittest.TestCase):
    def test_negation_drinking_water_not_water_rescue(self):
        res = classify_sos("No one is trapped and no injuries. We need drinking water.")
        self.assertFalse(res["trapped_detected"])
        self.assertTrue(res["trapped_negated"])
        self.assertEqual(res["trapped_count_extracted"], 0)
        self.assertFalse(res["injury_detected"])
        self.assertTrue(res["injury_negated"])
        self.assertIn("drinking_water", res["resource_requirements"])
        self.assertFalse(res["water_rescue_recommended"])
        self.assertEqual(res["category"], "relief_resource_request")

    def test_two_people_trapped(self):
        res = classify_sos("Two people are trapped on the second floor.")
        self.assertTrue(res["trapped_detected"])
        self.assertEqual(res["trapped_count_extracted"], 2)

    def test_missed_call_mission_control_not_missing_person(self):
        res = classify_sos("Missed call from mission control.")
        self.assertFalse(res["missing_person_detected"])

    def test_life_threatening_injury_outranks_flood(self):
        res = classify_sos("Severe bleeding and unconscious person during flood", hazard_type="flood")
        self.assertTrue(res["life_threatening_injury"])
        self.assertEqual(res["category"], "medical_extraction")

class TestValidation(unittest.TestCase):
    def test_null_and_string_quantities(self):
        out = RescueAIAnalyzer().analyze({
            "victim_reports": [
                {"incident_id": "V1", "description": "Help", "trapped_persons": None},
                {"incident_id": "V2", "description": "Help", "trapped_persons": "3 people"},
            ]
        }).to_dict()
        by_id = {x["incident_id"]: x for x in out["priority_queue"]}
        self.assertEqual(by_id["V1"]["trapped_persons"], 0)
        self.assertEqual(by_id["V2"]["trapped_persons"], 3)

    def test_negative_quantity_returns_400(self):
        event = {
            **VALID_RESCUE_CLAIMS,
            "httpMethod": "POST",
            "path": "/api/v1/rescue/ai/analyze",
            "body": json.dumps({"victim_reports": [{"incident_id": "BAD", "trapped_persons": -2}]}),
        }
        resp = lambda_handler(event)
        self.assertEqual(resp["statusCode"], 400)

    def test_malformed_json_returns_400(self):
        event = {
            **VALID_RESCUE_CLAIMS,
            "httpMethod": "POST",
            "path": "/api/v1/rescue/ai/analyze",
            "body": "{not valid json",
        }
        resp = lambda_handler(event)
        self.assertEqual(resp["statusCode"], 400)

class TestTeamRecommendations(unittest.TestCase):
    def test_no_double_allocation_of_single_boat(self):
        payload = {
            "victim_reports": [
                {"incident_id": "F1", "description": "Flooded house", "hazard_type": "flood", "severity": "Critical"},
                {"incident_id": "F2", "description": "Flooded street", "hazard_type": "flood", "severity": "High"},
                {"incident_id": "F3", "description": "Boat needed in flood", "hazard_type": "flood", "severity": "Medium"},
            ],
            "rescue_teams": [
                {"team_id": "BOAT-1", "name": "Boat Unit 1", "status": "available", "capabilities": ["water_rescue"]},
            ],
        }
        out = RescueAIAnalyzer().analyze(payload).to_dict()
        suggested = [m for m in out["suggested_team_matches"] if m["suggested_team_id"] == "BOAT-1"]
        no_avail = [m for m in out["suggested_team_matches"] if m["recommendation_state"] == "no_availability"]
        self.assertEqual(len(suggested), 1)
        self.assertEqual(len(no_avail), 2)
        self.assertEqual(suggested[0]["assignment_state"], "unassigned")
        self.assertFalse(suggested[0]["autonomous_dispatch"])

class TestAuthorization(unittest.TestCase):
    def test_missing_claims_denied_fail_closed(self):
        resp = lambda_handler({"httpMethod": "GET", "path": "/api/v1/rescue/ai/summary"})
        self.assertEqual(resp["statusCode"], 403)

    def test_wrong_department_denied(self):
        event = {
            "httpMethod": "GET",
            "path": "/api/v1/rescue/ai/summary",
            "requestContext": {"authorizer": {"claims": {"department": "Medical", "departmentRole": "Medical Staff"}}},
        }
        self.assertEqual(lambda_handler(event)["statusCode"], 403)

    def test_wrong_role_in_rescue_denied(self):
        event = {
            "httpMethod": "GET",
            "path": "/api/v1/rescue/ai/summary",
            "requestContext": {"authorizer": {"claims": {"department": "Rescue", "departmentRole": "rescue_head"}}},
        }
        self.assertEqual(lambda_handler(event)["statusCode"], 403)

    def test_authorized_rescue_user_allowed(self):
        event = {
            **VALID_RESCUE_CLAIMS,
            "httpMethod": "POST",
            "path": "/api/v1/rescue/ai/analyze",
            "body": json.dumps({"victim_reports": []}),
        }
        self.assertEqual(lambda_handler(event)["statusCode"], 200)

class TestMonitoringAndIntegration(unittest.TestCase):
    def test_conflict_and_delay_detection(self):
        now_dt = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        out = RescueAIAnalyzer(now_dt=now_dt, delay_threshold_minutes=30).analyze({
            "victim_reports": [
                {"incident_id": "C1", "description": "Flood", "trapped_persons": 2, "status": "New", "created_at": "2026-12-18T10:00:00Z"},
                {"incident_id": "C1", "description": "Flood", "trapped_persons": 5, "status": "Resolved"},
            ]
        }).to_dict()
        types = {q["type"] for q in out["data_quality_and_conflicts"]}
        self.assertIn("conflict", types)
        self.assertIn("delayed_incident", types)
        self.assertEqual(out["priority_queue"][0]["verification_state"], "conflicting")

    @patch("app.ai.rescue.adapters.aegis_client.AegisBackendClient.fetch_incidents")
    def test_summary_uses_aegis_incidents(self, mock_fetch):
        mock_fetch.return_value = (
            [{"incident_id": "AEGIS-100", "description": "Two people are trapped on roof", "severity": "Critical"}],
            ["pending teams api"],
        )
        event = {**VALID_RESCUE_CLAIMS, "httpMethod": "GET", "path": "/api/v1/rescue/ai/summary"}
        resp = lambda_handler(event)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["intelligence"]["data_source"], "aegis_api:/api/v1/incidents")
        self.assertEqual(body["intelligence"]["total_incidents_analyzed"], 1)

    @patch("app.ai.rescue.adapters.aegis_client.AegisBackendClient.fetch_incidents")
    def test_summary_handles_backend_unavailable(self, mock_fetch):
        mock_fetch.side_effect = AegisBackendError("Backend down", status_code=503)
        event = {**VALID_RESCUE_CLAIMS, "httpMethod": "GET", "path": "/api/v1/rescue/ai/summary"}
        resp = lambda_handler(event)
        self.assertEqual(resp["statusCode"], 503)

if __name__ == "__main__":
    unittest.main(verbosity=2)
