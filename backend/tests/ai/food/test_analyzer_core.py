"""Core analyzer tests: aggregation, inventory, allocations, delivery tracking, reports."""
import json
import os
import sys
from datetime import datetime, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ai.food.config import Settings
from app.ai.food.exceptions import ValidationError
from app.ai.food.services.analyzer import FoodResourcesAnalyzer

NOW = datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc)


def make_analyzer(**settings_overrides):
    settings = Settings(**settings_overrides)
    return FoodResourcesAnalyzer(settings=settings, now_dt=NOW)


def row(out, category):
    return [r for r in out["resource_demand_summary"] if r["category"] == category][0]


# ------------------------------------------------------------------ sample
def test_sample_regression(analyzer, sample_payload):
    out = analyzer.analyze(sample_payload).to_dict()
    assert out["data_status"] == "ok"
    # Duplicate REQ-201 excluded; victim report water 10 + REQ-202 300; blankets 5
    assert out["total_reported_demand"] == {"blankets": 5.0, "food": 150.0, "water": 310.0}
    assert len(out["duplicate_requests"]) == 1
    assert out["duplicate_requests"][0]["request_id"] == "REQ-201"
    # Water shortage and food surplus math
    water = row(out, "water")
    assert water["requested"] == 310.0
    assert water["available_usable"] == 100.0
    assert water["status"] == "SHORTAGE"
    assert water["shortage_quantity"] == 210.0
    food = row(out, "food")
    assert food["requested"] == 150.0
    assert food["available_usable"] == 200.0
    assert food["status"] == "SURPLUS"
    assert food["surplus_quantity"] == 50.0
    assert food["allocated"] == 80.0 and food["dispatched"] == 60.0 and food["delivered"] == 40.0
    # Blankets stock expired -> excluded and shortage
    blankets = row(out, "blankets")
    assert blankets["available_usable"] == 0.0
    assert blankets["status"] == "SHORTAGE"
    assert any(w["item_id"] == "INV-003" and w["status"] == "EXPIRED_DO_NOT_ALLOCATE" for w in out["expiry_warnings"])
    assert not any(i["item_id"] == "INV-003" for i in out["available_inventory"])
    assert any(i["item_id"] == "INV-003" and i["reason"] == "expired" for i in out["unavailable_inventory_items"])
    # Expiring soon + stale
    assert any(w["item_id"] == "INV-002" and w["status"] == "EXPIRING_SOON" for w in out["expiry_warnings"])
    assert any(w["item_id"] == "INV-003" for w in out["stale_inventory_warnings"])
    # Water rescue separated
    assert len(out["water_rescue_indicators"]) == 1
    assert "water rescue" not in " ".join(["water"])  # no rescue category item
    assert all(e["category"] != "water_rescue" for e in out["requirement_extractions"])
    # Deliveries: DLV-1 delivered, DLV-2 delayed + incomplete
    assert out["dispatch_vs_delivery_status"] == {"delivered": 1, "unknown": 1}
    delayed = out["delayed_or_incomplete_deliveries"]
    assert len(delayed) == 1 and delayed[0]["delivery_id"] == "DLV-2"
    assert delayed[0]["is_incomplete"] is True and delayed[0]["is_delayed"] is True
    # Every allocation requires officer approval and none is autonomous
    assert all(a["requires_officer_approval"] is True for a in out["suggested_allocations"])
    assert all(a["autonomous_action"] is False for a in out["suggested_allocations"])
    # Cross-department requirements kept separate, not in totals
    assert len(out["cross_department_requirements"]) == 1
    assert out["total_reported_demand"]["water"] == 310.0
    # High demand flags: Gangapur 300 = 2x median (150) with 3 locations
    flagged = [f["location"] for f in out["high_demand_location_flags"]]
    assert "Gangapur Road Camp" in flagged
    # Not mock; deterministic
    assert out["is_mock_ai"] is False
    assert out["sitrep_source"] == "deterministic"
    assert out["sensitivity_redacted"] is False


def test_sample_shared_stock_ledger_not_over_allocated(analyzer, sample_payload):
    out = analyzer.analyze(sample_payload).to_dict()
    water_allocs = [a for a in out["suggested_allocations"] if a["category"] == "water"]
    assert sum(a["suggested_quantity"] for a in water_allocs) == 100.0  # stock is 100, two locations demand 310
    assert any(a["allocation_status"] == "no_usable_stock_reported" for a in water_allocs)
    food_allocs = [a for a in out["suggested_allocations"] if a["category"] == "food"]
    assert sum(a["suggested_quantity"] for a in food_allocs) == 150.0
    # Blankets stock expired -> no allocation
    blanket_allocs = [a for a in out["suggested_allocations"] if a["category"] == "blankets"]
    assert all(a["suggested_quantity"] == 0.0 for a in blanket_allocs)


# ------------------------------------------------------------- duplicates
def test_duplicate_request_id_conflict_flagged(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"},
            {"request_id": "R1", "category": "food", "quantity_requested": 99, "location_name": "A", "urgency": "High"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["total_reported_demand"]["food"] == 10.0
    assert out["duplicate_requests"][0]["conflict"] is True
    assert "quantity_requested" in out["duplicate_requests"][0]["conflicting_fields"]


def test_suspected_duplicate_requests_excluded(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "Camp A", "urgency": "High"},
            {"request_id": "R2", "category": "food", "quantity_requested": 10, "location_name": "Camp A", "urgency": "High"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["total_reported_demand"]["food"] == 10.0
    assert len(out["suspected_duplicate_requests"]) == 1
    assert out["suspected_duplicate_requests"][0]["dropped_request_id"] == "R2"


def test_same_content_outside_window_counted():
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "Camp A", "urgency": "High", "created_at": "2026-12-18T00:00:00Z"},
            {"request_id": "R2", "category": "food", "quantity_requested": 10, "location_name": "Camp A", "urgency": "High", "created_at": "2026-12-18T02:00:00Z"},
        ]
    }
    out = make_analyzer(duplicate_fuzzy_window_minutes=10).analyze(payload).to_dict()
    assert out["total_reported_demand"]["food"] == 20.0
    assert out["suspected_duplicate_requests"] == []


def test_victim_report_duplicate_handling(analyzer):
    payload = {
        "victim_reports": [
            {"report_id": "P1", "incident_id": "I1", "description": "Need 5 blankets", "address": "Camp A", "severity": "High"},
            {"report_id": "P1", "incident_id": "I1", "description": "Need 5 blankets", "address": "Camp A", "severity": "High"},
            {"incident_id": "I1", "description": "Need 5 blankets", "address": "Camp A", "severity": "High"},
            {"incident_id": "I1", "description": "Need 2 blankets", "address": "Camp A", "severity": "High"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    # P1 duplicate removed, identical anonymous report removed, distinct report counted
    assert out["total_reported_demand"]["blankets"] == 7.0
    assert len(out["duplicate_victim_reports"]) == 2


# --------------------------------------------------------- malformed input
def test_invalid_top_level_payload_raises_validation_error(analyzer):
    with pytest.raises(ValidationError):
        analyzer.analyze([])
    with pytest.raises(ValidationError):
        analyzer.analyze("text")


def test_dataset_wrong_type_raises_422_details(analyzer):
    with pytest.raises(ValidationError) as exc:
        analyzer.analyze({"inventory": {"item_id": "x"}})
    err = exc.value
    assert err.status_code == 422
    assert err.details and err.details[0]["field"] == "inventory"


def test_null_and_malformed_records_do_not_crash(analyzer):
    payload = {
        "victim_reports": [None, "oops", {"incident_id": "I1", "description": ["bad"], "severity": "High"}],
        "resource_requests": [
            None,
            {"request_id": "R1", "category": None, "quantity_requested": 5},
            {"request_id": "R2", "category": "food", "quantity_requested": "abc", "location_name": "A", "urgency": "High"},
            {"request_id": "R3", "category": "food", "quantity_requested": -5, "location_name": "A", "urgency": "High"},
            {"request_id": "R4", "category": "food", "quantity_requested": None, "location_name": "A", "urgency": "High"},
        ],
        "inventory": [None, {"item_id": "I1", "category": "food", "quantity_available": None}],
        "distributions": [None, {"distribution_id": "D1", "category": None}],
        "deliveries": [None, "x", {"delivery_id": "D1", "status": 123}],
        "cross_department_requests": [None, {"category": "water_rescue", "quantity": 5}],
        "metadata": None,
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["data_status"] in ("partial", "no_data")
    assert out["input_issues"]
    # R4 has no valid quantity -> unquantified, not counted as one
    assert out["total_reported_demand"] == {}
    assert any(u["source_ref"] == "R4" for u in out["unquantified_requirements"])


def test_unknown_top_level_keys_listed_as_ignored(analyzer):
    out = analyzer.analyze({"resource_requests": [], "surprise": [1, 2]}).to_dict()
    assert out["ignored_input_fields"] == ["surprise"]


def test_numeric_strings_accepted_and_invalid_coordinates_flagged(analyzer):
    payload = {
        "resource_requests": [
            {
                "request_id": "R1",
                "category": "food",
                "quantity_requested": "25",
                "location_name": "Camp",
                "latitude": "99",
                "longitude": "abc",
                "urgency": "high",
            }
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["total_reported_demand"]["food"] == 25.0
    fields = {(i["field"], i["issue"]) for i in out["input_issues"]}
    assert ("latitude", "coordinate_out_of_range") in fields
    assert ("longitude", "invalid_number") in fields
    loc = out["location_demand_summary"][0]
    assert loc["max_urgency"] == "High"
    assert loc["latitude"] is None and loc["longitude"] is None


def test_missing_location_defaults_and_flagged(analyzer):
    out = analyzer.analyze(
        {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 5, "urgency": "High"}]}
    ).to_dict()
    assert out["location_demand_summary"][0]["location"] == "Unspecified Location"
    assert any(i["issue"] == "missing_location" for i in out["input_issues"])
    # Missing urgency defaults to Medium with issue
    out2 = analyzer.analyze(
        {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 5, "location_name": "A"}]}
    ).to_dict()
    assert out2["location_demand_summary"][0]["max_urgency"] == "Medium"
    assert any(i["issue"].startswith("missing_or_unknown_urgency") for i in out2["input_issues"])


def test_victim_report_text_urgency_hint_used_when_severity_missing(analyzer):
    out = analyzer.analyze({"victim_reports": [{"incident_id": "I1", "description": "Urgently need 5 blankets", "address": "Camp"}]}).to_dict()
    assert out["location_demand_summary"][0]["max_urgency"] == "High"
    assert out["requirement_extractions"][0]["urgency"] == "High"


# ---------------------------------------------------------------- inventory
def test_inventory_verification_and_unavailable_items(analyzer):
    payload = {
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 10, "warehouse_name": "W1", "last_updated": "2026-12-18T02:30:00Z", "verified": True},
            {"item_id": "I2", "category": "food", "quantity_available": 5, "warehouse_name": "W1", "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I3", "category": "water", "quantity_available": 0, "warehouse_name": "W2", "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I4", "category": "water", "quantity_available": 7, "warehouse_name": "W2", "expiry_date": "2026-12-01T00:00:00Z", "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I5", "category": "blankets", "quantity_available": 4, "warehouse_name": "W3", "last_updated": "2026-12-18T02:30:00Z", "verification_status": "field_verified"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    by_id = {i["item_id"]: i for i in out["available_inventory"]}
    assert by_id["I1"]["availability_status"] == "verified"
    assert by_id["I2"]["availability_status"] == "reported_unverified"
    assert by_id["I5"]["availability_status"] == "verified"
    assert "I3" not in by_id and "I4" not in by_id
    reasons = {i["item_id"]: i["reason"] for i in out["unavailable_inventory_items"]}
    assert reasons["I3"] == "zero_or_no_stock_reported"
    assert reasons["I4"] == "expired"
    vs = out["inventory_verification_summary"]
    assert vs["usable_quantity_total"] == 19.0
    assert vs["verified_usable_quantity_total"] == 14.0
    assert vs["reported_unverified_usable_quantity_total"] == 5.0


def test_inventory_duplicate_item_id_not_double_counted(analyzer):
    payload = {
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 10, "warehouse_name": "W1", "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I1", "category": "food", "quantity_available": 10, "warehouse_name": "W1", "last_updated": "2026-12-18T02:30:00Z"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["inventory_verification_summary"]["usable_quantity_total"] == 10.0
    assert any(i["issue"] == "duplicate_item_id_skipped" for i in out["input_issues"])


def test_stale_missing_invalid_future_timestamps_flagged(analyzer):
    payload = {
        "inventory": [
            {"item_id": "S1", "category": "food", "quantity_available": 10, "last_updated": "2026-12-15T00:00:00Z"},
            {"item_id": "S2", "category": "food", "quantity_available": 10},
            {"item_id": "S3", "category": "food", "quantity_available": 10, "last_updated": "not-a-date"},
            {"item_id": "S4", "category": "food", "quantity_available": 10, "last_updated": "2026-12-19T00:00:00Z"},
            {"item_id": "F1", "category": "food", "quantity_available": 10, "last_updated": "2026-12-18T02:30:00Z"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    stale = {w["item_id"]: w["reason"] for w in out["stale_inventory_warnings"]}
    assert stale["S1"] == "exceeds_freshness_threshold"
    assert stale["S2"] == "missing_last_updated_timestamp"
    assert stale["S3"] == "invalid_last_updated_timestamp"
    assert stale["S4"] == "last_updated_in_the_future"
    assert "F1" not in stale
    by_id = {i["item_id"]: i for i in out["available_inventory"]}
    assert by_id["F1"]["stale"] is False
    assert by_id["S1"]["stale"] is True
    # Fresh usable excludes stale items
    assert row(out, "food")["available_fresh"] == 10.0


def test_no_inventory_supplied_reports_unknown_not_zero(analyzer):
    out = analyzer.analyze(
        {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"}]}
    ).to_dict()
    assert any(g["code"] == "inventory_missing" for g in out["data_gaps"])
    assert row(out, "food")["inventory_data_available"] is False
    assert any(a["allocation_status"] == "no_usable_stock_reported" for a in out["suggested_allocations"])


# --------------------------------------------------------- math / basis
def test_shortage_surplus_math_and_estimated_basis(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 100, "location_name": "A", "urgency": "High"},
            {"request_id": "R2", "category": "medicines", "quantity_requested": 50, "location_name": "A", "urgency": "High"},
            {"request_id": "R3", "category": "blankets", "quantity_requested": 20, "location_name": "A", "urgency": "High"},
        ],
        "victim_reports": [
            {"incident_id": "I1", "description": "need about 10 food packets", "address": "B", "severity": "Medium"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 60, "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I2", "category": "medicines", "quantity_available": 50, "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I3", "category": "blankets", "quantity_available": 30, "last_updated": "2026-12-18T02:30:00Z"},
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    food = row(out, "food")
    assert food["requested"] == 110.0
    assert food["reported_requested"] == 100.0
    assert food["estimated_requested"] == 10.0
    assert food["status"] == "SHORTAGE" and food["shortage_quantity"] == 50.0
    meds = row(out, "medicines")
    assert meds["status"] == "BALANCED" and meds["net_gap"] == 0.0
    blankets = row(out, "blankets")
    assert blankets["status"] == "SURPLUS" and blankets["surplus_quantity"] == 10.0
    assert out["total_reported_demand_by_basis"]["food"] == {"reported": 100.0, "estimated": 10.0}


# ------------------------------------------------------------ allocations
def test_allocations_use_multiple_sources_without_exceeding_stock(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "water", "quantity_requested": 150, "location_name": "Camp A", "latitude": 19.99, "longitude": 73.78, "urgency": "Critical"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "water", "quantity_available": 80, "warehouse_name": "Near WH", "organisation": "Org Near", "latitude": 19.995, "longitude": 73.79, "last_updated": "2026-12-18T02:30:00Z"},
            {"item_id": "I2", "category": "water", "quantity_available": 100, "warehouse_name": "Far WH", "organisation": "Org Far", "latitude": 20.5, "longitude": 74.5, "last_updated": "2026-12-18T02:30:00Z"},
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    positive = [a for a in out["suggested_allocations"] if a["suggested_quantity"] > 0]
    assert len(positive) == 2
    assert positive[0]["source_item_id"] == "I1" and positive[0]["suggested_quantity"] == 80.0
    assert positive[1]["source_item_id"] == "I2" and positive[1]["suggested_quantity"] == 70.0
    assert sum(a["suggested_quantity"] for a in positive) == 150.0
    assert all(a["requires_officer_approval"] for a in positive)
    # Organisation exposure/remaining recorded
    orgs = {o["organisation"]: o for o in out["organisation_summary"]}
    assert orgs["Org Near"]["suggested_units_from_org"] == 80.0
    assert orgs["Org Near"]["remaining_reported_stock_after_suggestions"] == 0.0
    assert orgs["Org Far"]["remaining_reported_stock_after_suggestions"] == 30.0
    # No further location should be recommended that exhausted warehouse
    payload2 = dict(payload)
    payload2["resource_requests"] = payload["resource_requests"] + [
        {"request_id": "R2", "category": "water", "quantity_requested": 20, "location_name": "Camp B", "urgency": "High"}
    ]
    out2 = analyzer.analyze(payload2).to_dict()
    camp_b_allocs = [a for a in out2["suggested_allocations"] if a["destination"] == "Camp B"]
    by_source = {a["source_item_id"]: a["suggested_quantity"] for a in camp_b_allocs if a["source_item_id"]}
    assert by_source.get("I2") == 20.0
    assert "I1" not in by_source
    total_water = sum(a["suggested_quantity"] for a in out2["suggested_allocations"] if a["category"] == "water")
    assert total_water == 170.0  # 80 + 90; stock 180


def test_allocations_missing_coordinates_no_crash_and_stale_source_flagged(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 5, "location_name": "Camp", "urgency": "High"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 10, "warehouse_name": "W1", "last_updated": "2026-12-10T00:00:00Z"}
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    positive = [a for a in out["suggested_allocations"] if a["suggested_quantity"] > 0]
    assert positive[0]["distance_km"] is None
    assert positive[0]["source_record_stale"] is True
    assert "stale record" in positive[0]["reasoning"]


def test_single_source_dependency_and_supply_gaps(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "medicines", "quantity_requested": 50, "location_name": "Camp", "urgency": "Critical"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "medicines", "quantity_available": 20, "warehouse_name": "W1", "organisation": "OnlyOrg", "last_updated": "2026-12-18T02:30:00Z"}
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    deps = out["supply_gaps_and_dependencies"]["dependencies"]
    assert deps["single_source_categories"][0]["organisation"] == "OnlyOrg"
    gaps = out["supply_gaps_and_dependencies"]["supply_gaps"]
    assert gaps[0]["category"] == "medicines" and gaps[0]["gap"] == 30.0
    assert gaps[0]["autonomous_action_taken"] is False


def test_high_demand_absolute_threshold():
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 600, "location_name": "Big Camp", "urgency": "High"},
            {"request_id": "R2", "category": "food", "quantity_requested": 10, "location_name": "Small Camp", "urgency": "High"},
        ]
    }
    out = make_analyzer(high_demand_absolute_threshold=500.0).analyze(payload).to_dict()
    flags = {f["location"]: f for f in out["high_demand_location_flags"]}
    assert "Big Camp" in flags
    assert "Small Camp" not in flags
    loc = [l for l in out["location_demand_summary"] if l["location"] == "Big Camp"][0]
    assert loc["high_demand"] is True


# --------------------------------------------------------------- deliveries
def test_delivery_flags_delayed_blocked_incomplete_cancelled(analyzer):
    payload = {
        "deliveries": [
            {"delivery_id": "D1", "status": "Dispatched", "expected_delivery_at": "2026-12-17T00:00:00Z"},
            {"delivery_id": "D2", "status": "Delayed", "reason": "road blocked"},
            {"delivery_id": "D3", "status": "Blocked"},
            {"delivery_id": "D4", "status": "Partially Delivered"},
            {"delivery_id": "D5", "status": "Cancelled"},
            {"delivery_id": "D6", "status": "MysteryStatus"},
            {"delivery_id": "D7"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    delayed_ids = {d["delivery_id"]: d for d in out["delayed_or_incomplete_deliveries"]}
    assert delayed_ids["D1"]["is_delayed"] is True and delayed_ids["D1"]["is_overdue"] is True
    assert delayed_ids["D2"]["is_delayed"] is True
    assert delayed_ids["D3"]["is_blocked"] is True
    assert delayed_ids["D4"]["is_incomplete"] is True
    assert "D5" not in delayed_ids
    assert [d["delivery_id"] for d in out["cancelled_deliveries"]] == ["D5"]
    summary = out["delivery_status_summary"]
    assert summary["cancelled"] == 1
    assert summary["records_missing_status"] == 1
    issues = [(i.get("field"), i["issue"]) for i in out["input_issues"]]
    assert ("status", "unrecognised_delivery_status") in issues
    assert ("status", "missing_delivery_status") in issues


def test_unacknowledged_assignments_and_acknowledged(analyzer):
    payload = {
        "deliveries": [
            {"delivery_id": "D1", "status": "Assigned", "assigned_to": "Org A", "assigned_at": "2026-12-17T20:00:00Z"},
            {"delivery_id": "D2", "status": "Assigned", "assigned_to": "Org B", "assigned_at": "2026-12-18T02:00:00Z"},
            {"delivery_id": "D3", "status": "Assigned", "assigned_to": "Org C", "assigned_at": "2026-12-17T20:00:00Z", "acknowledged": True},
            {"delivery_id": "D4", "status": "Assigned", "assigned_at": "2026-12-17T20:00:00Z"},
        ],
        "assignments": [
            {"assignment_id": "A1", "status": "Assigned", "assigned_to": "Org D", "assigned_at": "2026-12-17T18:00:00Z"},
            {"assignment_id": "A2", "status": "Assigned", "assigned_to": "Org E", "assigned_at": "2026-12-17T18:00:00Z", "acknowledged_at": "2026-12-17T19:00:00Z"},
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    unacked = {e["record_id"]: e for e in out["unacknowledged_assignments"]}
    assert set(unacked) == {"D1", "D2", "D4", "A1"}
    assert unacked["D1"]["acknowledgement_overdue"] is True
    assert unacked["D2"]["acknowledgement_overdue"] is False
    assert unacked["D4"]["assigned_to"] is None
    assert out["delivery_status_summary"]["unacknowledged_assignments"] == 4
    assert any(i.get("issue") == "missing_assignee" for i in out["input_issues"])


def test_outstanding_requirements_math(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 100, "location_name": "Camp A", "urgency": "High"},
            {"request_id": "R2", "category": "water", "quantity_requested": 50, "location_name": "Camp A", "urgency": "High"},
        ],
        "distributions": [
            {"distribution_id": "D1", "category": "food", "quantity_allocated": 100, "quantity_dispatched": 80, "quantity_delivered": 60, "location_name": "Camp A"},
            {"distribution_id": "D2", "category": "water", "quantity_allocated": 60, "quantity_dispatched": 50, "quantity_delivered": 50, "location_name": "Camp A"},
            {"distribution_id": "D1", "category": "food", "quantity_allocated": 100, "quantity_dispatched": 80, "quantity_delivered": 60},
        ],
    }
    out = analyzer.analyze(payload).to_dict()
    rows = {r["category"]: r for r in out["outstanding_requirements"]["by_category"]}
    assert rows["food"]["outstanding"] == 40.0
    assert rows["water"]["outstanding"] == 0.0  # never negative
    assert any(d["type"] == "duplicate_distribution_id" for d in out["duplicate_requests"])
    loc = [l for l in out["location_demand_summary"] if l["location"] == "Camp A"][0]
    assert loc["delivered_reported"] == {"food": 60.0, "water": 50.0}
    assert loc["outstanding_after_reported_deliveries"] == 40.0


def test_distribution_inconsistent_quantities_flagged(analyzer):
    payload = {
        "distributions": [
            {"distribution_id": "D1", "category": "food", "quantity_allocated": 10, "quantity_dispatched": 20, "quantity_delivered": 30}
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    issues = {i["issue"] for i in out["input_issues"]}
    assert "delivered_exceeds_dispatched_reported" in issues
    assert "dispatched_exceeds_allocated_reported" in issues


# ---------------------------------------------------------------- reports
def test_no_data_report_is_explicit(analyzer):
    out = analyzer.analyze({}).to_dict()
    assert out["data_status"] == "no_data"
    assert out["sitrep_source"] == "deterministic_no_data"
    assert "no demand, stock, shortage or delivery" in out["situation_report"].lower()
    assert any(g["code"] == "demand_data_missing" for g in out["data_gaps"])
    assert any(g["code"] == "inventory_missing" for g in out["data_gaps"])
    assert out["is_mock_ai"] is False


def test_partial_data_status_on_input_issues(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 5, "location_name": "A", "urgency": "bogus"}
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert out["data_status"] == "partial"
    assert out["input_issues"]


def test_mock_metadata_flagged_not_live(analyzer, sample_payload):
    payload = dict(sample_payload)
    payload["metadata"] = {"is_mock": True, "source": "demo_sample"}
    out = analyzer.analyze(payload).to_dict()
    assert out["is_mock_ai"] is True
    assert out["mock_data_warning"]
    assert any(g["code"] == "mock_data" for g in out["data_gaps"])
    assert out["data_source"] == "demo_sample"


def test_raw_victim_description_not_echoed(analyzer):
    payload = {
        "victim_reports": [
            {
                "incident_id": "I1",
                "description": "Ramesh Kumar phone 9876543210 needs 5 blankets at Camp A",
                "address": "Camp A",
                "severity": "High",
            }
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    serialized = json.dumps(out, ensure_ascii=False)
    assert "9876543210" not in serialized
    assert "Ramesh" not in serialized
    assert out["total_reported_demand"]["blankets"] == 5.0


def test_incident_grouping(analyzer):
    payload = {
        "victim_reports": [
            {"report_id": "P1", "incident_id": "I1", "description": "Need 5 blankets for 4 people", "address": "Camp A", "severity": "High"},
            {"report_id": "P2", "incident_id": "I1", "description": "Need 10 drinking water bottles", "address": "Camp A", "severity": "Critical"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert len(out["incident_demand_summary"]) == 1
    inc = out["incident_demand_summary"][0]
    assert inc["incident_id"] == "I1"
    assert inc["categories"] == {"blankets": 5.0, "water": 10.0}
    assert inc["max_urgency"] == "Critical"
    assert inc["affected_population_max"] == 4
    assert inc["source_refs"] == ["P1", "P2"]


def test_cross_department_normalized_and_invalid_skipped(analyzer):
    payload = {
        "cross_department_requests": [
            {"request_id": "C1", "from_department": "Medical", "category": "water", "quantity": 50, "reason": "ORS preparation"},
            {"from_department": "Rescue", "category": "water_rescue", "quantity": 5},
            {"from_department": "Rescue", "category": "food", "quantity": "bad"},
        ]
    }
    out = analyzer.analyze(payload).to_dict()
    assert len(out["cross_department_requirements"]) == 2
    assert out["cross_department_requirements"][0]["quantity"] == 50.0
    assert out["cross_department_requirements"][1]["quantity_known"] is False
    assert out["total_reported_demand"] == {}
    assert any(i["dataset"] == "cross_department_requests" and i["issue"] == "invalid_or_rescue_category" for i in out["input_issues"])


def test_sensitivity_redaction(analyzer, sample_payload):
    out = analyzer.analyze(sample_payload, redact_sensitive=True).to_dict()
    assert out["sensitivity_redacted"] is True
    assert all(i["warehouse_name"] is None and i["latitude"] is None for i in out["available_inventory"])
    assert all(a["source_warehouse"] is None and a["source_organisation"] is None for a in out["suggested_allocations"])
    assert out["organisation_summary"] == []
    # Aggregate figures still available for authorised decision support
    assert row(out, "water")["available_usable"] == 100.0


# ---------------------------------------------------------------- bedrock
class FakeBedrock:
    def __init__(self, text=None, payload=None, exc=None):
        self.text = text
        self.payload = payload
        self.exc = exc
        self.calls = []

    def invoke_model(self, **kwargs):
        self.calls.append(kwargs)

        class Body:
            def __init__(self, data):
                self._data = data

            def read(self):
                return self._data

        if self.exc:
            raise self.exc
        data = self.payload if self.payload is not None else json.dumps({"content": [{"text": self.text}]})
        return {"body": Body(data.encode("utf-8"))}


def test_bedrock_success_grounded_numbers(analyzer):
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 100, "location_name": "A", "urgency": "High"}
        ],
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 40, "last_updated": "2026-12-18T02:30:00Z"}
        ],
    }
    fake = FakeBedrock(text="Reported demand for food is 100 units across 1 location; shortage 60 units. Officer approval required.")
    settings = Settings(use_bedrock=True, bedrock_model_id="custom.model-id")
    out = FoodResourcesAnalyzer(settings=settings, now_dt=NOW, bedrock_client=fake).analyze(payload).to_dict()
    assert out["sitrep_source"] == "bedrock"
    assert "100" in out["situation_report"]
    assert fake.calls and fake.calls[0]["modelId"] == "custom.model-id"
    assert out["total_reported_demand"]["food"] == 100.0  # structured figures unchanged


def test_bedrock_prohibited_action_claim_falls_back(analyzer):
    payload = {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"}]}
    fake = FakeBedrock(text="Food has been dispatched by the AI to location A.")
    out = FoodResourcesAnalyzer(settings=Settings(use_bedrock=True), now_dt=NOW, bedrock_client=fake).analyze(payload).to_dict()
    assert out["sitrep_source"] == "deterministic_fallback"
    assert out["sitrep_fallback_reason"] == "prohibited_autonomous_action_claim"


def test_bedrock_ungrounded_number_falls_back():
    payload = {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"}]}
    fake = FakeBedrock(text="Demand is 10 units and 999 trucks are on the way.")
    out = FoodResourcesAnalyzer(settings=Settings(use_bedrock=True), now_dt=NOW, bedrock_client=fake).analyze(payload).to_dict()
    assert out["sitrep_source"] == "deterministic_fallback"
    assert out["sitrep_fallback_reason"] == "ungrounded_number_in_bedrock_output"


def test_bedrock_skipped_for_no_data_and_mock():
    fake = FakeBedrock(text="Imaginary report")
    out = FoodResourcesAnalyzer(settings=Settings(use_bedrock=True), now_dt=NOW, bedrock_client=fake).analyze({}).to_dict()
    assert out["sitrep_source"] == "deterministic_no_data"
    assert fake.calls == []
    payload = {
        "resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"}],
        "metadata": {"is_mock": True},
    }
    out2 = FoodResourcesAnalyzer(settings=Settings(use_bedrock=True), now_dt=NOW, bedrock_client=fake).analyze(payload).to_dict()
    assert out2["sitrep_source"] == "deterministic"
    assert fake.calls == []


def test_bedrock_empty_response_falls_back():
    payload = {"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 10, "location_name": "A", "urgency": "High"}]}
    fake = FakeBedrock(text="   ")
    out = FoodResourcesAnalyzer(settings=Settings(use_bedrock=True), now_dt=NOW, bedrock_client=fake).analyze(payload).to_dict()
    assert out["sitrep_source"] == "deterministic_fallback"
    assert out["sitrep_fallback_reason"] == "empty_bedrock_text"
