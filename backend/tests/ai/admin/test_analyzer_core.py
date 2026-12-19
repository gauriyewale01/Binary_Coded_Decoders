import copy
import json

import pytest

from app.ai.admin.config import ConfigError, Settings
from app.ai.admin.exceptions import ValidationError
from app.ai.admin.services.analyzer import AdministrationAIAnalyzer


def run_analyze(payload, *, settings=None, now_dt=None, redact_pii=True):
    analyzer = AdministrationAIAnalyzer(now_dt=now_dt, settings=settings or Settings.from_env({}))
    return analyzer.analyze(payload, redact_pii=redact_pii).to_dict()


def all_connected_depts(generated_at="2026-12-18T11:10:00Z"):
    return {
        "rescue": {
            "generated_at": generated_at,
            "operational_briefing": "Boat unit standby.",
            "pending_or_blocked_tasks": [{"id": "B1", "status": "blocked"}],
        },
        "medical": {
            "generated_at": generated_at,
            "situation_report": "1 bed available.",
            "medical_resource_shortages": [{"item_id": "MR-1"}],
        },
        "food_resources": {
            "generated_at": generated_at,
            "situation_report": "Water shortage.",
            "shortages_and_surplus": [{"category": "water", "status": "SHORTAGE"}],
        },
        "security": {"generated_at": generated_at, "situation_report": "Route secured."},
    }


def incident(incident_id="AEGIS-1", description="Flooded ward", **overrides):
    base = {
        "incident_id": incident_id,
        "description": description,
        "hazard_type": "flood",
        "severity": "High",
        "address": "Ward A, Nashik",
        "timestamp": "2026-12-18T10:30:00Z",
        "assigned_department": None,
        "verified": False,
        "sources": ["rescue"],
    }
    base.update(overrides)
    return base


def test_sample_regression_fresh(fixed_now):
    payload = {
        "incidents": [
            incident("AEGIS-501", "Flooded ward, trapped family with injured elder, blocked road and water shortage", severity="Critical", address="Panchavati, Nashik", timestamp="2026-12-18T08:00:00Z", sources=["rescue", "medical", "food_resources"]),
            {
                "incident_id": "AEGIS-501",
                "description": "Flooded ward, trapped family with injured elder",
                "hazard_type": "flood",
                "severity": "Critical",
                "address": "Panchavati, Nashik",
                "sources": ["security"],
            },
        ],
        "sos_reports": [{"request_id": "SOS-701", "status": "Received"}, {"request_id": "SOS-701", "status": "Received"}],
        "department_ai_outputs": all_connected_depts("2026-12-18T08:05:00Z"),
        "admin_records": {
            "pending_acknowledgements": [{"dept": "security", "incident_id": "AEGIS-501"}],
            "overdue_tasks": [{"task_id": "T-12", "department": "food_resources"}],
            "unresolved_cross_department_requests": [{"from": "medical", "to": "rescue", "note": "Extraction"}],
        },
        "satellite_intelligence": [{"sensor": "Sentinel-2 L2A", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": "estimate_only"}],
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["total_unique_incidents"] == 1
    assert out["total_sos_reports"] == 1
    assert len(out["unassigned_incidents"]) == 1
    assert out["department_summaries"]["security"]["status"] == "connected"
    assert out["shortages_overview"]["food_resource_shortages_count"] == 1
    assert out["shortages_overview"]["medical_resource_shortages_count"] == 1
    assert out["shortages_overview"]["rescue_blocked_tasks_count"] == 1
    assert all(r["autonomous_assignment"] is False and r["requires_admin_approval"] is True for r in out["suggested_department_recommendations"])
    assert out["is_mock_ai"] is False
    assert out["schema_version"] == "2.0"
    assert out["duplicate_reports"] and any(d["type"] == "duplicate_incident_id" for d in out["duplicate_reports"])
    assert out["incident_groups"][0]["report_count"] == 2
    assert out["satellite_summary"]["items"][0]["basis"] == "satellite_estimated"
    assert out["satellite_summary"]["items"][0]["ground_truth"] is False


def test_original_sample_fixture_marks_missing_security_and_stale(fixed_now, sample_payload):
    out = run_analyze(sample_payload, now_dt=fixed_now)
    assert out["total_unique_incidents"] == 1
    assert out["total_sos_reports"] == 1
    assert out["department_summaries"]["security"]["status"] == "unavailable"
    assert out["department_summaries"]["security"]["data_source"] == "not_provided"
    assert any(g["module"] == "security" for g in out["data_freshness_and_gaps"])
    assert out["shortages_overview"]["food_resource_shortages_count"] == 1
    assert out["shortages_overview"]["medical_resource_shortages_count"] == 1
    assert out["shortages_overview"]["rescue_blocked_tasks_count"] == 1
    assert out["data_status"] == "partial"
    assert set(out["stale_departments"]) == {"rescue", "medical", "food_resources"}
    assert out["is_mock_ai"] is False


def test_conflicting_duplicate_incident_detected(fixed_now):
    payload = {
        "incidents": [
            incident("X-1", "Flooded ward with trapped family", hazard_type="flood", severity="Critical", address="Ward A", timestamp="2026-12-18T00:00:00Z", sources=["rescue"], verified=True),
            incident("X-1", "Building fire with several injured people", hazard_type="fire", severity="Low", address="Ward B", timestamp="2026-12-18T10:00:00Z", sources=["medical"]),
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    conflict_types = {c["type"] for c in out["coordination_conflicts"]}
    assert {"severity_conflict", "hazard_conflict", "location_conflict", "description_conflict", "timestamp_conflict"} <= conflict_types
    assert out["total_unique_incidents"] == 1
    assert out["duplicate_reports"][0]["type"] == "duplicate_incident_id"
    assert out["duplicate_reports"][0]["report_count"] == 2
    # Conservative safety: highest reported severity used for prioritisation pending review.
    assert out["unassigned_incidents"][0]["severity"] == "Critical"
    assert out["suggested_department_recommendations"][0]["source_refs"] == ["X-1"]


def test_grouping_same_location_hazard_within_window_and_possible_duplicate(fixed_now):
    payload = {
        "incidents": [
            incident("I-1", "Flooded street, trapped family in house", timestamp="2026-12-18T10:00:00Z", address="Ward A, City"),
            incident("I-2", "Flooded street, trapped family in house", timestamp="2026-12-18T10:30:00Z", address="ward a city"),
            incident("I-3", "Flooded street, trapped family in house", timestamp="2026-12-18T20:00:00Z", address="Ward A, City"),
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["total_unique_incidents"] == 3
    assert len(out["incident_groups"]) == 2
    grouped = next(g for g in out["incident_groups"] if "I-1" in g["incident_ids"])
    assert grouped["incident_ids"] == ["I-1", "I-2"]
    assert grouped["report_count"] == 2
    assert any(
        d["type"] == "possible_duplicate" and set(d["incident_ids"]) == {"I-1", "I-2"}
        for d in out["duplicate_reports"]
    )
    assert any(c["type"] == "multi_report_location" for c in out["coordination_conflicts"])
    assert not any(
        d["type"] == "possible_duplicate" and "I-3" in d.get("incident_ids", [])
        for d in out["duplicate_reports"]
    )


def test_different_hazards_same_location_conflict(fixed_now):
    payload = {
        "incidents": [
            incident("H-1", "Flooded street", hazard_type="flood", timestamp="2026-12-18T10:00:00Z"),
            incident("H-2", "Fire on street", hazard_type="fire", timestamp="2026-12-18T10:20:00Z"),
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    conflict = next(c for c in out["coordination_conflicts"] if c["type"] == "hazard_mismatch_at_location")
    assert set(conflict["hazards"]) == {"flood", "fire"}
    assert len(out["incident_groups"]) == 2


def test_sos_duplicate_and_status_conflict(fixed_now):
    payload = {
        "sos_reports": [
            {"request_id": "SOS-1", "status": "Received"},
            {"request_id": "SOS-1", "status": "Dispatched"},
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["total_sos_reports"] == 1
    assert any(c["type"] == "sos_status_conflict" for c in out["coordination_conflicts"])
    assert any(d["type"] == "duplicate_sos_request_id" for d in out["duplicate_reports"])


@pytest.mark.parametrize(
    "payload,field",
    [
        ([], "$"),
        ({"incidents": "not-a-list"}, "incidents"),
        ({"incidents": [None]}, "incidents[0]"),
        ({"incidents": ["text"]}, "incidents[0]"),
        ({"sos_reports": {"id": "x"}}, "sos_reports"),
        ({"department_ai_outputs": {"rescue": "bad"}}, "department_ai_outputs.rescue"),
        ({"department_ai_outputs": "bad"}, "department_ai_outputs"),
        ({"admin_records": {"pending_acknowledgements": "bad"}}, "admin_records.pending_acknowledgements"),
        ({"admin_records": {"overdue_tasks": ["bad"]}}, "admin_records.overdue_tasks[0]"),
        ({"satellite_intelligence": [42]}, "satellite_intelligence[0]"),
        ({"tasks": [None]}, "tasks[0]"),
        ({"metadata": "bad"}, "metadata"),
    ],
)
def test_validation_errors_are_422_with_field_details(payload, field, fixed_now):
    with pytest.raises(ValidationError) as exc_info:
        run_analyze(payload, now_dt=fixed_now)
    assert exc_info.value.status_code == 422
    assert any(detail["field"] == field for detail in exc_info.value.details)


def test_null_top_level_fields_handled_as_missing(fixed_now):
    payload = {
        "incidents": None,
        "sos_reports": None,
        "department_ai_outputs": None,
        "admin_records": None,
        "satellite_intelligence": None,
        "tasks": None,
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["data_status"] == "no_data"
    assert out["total_unique_incidents"] == 0
    assert any("was null" in g["issue"] for g in out["data_freshness_and_gaps"])
    assert "No operational data was available" in out["consolidated_situation_report"]


def test_malformed_record_fields_do_not_crash(fixed_now):
    payload = {
        "incidents": [
            {
                "incident_id": "BAD-1",
                "description": 123,
                "hazard_type": [],
                "severity": 5,
                "address": None,
                "timestamp": "not-a-timestamp",
                "sources": 99,
                "verified": "maybe",
                "status": 7,
            }
        ],
        "admin_records": {"pending_acknowledgements": None, "overdue_tasks": None},
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["total_unique_incidents"] == 1
    incomplete = next(i for i in out["incomplete_reports"] if i["record_id"] == "BAD-1")
    for field in ("description", "hazard_type", "severity", "address", "timestamp", "status"):
        assert field in incomplete["missing_fields"] + incomplete["invalid_fields"]
    assert "sources" in incomplete["invalid_fields"]
    assert "verified" in incomplete["invalid_fields"]
    # Empty descriptions/hazard must not force a default department.
    assert out["suggested_department_recommendations"][0]["suggested_departments"] == []
    assert out["suggested_department_recommendations"][0]["insufficient_information"] is True


def test_missing_incident_id_synthetic_is_stable(fixed_now):
    payload = {
        "incidents": [
            {"description": "Trapped people in building", "hazard_type": "collapse", "severity": "High", "address": "X", "timestamp": "2026-12-18T10:00:00Z"},
            {"description": "Trapped people in building", "hazard_type": "collapse", "severity": "High", "address": "X", "timestamp": "2026-12-18T10:00:00Z"},
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["total_unique_incidents"] == 1
    assert out["unassigned_incidents"][0]["incident_id"].startswith("INC-AUTO-")
    assert out["duplicate_reports"][0]["type"] == "duplicate_incident_id"
    assert any("incident_id" in i["missing_fields"] for i in out["incomplete_reports"])


def test_priority_scoring_negation_and_evidence(fixed_now):
    payload = {
        "incidents": [
            incident(
                "P-1",
                "Trapped family, injured child, rising water",
                hazard_type="flood",
                severity="Medium",
                timestamp="2026-12-18T10:50:00Z",
                sources=["rescue", "medical"],
            ),
            incident(
                "P-2",
                "No trapped persons, no injuries, no immediate danger, power cut",
                hazard_type="other",
                severity="Medium",
                timestamp="2026-12-18T06:00:00Z",
                sources=["citizen"],
            ),
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assessments = {a["incident_id"]: a for a in out["priority_assessments"]}
    assert assessments["P-1"]["priority_level"] == "critical"
    assert assessments["P-1"]["priority_score"] == 100
    assert assessments["P-2"]["priority_level"] == "low"
    assert assessments["P-2"]["priority_score"] < 25
    factors_p2 = {f["factor"] for f in assessments["P-2"]["factors"]}
    assert "trapped_persons" not in factors_p2
    assert "injuries" not in factors_p2
    assert "reported_severity" in factors_p2
    negated_terms = {e["term"] for e in assessments["P-2"]["negated_evidence_excluded"]}
    assert "trapped" in negated_terms and "injuries" in negated_terms
    assert "Excluded" in assessments["P-2"]["explanation"]
    high_ids = {h["incident_id"] for h in out["high_priority_incidents"]}
    assert high_ids == {"P-1"}
    assert any(f["factor"] == "trapped_persons" for f in assessments["P-1"]["factors"])
    assert out["priority_config"]["thresholds"]["high"] == 55


def test_priority_thresholds_and_weights_are_configurable(fixed_now):
    payload = {"incidents": [incident("P-2", "No trapped persons, no injuries, no immediate danger, power cut", hazard_type="other", severity="Medium", timestamp="2026-12-18T06:00:00Z")]}
    permissive = Settings.from_env(
        {
            "AEGIS_PRIORITY_CRITICAL_THRESHOLD": "20",
            "AEGIS_PRIORITY_HIGH_THRESHOLD": "10",
            "AEGIS_PRIORITY_MEDIUM_THRESHOLD": "5",
        }
    )
    out = run_analyze(payload, settings=permissive, now_dt=fixed_now)
    assert out["priority_assessments"][0]["priority_level"] == "high"
    assert out["priority_config"]["thresholds"]["high"] == 10

    payload_trapped = {"incidents": [incident("T-1", "Trapped family", hazard_type="other", severity="Low", timestamp="2026-12-18T06:00:00Z")]}
    default_out = run_analyze(payload_trapped, now_dt=fixed_now)
    zero_trapped = Settings.from_env({"AEGIS_PRIORITY_WEIGHTS": json.dumps({"trapped_persons": 0})})
    reduced_out = run_analyze(payload_trapped, settings=zero_trapped, now_dt=fixed_now)
    assert default_out["priority_assessments"][0]["priority_score"] > reduced_out["priority_assessments"][0]["priority_score"]


def test_invalid_priority_config_rejected():
    with pytest.raises(ConfigError):
        Settings(priority_weights={"trapped_persons": -1})
    with pytest.raises(ConfigError):
        Settings(priority_high_threshold=90, priority_critical_threshold=50)
    with pytest.raises(ConfigError):
        Settings.from_env({"AEGIS_PRIORITY_WEIGHTS": json.dumps({"unknown_key": 10})})
    with pytest.raises(ConfigError):
        Settings.from_env({"AEGIS_USE_BEDROCK": "maybe"})
    with pytest.raises(ConfigError):
        Settings.from_env({"AEGIS_DATA_PROVIDER": "magic"})


def test_department_recommendations_explain_and_never_assign(fixed_now, deep_copy):
    payload = {
        "incidents": [
            incident(
                "R-1",
                "Trapped family with injured elder, blocked road and water shortage",
                hazard_type="flood",
                assigned_department=None,
            ),
            incident("R-2", "Trapped family in house", hazard_type="other", assigned_department="rescue"),
        ],
        "admin_records": {
            "unresolved_cross_department_requests": [
                {"from": "medical", "to": "rescue", "note": "Extraction"},
                {"from": "ghost", "to": "rescue", "note": "Unknown dept"},
            ]
        },
    }
    original = deep_copy(payload)
    out = run_analyze(payload, now_dt=fixed_now)
    assert payload == original  # never mutates input assignments
    rec = next(r for r in out["suggested_department_recommendations"] if r["incident_id"] == "R-1")
    assert set(rec["suggested_departments"]) == {"rescue", "medical", "food_resources", "security"}
    assert rec["autonomous_assignment"] is False
    assert rec["requires_admin_approval"] is True
    assert rec["current_assignment"] is None
    assert rec["reasons"] and all(entry["reasons"] for entry in rec["reasons"])
    assert any("evidence" in reason for entry in rec["reasons"] for reason in entry["reasons"])
    assert rec["coordination_requirements"]
    assert "never auto-assigned" in rec["note"].lower() or "never auto-assigned" in rec["note"]
    rec2 = next(r for r in out["suggested_department_recommendations"] if r["incident_id"] == "R-2")
    assert rec2["current_assignment"] == "rescue"
    assert rec2["autonomous_assignment"] is False
    assert rec2["additional_suggested_departments"] == []
    assert all(u["incident_id"] != "R-2" for u in out["unassigned_incidents"])
    assert any(c["type"] == "recommended_coordination" for c in out["cross_department_coordination"])
    assert any(c["type"] == "unresolved_cross_department_request" for c in out["cross_department_coordination"])
    assert any("unknown department 'ghost'" in g["issue"] for g in out["data_freshness_and_gaps"])


def test_insufficient_information_recommendation(fixed_now):
    payload = {"incidents": [incident("N-1", "Power cut at office", hazard_type="other")]}
    out = run_analyze(payload, now_dt=fixed_now)
    rec = out["suggested_department_recommendations"][0]
    assert rec["suggested_departments"] == []
    assert rec["insufficient_information"] is True
    assert "Insufficient information" in rec["reasoning"]


def test_stale_department_freshness_and_unknown_timestamp(fixed_now):
    payload = {
        "department_ai_outputs": {
            "rescue": {"generated_at": "2026-12-18T11:10:00Z", "operational_briefing": "Fresh update"},
            "medical": {"generated_at": "2026-12-18T08:00:00Z", "situation_report": "Old update"},
            "food_resources": {"situation_report": "No timestamp"},
            "security": {"generated_at": "2026-12-18T13:00:00Z", "situation_report": "Future timestamp"},
        }
    }
    out = run_analyze(payload, now_dt=fixed_now)
    depts = out["department_summaries"]
    assert depts["rescue"]["freshness"] == "fresh" and depts["rescue"]["stale"] is False
    assert depts["medical"]["freshness"] == "stale" and depts["medical"]["stale"] is True
    assert depts["medical"]["age_minutes"] == 195.0
    assert out["stale_departments"] == ["medical"]
    assert depts["food_resources"]["freshness"] == "unknown"
    assert depts["security"]["freshness"] == "unknown"
    issues = " ".join(g["issue"] for g in out["data_freshness_and_gaps"])
    assert "stale" in issues.lower()
    assert "missing a valid generated_at" in issues
    assert "future" in issues
    assert out["data_status"] == "partial"
    assert out["response_monitoring"]["stale_departments"] == ["medical"]


def test_fresh_all_connected_is_ok(fixed_now):
    payload = {
        "incidents": [incident("OK-1")],
        "sos_reports": [{"request_id": "SOS-OK", "status": "Received"}],
        "department_ai_outputs": all_connected_depts("2026-12-18T11:10:00Z"),
        "admin_records": {},
        "satellite_intelligence": [{"sensor": "Sentinel-2", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": "estimate_only"}],
        "tasks": [],
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["data_status"] == "ok"


def test_response_monitoring_pending_acks_and_tasks(fixed_now):
    payload = {
        "admin_records": {
            "pending_acknowledgements": [
                {"dept": "rescue", "incident_id": "A-1", "timestamp": "2026-12-18T08:00:00Z"},
                {"dept": "medical", "incident_id": "A-2", "timestamp": "2026-12-18T11:00:00Z"},
                {"dept": "security"},
            ],
            "overdue_tasks": [{"task_id": "ADMIN-1", "department": "food_resources"}],
        },
        "tasks": [
            {"task_id": "T1", "department": "rescue", "status": "assigned", "created_at": "2026-12-18T09:00:00Z"},
            {"task_id": "T2", "department": "medical", "status": "in_progress", "updated_at": "2026-12-18T07:00:00Z"},
            {"task_id": "T3", "department": "security", "status": "blocked", "due_at": "2026-12-18T10:00:00Z"},
            {"task_id": "T4", "department": "rescue", "status": "completed", "due_at": "2026-12-18T09:00:00Z"},
            {"task_id": "T5", "department": "rescue", "status": "acknowledged", "due_at": "2026-12-18T12:00:00Z", "created_at": "2026-12-18T11:00:00Z"},
            {"task_id": "T6", "department": "rescue", "status": "bogus"},
        ],
    }
    out = run_analyze(payload, now_dt=fixed_now)
    acks = out["pending_acknowledgements"]
    assert len(acks) == 3
    assert acks[0]["is_stale"] is True and acks[0]["age_minutes"] == 195.0
    assert acks[1]["is_stale"] is False
    assert any(i["record_type"] == "pending_acknowledgement" and "incident_id" in i["missing_fields"] for i in out["incomplete_reports"])
    counts = out["tasks_overview"]["counts"]
    assert counts["assigned"] == 1
    assert counts["acknowledged"] == 1
    assert counts["in_progress"] == 1
    assert counts["blocked"] == 1
    assert counts["completed"] == 1
    assert counts["unknown"] == 1
    delayed = {t["task_id"]: t for t in out["tasks_overview"]["delayed_tasks"]}
    assert set(delayed) == {"T1", "T2", "T3"}
    assert delayed["T1"]["delay_reason"] == "pending_too_long"
    assert delayed["T2"]["delay_reason"] == "stale_progress_update"
    assert delayed["T3"]["delay_reason"] == "past_due"
    assert out["tasks_overview"]["blocked_tasks"][0]["task_id"] == "T3"
    combined_ids = [str(t.get("task_id")) for t in out["delayed_or_overdue_tasks"]]
    assert "ADMIN-1" in combined_ids and "T1" in combined_ids
    assert out["response_monitoring"]["delayed_or_overdue_tasks_count"] == 4
    assert any(i["record_type"] == "task" and i["record_id"] == "T6" and "status" in i["invalid_fields"] for i in out["incomplete_reports"])


def test_satellite_estimates_never_upgraded_and_invalid_ignored(fixed_now):
    payload = {
        "incidents": [incident("S-1", "Flooded ward", hazard_type="flood")],
        "satellite_intelligence": [
            {
                "sensor": "Sentinel-2 L2A",
                "bbox_wgs84": [73.7, 19.9, 73.9, 20.1],
                "confidence": "estimate_only",
                "ground_truth": True,
                "verified": True,
                "incident_id": "S-1",
                "hazard_type": "fire",
            },
            {"sensor": "Sentinel-1", "bbox_wgs84": [200, 10, 201, 20]},
            {"sensor": "", "bbox_wgs84": [73, 19, 74, 20]},
            {"sensor": "Sentinel-2", "bbox_wgs84": [73.9, 19.9, 73.7, 20.1]},
        ],
    }
    out = run_analyze(payload, now_dt=fixed_now)
    sat = out["satellite_summary"]
    assert sat["available"] is True
    assert sat["count"] == 1
    assert sat["invalid_items_count"] == 3
    item = sat["items"][0]
    assert item["basis"] == "satellite_estimated"
    assert item["verification_level"] == "satellite_estimated"
    assert item["ground_truth"] is False
    assert item["requires_field_verification"] is True
    assert out["verification_summary"]["satellite_estimated_observations"] == 1
    assert any(c["type"] == "satellite_reported_hazard_discrepancy" for c in out["coordination_conflicts"])
    gap_text = " ".join(g["issue"] for g in out["data_freshness_and_gaps"])
    assert "claimed confirmed/ground truth" in gap_text
    assert "invalid bbox_wgs84" in gap_text
    assert any("satellite-item" in g.get("issue", "") or "Satellite item" in g.get("issue", "") for g in out["data_freshness_and_gaps"])


def test_satellite_missing_dataset_gap(fixed_now):
    out = run_analyze({"incidents": [incident("S-1")]}, now_dt=fixed_now)
    assert out["satellite_summary"]["available"] is False
    assert out["satellite_summary"]["count"] == 0
    assert any(g["module"] == "satellite_intelligence" and g["severity"] == "info" for g in out["data_freshness_and_gaps"])


def test_verification_levels_distinguished(fixed_now):
    payload = {
        "incidents": [
            incident("V-1", verified=True),
            incident("V-2", verification_status="field_verified", verified=None),
            incident("V-3", verified=False),
            incident("V-4", verification_status="reported_information", verified=None),
            incident("V-5", verification_status="officially_verified", verified=None),
        ]
    }
    out = run_analyze(payload, now_dt=fixed_now)
    by_basis = out["verification_summary"]["incidents_by_basis"]
    assert by_basis["officially_confirmed"] == 2
    assert by_basis["field_verified"] == 1
    assert by_basis["reported"] == 2
    assert by_basis["ai_detected"] == 0
    assert by_basis["satellite_estimated"] == 0
    levels = {i["incident_id"]: i["verification_level"] for i in out["unassigned_incidents"]}
    assert levels["V-1"] == "officially_confirmed"
    assert levels["V-2"] == "field_verified"
    assert levels["V-3"] == "reported"


def test_empty_payload_reports_no_data_not_misleading_zero_summary(fixed_now):
    out = run_analyze({}, now_dt=fixed_now)
    assert out["data_status"] == "no_data"
    assert out["sitrep_source"] == "deterministic_no_data"
    report = out["consolidated_situation_report"]
    assert "No operational data was available" in report
    assert "not a confirmed zero-incident situation" in report
    assert out["department_summaries"]["rescue"]["status"] == "unavailable"
    assert out["shortages_overview"]["unavailable_modules"] == ["rescue", "medical", "food_resources", "security"]
    assert out["shortages_overview"]["coverage"]["medical"] == "unavailable"
    assert out["response_monitoring"]["pending_acknowledgements_count"] == 0
    assert out["is_mock_ai"] is False


def test_missing_department_not_reported_as_zero(fixed_now):
    payload = {
        "incidents": [incident("M-1")],
        "department_ai_outputs": {"rescue": {"generated_at": "2026-12-18T11:10:00Z", "operational_briefing": "ok"}},
    }
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["department_summaries"]["medical"]["status"] == "unavailable"
    assert out["shortages_overview"]["coverage"]["medical"] == "unavailable"
    assert any(g["module"] == "medical" and "unknown, not zero" in g["issue"] for g in out["data_freshness_and_gaps"])


def test_mock_input_flagged_and_warned(fixed_now):
    payload = {"incidents": [incident("MK-1")], "metadata": {"is_mock": True, "source": "demo-fixture"}}
    out = run_analyze(payload, now_dt=fixed_now)
    assert out["is_mock_ai"] is True
    assert out["data_source"] == "demo-fixture"
    assert any("mock/demo" in g["issue"] for g in out["data_freshness_and_gaps"])
    assert "WARNING" in out["consolidated_situation_report"]
    assert out["situation_report_sections"]["is_mock_data"] is True


def test_pii_scrubbed_by_default_and_honoured_when_authorised(fixed_now):
    payload = {
        "incidents": [
            incident(
                "PII-1",
                "Trapped child; call 9876543210 or parent@example.com",
                hazard_type="flood",
                sources=["rescue"],
            )
        ],
        "admin_records": {
            "pending_acknowledgements": [
                {
                    "dept": "rescue",
                    "incident_id": "PII-1",
                    "timestamp": "2026-12-18T11:00:00Z",
                    "victim_name": "Asha",
                    "victim_phone": "9876543210",
                }
            ]
        },
    }
    out = run_analyze(payload, now_dt=fixed_now)
    serialized = json.dumps(out, ensure_ascii=False)
    assert "9876543210" not in serialized
    assert "parent@example.com" not in serialized
    assert "Asha" not in serialized
    assert out["pii_redacted"] is True
    ack = out["pending_acknowledgements"][0]
    assert ack["victim_name"] == "[REDACTED]"
    assert ack["victim_phone"] == "[REDACTED]"

    unredacted = run_analyze(payload, now_dt=fixed_now, redact_pii=False)
    assert unredacted["pii_redacted"] is False
    assert unredacted["pending_acknowledgements"][0]["victim_phone"] == "9876543210"


def test_bedrock_used_when_configured_and_falls_back_on_error(fixed_now):
    import io

    class FakeBedrock:
        def __init__(self, text=None, error=None):
            self.text = text
            self.error = error
            self.calls = []

        def invoke_model(self, **kwargs):
            self.calls.append(kwargs)
            if self.error:
                raise self.error
            return {"body": io.BytesIO(json.dumps({"content": [{"type": "text", "text": self.text}]}).encode())}

    payload = {"incidents": [incident("B-1")], "department_ai_outputs": all_connected_depts()}
    settings = Settings.from_env({"AEGIS_USE_BEDROCK": "true", "BEDROCK_MODEL_ID": "test-model"})

    fake_ok = FakeBedrock(text="Concise summary from authorised data only.")
    out_ok = AdministrationAIAnalyzer(now_dt=fixed_now, settings=settings, bedrock_client=fake_ok).analyze(payload).to_dict()
    assert out_ok["sitrep_source"] == "bedrock"
    assert "Concise summary from authorised data only." in out_ok["consolidated_situation_report"]
    assert fake_ok.calls[0]["modelId"] == "test-model"
    assert "disclaimer" in out_ok["consolidated_situation_report"].lower() or "decision support" in out_ok["consolidated_situation_report"].lower()

    fake_guard = FakeBedrock(text="I have dispatched rescue teams to the area.")
    out_guard = AdministrationAIAnalyzer(now_dt=fixed_now, settings=settings, bedrock_client=fake_guard).analyze(payload).to_dict()
    assert out_guard["sitrep_source"] == "deterministic_fallback"
    assert "I have dispatched" not in out_guard["consolidated_situation_report"]
    assert any(g["module"] == "bedrock" for g in out_guard["data_freshness_and_gaps"])

    fake_error = FakeBedrock(error=RuntimeError("bedrock unavailable"))
    out_error = AdministrationAIAnalyzer(now_dt=fixed_now, settings=settings, bedrock_client=fake_error).analyze(payload).to_dict()
    assert out_error["sitrep_source"] == "deterministic_fallback"
    assert "Administration situation report" in out_error["consolidated_situation_report"]

    fake_none = FakeBedrock(text="   ")
    out_none = AdministrationAIAnalyzer(now_dt=fixed_now, settings=settings, bedrock_client=fake_none).analyze(payload).to_dict()
    assert out_none["sitrep_source"] == "deterministic_fallback"


def test_no_bedrock_call_on_no_data(fixed_now):
    settings = Settings.from_env({"AEGIS_USE_BEDROCK": "true"})

    class ExplodingBedrock:
        def invoke_model(self, **kwargs):
            raise AssertionError("Bedrock should not be called when there is no data")

    out = AdministrationAIAnalyzer(now_dt=fixed_now, settings=settings, bedrock_client=ExplodingBedrock()).analyze({}).to_dict()
    assert out["sitrep_source"] == "deterministic_no_data"
    assert out["data_status"] == "no_data"


def test_situation_report_sections_and_cross_department_data(fixed_now):
    payload = {
        "incidents": [incident("SR-1", "Trapped family with injuries and no water", hazard_type="flood")],
        "department_ai_outputs": all_connected_depts(),
        "admin_records": {"unresolved_cross_department_requests": [{"from": "medical", "to": "rescue"}]},
        "satellite_intelligence": [{"sensor": "Sentinel-2", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "hazard_type": "flood"}],
    }
    out = run_analyze(payload, now_dt=fixed_now)
    sections = out["situation_report_sections"]
    assert sections["affected_areas"][0]["location"] == "Ward A, Nashik"
    assert sections["reported_needs"]
    assert any(h["hazard_type"] == "flood" for h in sections["possible_hazards"])
    assert sections["satellite_estimated_hazards"][0]["basis"] == "satellite_estimated"
    assert sections["verification_summary"]["incidents_by_basis"]["reported"] >= 1
    assert out["unresolved_incidents"][0]["incident_id"] == "SR-1"
