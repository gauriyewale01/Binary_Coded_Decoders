import json, os
from tests.ai.security.conftest import NOW
from app.ai.security.services.analyzer import SecurityAIAnalyzer

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "app", "ai", "security", "data", "sample_input.json")


def test_sample_input_demo_only_regression():
    out = SecurityAIAnalyzer(now_dt=NOW).analyze(json.load(open(SAMPLE, encoding="utf-8"))).to_dict()
    assert out["input_source"] == "client_supplied"
    assert out["total_incidents_analyzed"] == 2 and len(out["reported_road_blockages"]) == 1
    assert len(out["evacuation_requirements"]) == 1 and len(out["repeated_reports"]) == 1
    types = {a["type"] for a in out["conflicting_or_outdated_alerts"]}
    assert types == {"outdated_instruction", "conflicting_instruction"}
    assert out["satellite_context"][0]["uncertain"] and out["satellite_context"][0]["confirmed_ground_condition"] is False
    assert {d["type"] for d in out["delayed_requests"]} == {"unacknowledged_incident", "delayed_security_task"}
