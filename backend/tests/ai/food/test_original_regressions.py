"""Explicit regression tests for the bugs found in the original Gemini ZIP."""
import json
import os
import sys
import time
from datetime import datetime, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ai.food.config import Settings
from app.ai.food.handlers.api_handler import FoodResourcesAIHandler
from app.ai.food.services.analyzer import FoodResourcesAnalyzer
from app.ai.food.services.data_provider import FoodResourcesDataProvider
from app.ai.food.services.text_extraction import extract_requirements_from_text
from tests.ai.food.conftest import make_claims, make_event

NOW = datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc)


class StaticProvider(FoodResourcesDataProvider):
    def __init__(self, payload):
        self.payload = payload

    def load_food_resources_snapshot(self):
        return self.payload


def test_original_fail_open_auth_is_fixed():
    """Original _authorized() returned True when claims were missing (local dev bypass)."""
    sample = json.load(open(os.path.join(ROOT, "app", "ai", "food", "fixtures", "sample_input.json")))
    handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider(sample))
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/analyze", sample, claims=None))
    assert resp["statusCode"] == 401
    assert json.loads(resp["body"])["code"] == "UNAUTHENTICATED"


def test_original_department_only_bypass_now_requires_department_role():
    handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider({}))
    claims = make_claims(**{"custom:role": "", "custom:department": "food_resources"})
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", None, claims=claims))
    assert resp["statusCode"] == 403


def test_original_role_from_client_header_not_trusted():
    handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider({}))
    event = make_event(
        "GET",
        "/api/v1/resources/ai/summary",
        None,
        claims=make_claims(**{"custom:role": "citizen"}),
        headers={"X-Role": "admin", "X-Department": "food_resources"},
    )
    resp = handler.handle(event)
    assert resp["statusCode"] == 403


def test_original_endswith_route_bypass_fixed():
    sample = json.load(open(os.path.join(ROOT, "app", "ai", "food", "fixtures", "sample_input.json")))
    handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider(sample))
    resp = handler.handle(
        make_event("POST", "/api/v1/anything/resources/ai/analyze", sample, claims=make_claims())
    )
    assert resp["statusCode"] == 404


def test_original_malformed_json_crash_now_400():
    handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider({}))
    resp = handler.handle(
        make_event("POST", "/api/v1/resources/ai/analyze", claims=make_claims(), raw_body="{bad json")
    )
    assert resp["statusCode"] == 400
    assert json.loads(resp["body"])["code"] == "INVALID_JSON"


def test_original_summary_empty_200_now_503_when_unconfigured():
    handler = FoodResourcesAIHandler(settings=Settings(data_provider="none"))
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", None, claims=make_claims()))
    assert resp["statusCode"] == 503
    body = json.loads(resp["body"])
    assert body["success"] is False
    assert body["code"] == "DATA_SOURCE_NOT_CONFIGURED"


def test_original_keyword_substring_false_positives_fixed():
    # original matched "ors" inside "monitors", "kit" inside "kitchen", "medical" in "medical team"
    r = extract_requirements_from_text("3 monitors required in control room; kitchen utensils needed; medical team requested")
    cats = [i["category"] for i in r["items"]]
    assert "medicines" not in cats
    # "kitchen utensils" is a real other-essentials request, but "kit" alone did not match
    assert cats.count("other") == 1


def test_original_missing_quantity_not_counted_as_one(analyzer):
    payload = {
        "victim_reports": [
            {"incident_id": "I1", "description": "We need blankets and food urgently", "address": "Camp A", "severity": "High"}
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["total_reported_demand"] == {}
    assert len(out["unquantified_requirements"]) == 2
    assert all(not i["quantity_known"] for i in out["requirement_extractions"])


def test_original_victim_reports_same_incident_no_longer_dropped(analyzer):
    payload = {
        "victim_reports": [
            {"incident_id": "AEGIS-9", "description": "Need 5 drinking water bottles", "address": "Camp A", "severity": "High"},
            {"incident_id": "AEGIS-9", "description": "Need 3 blankets", "address": "Camp A", "severity": "High"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["total_reported_demand"]["water"] == 5.0
    assert out["total_reported_demand"]["blankets"] == 3.0
    assert len(out["incident_demand_summary"]) == 1
    assert out["incident_demand_summary"][0]["incident_id"] == "AEGIS-9"


def test_original_partial_coordinates_do_not_crash_allocations(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "Camp", "latitude": 19.9, "urgency": "High"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 20, "warehouse_name": "W", "latitude": 20.0, "longitude": 73.7, "last_updated": "2026-12-18T02:30:00Z"}
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    allocs = [a for a in out["suggested_allocations"] if a["suggested_quantity"] > 0]
    assert len(allocs) == 1
    assert allocs[0]["distance_km"] is None


def test_original_shared_stock_over_allocation_fixed(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "water", "quantity_requested": 80, "location_name": "Camp A", "urgency": "High"},
            {"request_id": "R2", "category": "water", "quantity_requested": 80, "location_name": "Camp B", "urgency": "High"},
        ],
        "inventory": [
            {"item_id": "I1", "category": "water", "quantity_available": 100, "warehouse_name": "W1", "last_updated": "2026-12-18T02:30:00Z"}
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    total_suggested = sum(a["suggested_quantity"] for a in out["suggested_allocations"])
    assert total_suggested == 100.0
    positive = [a for a in out["suggested_allocations"] if a["suggested_quantity"] > 0]
    assert len(positive) == 2  # 80 to Camp A + 20 to Camp B, never exceeding the 100 unit stock
    assert total_suggested <= 100.0


def test_original_delivery_status_model_updated(analyzer):
    payload = {
        "deliveries": [
            {"delivery_id": "D1", "status": "Pending"},
            {"delivery_id": "D2", "status": "Ready for Dispatch"},
            {"delivery_id": "D3", "status": "Assigned"},
            {"delivery_id": "D4", "status": "In Transit"},
            {"delivery_id": "D5", "status": "Delivered"},
            {"delivery_id": "D6", "status": "Partially Delivered"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    by_stage = out["delivery_status_summary"]["by_stage"]
    assert by_stage == {
        "requested": 1,
        "approved": 1,
        "assigned": 1,
        "dispatched": 1,
        "delivered": 1,
        "partially_delivered": 1,
    }
    # Assigned without acknowledgement is flagged
    assert any(a["record_id"] == "D3" for a in out["unacknowledged_assignments"])


def test_original_is_mock_ai_true_on_deterministic_report_fixed(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "Camp", "urgency": "High"}
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["is_mock_ai"] is False
    assert out["sitrep_source"] == "deterministic"


def test_original_sample_data_not_in_production_data_dir():
    repo_root = os.path.dirname(ROOT)
    assert not os.path.exists(os.path.join(ROOT, "data", "sample_input.json"))
    assert os.path.exists(os.path.join(ROOT, "app", "ai", "food", "fixtures", "sample_input.json"))


def test_original_bedrock_exception_crash_now_fallback():
    class BoomClient:
        def invoke_model(self, **kwargs):
            raise RuntimeError("bedrock down")

    settings = Settings(use_bedrock=True)
    analyzer = FoodResourcesAnalyzer(settings=settings, now_dt=NOW, bedrock_client=BoomClient())
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "Camp", "urgency": "High"}
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["sitrep_source"] == "deterministic_fallback"
    assert "bedrock_error" in out["sitrep_fallback_reason"]
    assert out["total_reported_demand"]["food"] == 10.0
