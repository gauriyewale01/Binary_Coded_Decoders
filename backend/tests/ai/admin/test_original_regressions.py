"""Regression tests for the specific bugs found in the original Gemini ZIP."""
import json

from app.ai.admin.config import Settings
from app.ai.admin.handlers.api_handler import AdminAIHandler
from app.ai.admin.services.analyzer import AdministrationAIAnalyzer
from tests.ai.admin.helpers import FIXED_NOW, VALID_EXP, make_claims, make_event


def analyze(payload, **kwargs):
    analyzer = AdministrationAIAnalyzer(now_dt=FIXED_NOW, settings=Settings.from_env({}))
    return analyzer.analyze(payload, **kwargs).to_dict()


def test_original_auth_fail_open_when_claims_missing_is_fixed():
    # Original _authorized(): `if not claims: return True` -> missing claims allowed.
    handler = AdminAIHandler(settings=Settings.from_env({}), now_dt=FIXED_NOW)
    response = handler.handle(make_event("GET", "/api/v1/admin/ai/summary", authorizer_present=False))
    assert response["statusCode"] == 401
    assert json.loads(response["body"])["code"] == "UNAUTHENTICATED"


def test_original_department_only_bypass_is_fixed():
    # Original allowed custom:department=administration with no role at all.
    handler = AdminAIHandler(settings=Settings.from_env({}), now_dt=FIXED_NOW)
    event = make_event(
        "GET",
        "/api/v1/admin/ai/summary",
        claims={"sub": "u", "token_use": "access", "exp": VALID_EXP, "custom:department": "administration"},
    )
    assert handler.handle(event)["statusCode"] == 403


def test_original_get_summary_returned_empty_200_without_integration():
    # Original GET /summary called analyze({}) and returned 200 with empty counts.
    handler = AdminAIHandler(settings=Settings.from_env({"AEGIS_DATA_PROVIDER": "none"}), now_dt=FIXED_NOW)
    response = handler.handle(make_event("GET", "/api/v1/admin/ai/summary"))
    assert response["statusCode"] == 503
    body = json.loads(response["body"])
    assert body["code"] == "DATA_SOURCE_NOT_CONFIGURED"


def test_original_naive_keyword_negation_false_positives_are_fixed():
    # Original `_suggest_departments` matched substrings inside negated sentences.
    out = analyze(
        {
            "incidents": [
                {
                    "incident_id": "NEG-1",
                    "description": "No trapped persons or injuries and no water shortage",
                    "hazard_type": "other",
                    "severity": "Low",
                    "address": "Ward A",
                    "timestamp": "2026-12-18T10:00:00Z",
                }
            ]
        }
    )
    rec = out["suggested_department_recommendations"][0]
    assert rec["suggested_departments"] == []
    assert rec["insufficient_information"] is True
    assert out["priority_assessments"][0]["negated_evidence_excluded"]


def test_original_priority_just_copied_severity_field():
    # Original high_priority_incidents was simply severity in Critical/High.
    out = analyze(
        {
            "incidents": [
                {
                    "incident_id": "OLD-1",
                    "description": "No trapped persons, no injuries, no immediate danger",
                    "hazard_type": "other",
                    "severity": "Medium",
                    "address": "Ward A",
                    "timestamp": "2026-12-18T10:00:00Z",
                }
            ]
        }
    )
    assert out["priority_assessments"][0]["priority_level"] == "low"
    assert out["high_priority_incidents"] == []


def test_original_same_id_conflicts_were_silently_dropped():
    out = analyze(
        {
            "incidents": [
                {
                    "incident_id": "DUP-1",
                    "description": "Flooded ward with trapped family",
                    "hazard_type": "flood",
                    "severity": "Critical",
                    "address": "Ward A",
                    "timestamp": "2026-12-18T10:00:00Z",
                },
                {
                    "incident_id": "DUP-1",
                    "description": "Building fire with burns",
                    "hazard_type": "fire",
                    "severity": "Low",
                    "address": "Ward B",
                    "timestamp": "2026-12-18T10:00:00Z",
                },
            ]
        }
    )
    types = {c["type"] for c in out["coordination_conflicts"]}
    assert "severity_conflict" in types
    assert "hazard_conflict" in types
    assert "location_conflict" in types
    assert "description_conflict" in types


def test_original_mock_or_missing_label_and_false_is_mock_ai():
    out = analyze({"incidents": [], "department_ai_outputs": {}})
    assert out["department_summaries"]["security"]["data_source"] == "not_provided"
    # Original set is_mock_ai=True whenever Bedrock was not used, mislabelling real computed output.
    sample_out = analyze(
        {
            "incidents": [
                {
                    "incident_id": "M-1",
                    "description": "Trapped people",
                    "hazard_type": "collapse",
                    "severity": "High",
                    "address": "Ward A",
                    "timestamp": "2026-12-18T10:00:00Z",
                }
            ],
            "department_ai_outputs": {
                d: {"generated_at": "2026-12-18T11:10:00Z", "situation_report": "ok"}
                for d in ("rescue", "medical", "food_resources", "security")
            },
        }
    )
    assert sample_out["is_mock_ai"] is False
    assert sample_out["sitrep_source"] in ("deterministic", "deterministic_fallback")


def test_original_route_endswith_matching_vulnerability_fixed():
    # Original matched any path ending with /admin/ai/consolidate.
    handler = AdminAIHandler(settings=Settings.from_env({}), now_dt=FIXED_NOW)
    event = make_event(
        "POST",
        "/evil/admin/ai/consolidate",
        body={"incidents": []},
    )
    response = handler.handle(event)
    assert response["statusCode"] == 404
    assert json.loads(response["body"])["code"] == "NOT_FOUND"


def test_original_invalid_json_crashed_handler():
    handler = AdminAIHandler(settings=Settings.from_env({}), now_dt=FIXED_NOW)
    response = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", raw_body="{"))
    assert response["statusCode"] == 400
    assert json.loads(response["body"])["code"] == "INVALID_JSON"


def test_original_wildcard_cors_header_removed():
    handler = AdminAIHandler(settings=Settings.from_env({}), now_dt=FIXED_NOW)
    event = make_event("POST", "/api/v1/admin/ai/consolidate", body={"incidents": []})
    response = handler.handle(event)
    assert response["headers"].get("Access-Control-Allow-Origin") is None


def test_original_satellite_raw_echo_now_has_estimate_labels():
    out = analyze(
        {
            "satellite_intelligence": [
                {"sensor": "Sentinel-2 L2A", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": "estimate_only"}
            ]
        }
    )
    item = out["satellite_summary"]["items"][0]
    assert item["basis"] == "satellite_estimated"
    assert item["ground_truth"] is False
    assert item["requires_field_verification"] is True


def test_original_bedrock_exception_crashed_analyze():
    class BrokenBedrock:
        def invoke_model(self, **kwargs):
            raise ConnectionError("network down")

    settings = Settings.from_env({"AEGIS_USE_BEDROCK": "true"})
    analyzer = AdministrationAIAnalyzer(now_dt=FIXED_NOW, settings=settings, bedrock_client=BrokenBedrock())
    out = analyzer.analyze(
        {"incidents": [{"incident_id": "B-1", "description": "Flood", "hazard_type": "flood", "severity": "High", "address": "A", "timestamp": "2026-12-18T10:00:00Z"}]}
    ).to_dict()
    assert out["sitrep_source"] == "deterministic_fallback"
    assert out["consolidated_situation_report"]


def test_original_hardcoded_model_is_configurable():
    settings = Settings.from_env({"BEDROCK_MODEL_ID": "apac.example-model-v1", "AWS_REGION": "ap-south-1"})
    assert settings.bedrock_model_id == "apac.example-model-v1"
    assert settings.aws_region == "ap-south-1"
