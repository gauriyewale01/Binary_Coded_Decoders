import math
import pytest
from tests.ai.security.conftest import NOW, report


def run(analyzer, reports=None, **kw):
    p = {"victim_reports": reports or []}
    p.update(kw)
    return analyzer.analyze(p).to_dict()


def inc(out, i):
    return next(x for x in out["incident_summaries"] if x["incident_id"] == i)


def test_empty_payload_is_not_misleading(analyzer):
    o = analyzer.analyze({}).to_dict()
    assert o["total_incidents_analyzed"] == 0 and "not indicate that conditions are safe" in o["situation_report"]


@pytest.mark.parametrize("payload", [None, [], "x", 5, {"victim_reports": "oops"}, {"victim_reports": None},
                                     {"victim_reports": [None, 5, "s", [], {}]}])
def test_bad_payload_never_raises(analyzer, payload):
    o = analyzer.analyze(payload).to_dict()
    assert isinstance(o["data_quality"], list)


@pytest.mark.parametrize("lat,lon", [("abc", 1), (91, 10), (10, 181), (math.nan, 5), (True, False), (0, 0), (None, 5)])
def test_invalid_coordinates_are_dropped_not_crashing(analyzer, lat, lon):
    o = run(analyzer, [report(lat=lat, lon=lon)])
    assert inc(o, "R1")["latitude"] is None
    assert any("coordinates" in q["issue"] for q in o["data_quality"]) or lat is None


@pytest.mark.parametrize("ts", [None, "", "not-a-date", "2026-13-45T00:00:00Z", [], {}, -5, True])
def test_invalid_timestamps(analyzer, ts):
    o = run(analyzer, [report(ts=ts)])
    assert inc(o, "R1")["timestamp"] is None
    assert any(q["issue"] in ("missing_timestamp", "invalid_timestamp") for q in o["data_quality"])
    assert "undated_report" in o["field_verification_requirements"][0]["reasons"]


def test_epoch_and_naive_timestamps(analyzer):
    o = run(analyzer, [report("A", ts=1797584400), report("B", ts="2026-12-18T08:30:00")])
    assert inc(o, "A")["timestamp"] and inc(o, "B")["timestamp"].endswith("+00:00")


def test_empty_description_and_null_fields(analyzer):
    o = run(analyzer, [report(desc=None), report("R2", desc="  ", status=None, severity=None, addr=None)])
    assert inc(o, "R1")["categories"] == ["insufficient_information"]
    assert any(q["issue"] == "empty_description" for q in o["data_quality"])


def test_missing_id_gets_placeholder(analyzer):
    r = report(); r.pop("incident_id")
    o = run(analyzer, [r])
    assert inc(o, "UNIDENTIFIED-1")


def test_negated_report_is_not_a_blockage(analyzer):
    o = run(analyzer, [report(desc="No road blocked, route is clear")])
    assert o["reported_road_blockages"] == [] and "blocked_road" in inc(o, "R1")["negated_categories"]
    assert inc(o, "R1")["priority"] == "Low"


def test_evacuation_request_is_not_official_order(analyzer):
    o = run(analyzer, [report(desc="stranded families need evacuation")])
    e = o["evacuation_requirements"][0]
    assert e["official_evacuation_order_status"] == "not_claimed" and "NOT an official" in e["note"]
    assert o["conflicting_or_outdated_alerts"] == []


def test_claimed_order_without_notice_is_flagged_and_matching_notice_confirms(analyzer):
    r = report(desc="evacuation ordered for Ward 4", addr="Ward 4")
    o = run(analyzer, [r])
    assert any(a["type"] == "unconfirmed_evacuation_claim" for a in o["conflicting_or_outdated_alerts"])
    n = [{"notice_id": "E1", "status": "active", "area": "Ward 4", "updated_at": "2026-12-18T07:00:00Z"}]
    o = run(analyzer, [r], evacuation_notices=n)
    assert not any(a["type"] == "unconfirmed_evacuation_claim" for a in o["conflicting_or_outdated_alerts"])
    n[0]["status"] = "lifted"
    o = run(analyzer, [r], evacuation_notices=n)
    assert o["evacuation_requirements"][0]["official_evacuation_order_status"] == "matching_notice_not_active"


def test_priority_uses_content_not_only_label(analyzer):
    o = run(analyzer, [report("A", desc="people trapped, need evacuation", sev="Low"),
                       report("B", desc="traffic jam", sev="Low", lat=21, lon=74, addr="Elsewhere")])
    assert inc(o, "A")["priority"] in ("High", "Critical") and inc(o, "B")["priority"] == "Low"
    assert inc(run(analyzer, [report(sev="banana")]), "R1")["priority_basis"][0].endswith("missing_or_invalid")


def test_closed_incidents_excluded_from_actions(analyzer):
    o = run(analyzer, [report(status="Resolved")])
    assert o["pending_and_unresolved"] == 0 and o["reported_road_blockages"] == [] and o["field_verification_requirements"] == []


def test_geographic_clustering_by_distance_not_string(analyzer):
    o = run(analyzer, [report("A", lat=20.0050, lon=73.7900, addr="Godavari Bridge"),
                       report("B", lat=20.0052, lon=73.7902, addr="Old Bridge Nashik", desc="bridge cracked badly"),
                       report("C", lat=20.0500, lon=73.8500, addr="Godavari Bridge", desc="bridge cracked badly")])
    assert inc(o, "A")["cluster_id"] == inc(o, "B")["cluster_id"] != inc(o, "C")["cluster_id"]


def test_cluster_by_address_only_when_no_coordinates(analyzer):
    o = run(analyzer, [report("A", lat=None, lon=None, addr="Ward 4"), report("B", lat=None, lon=None, addr=" ward 4. ")])
    assert inc(o, "A")["cluster_id"] == inc(o, "B")["cluster_id"]
    assert len(o["repeated_reports"]) == 1


def test_duplicate_detection(analyzer):
    o = run(analyzer, [report("A", desc="Road blocked by fallen tree near bridge"),
                       report("B", desc="road blocked by fallen tree near the bridge", ts="2026-12-18T08:55:00Z"),
                       report("C", desc="gas leak smell", ts="2026-12-18T08:56:00Z")])
    assert inc(o, "B")["possible_duplicate_of"] == "A" and inc(o, "C")["possible_duplicate_of"] is None
    assert o["category_counts"]["blocked_road"] == 1
    assert o["repeated_reports"][0]["possible_duplicate_count"] == 1


def test_same_id_merged_keep_latest(analyzer):
    o = run(analyzer, [report("A", ts="2026-12-18T08:00:00Z", desc="road blocked"),
                       report("A", ts="2026-12-18T08:40:00Z", desc="road reopened and cleared")])
    assert o["total_incidents_analyzed"] == 1 and "blocked_road" in inc(o, "A")["negated_categories"]
    assert any(q["issue"] == "duplicate_id_merged_latest_kept" for q in o["data_quality"])


def test_genuine_conflict_detected_and_non_conflict_not(analyzer):
    o = run(analyzer, [report("A", desc="road blocked by landslide", ts="2026-12-18T07:00:00Z"),
                       report("B", desc="road reopened and passable", ts="2026-12-18T08:00:00Z", lat=20.0051)])
    c = [a for a in o["conflicting_or_outdated_alerts"] if a["type"] == "conflicting_reports"]
    assert len(c) == 1 and c[0]["latest_report_says"] == "absent_or_resolved"
    o = run(analyzer, [report("A", desc="road blocked"), report("B", desc="bridge cracked", lat=20.0051)])
    assert not [a for a in o["conflicting_or_outdated_alerts"] if a["type"] == "conflicting_reports"]


def test_unverified_reports_not_all_flagged_identically(analyzer):
    o = run(analyzer, [report("A", desc="people trapped, need evacuation", sev="High"),
                       report("B", desc="noise complaint", lat=21.0, lon=74.0, addr="Far", sev="Low")])
    ids = {x["incident_id"]: x["reasons"] for x in o["field_verification_requirements"]}
    assert "A" in ids and "B" not in ids
    assert any(q["issue"] == "routine_unverified_reports_not_listed" for q in o["data_quality"])


def test_field_verified_not_requested(analyzer):
    o = run(analyzer, [report(desc="trapped", sev="Critical", field_verified=True), report("R2", desc="trapped", field_verified="false", lat=22, lon=75, addr="X")])
    assert [x["incident_id"] for x in o["field_verification_requirements"]] == ["R2"]  # string "false" is not truthy


def test_stale_information(analyzer):
    o = run(analyzer, [report(ts="2026-12-17T08:00:00Z", status="Acknowledged")])
    assert inc(o, "R1")["stale"] and "stale_report" in o["field_verification_requirements"][0]["reasons"]


def test_unacknowledged_and_delayed_tasks(analyzer):
    o = run(analyzer, [report("A", ts="2026-12-18T08:00:00Z", sev="High"), report("B", ts="2026-12-18T08:58:00Z", lat=22, lon=75, addr="X"),
                       report("C", ts="2026-12-18T07:00:00Z", status="Acknowledged", lat=23, lon=76, addr="Y")],
               security_updates=[{"task_id": "T1", "status": "assigned", "due_at": "2026-12-18T08:00:00Z"},
                                 {"task_id": "T2", "status": "pending", "created_at": "2026-12-18T07:00:00Z"},
                                 {"task_id": "T3", "status": "completed", "due_at": "2026-12-18T01:00:00Z"},
                                 {"task_id": "T4", "status": "assigned", "due_at": "2026-12-18T12:00:00Z"},
                                 "garbage"])
    d = {x.get("incident_id") or x.get("task_id"): x for x in o["delayed_requests"]}
    assert set(d) == {"A", "T1", "T2"}
    assert d["T1"]["reason"] == "past_due" and d["T2"]["reason"] == "unacknowledged_beyond_threshold"
    assert any(q["source"] == "security_tasks" for q in o["data_quality"])


def test_satellite_uncertain_never_confirms(analyzer):
    sat = [{"id": "S1", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": 0.2, "observed_at": "2026-12-10T00:00:00Z", "sensor": "Sentinel-2"},
           {"id": "S2", "bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": "high", "observed_at": "2026-12-18T06:00:00Z"},
           {"id": "BAD", "bbox_wgs84": [10, 10, 5, 5]}, {"id": "BAD2", "bbox_wgs84": "x"}]
    o = run(analyzer, [report(desc="area flooded")], satellite_intelligence=sat)
    obs = {s["satellite_id"]: s for s in inc(o, "R1")["satellite_observations"]}
    assert obs["S1"]["uncertain"] and set(obs["S1"]["uncertain_reasons"]) == {"confidence_below_threshold", "observation_stale"}
    assert not obs["S2"]["uncertain"]
    assert all(s["confirmed_ground_condition"] is False and s["basis"] == "satellite_estimate" for s in obs.values())
    assert inc(o, "R1")["verification_state"] == "victim_reported"
    assert len([q for q in o["data_quality"] if q["source"] == "satellite"]) == 2
    assert o["potentially_unsafe_areas"][0]["basis"] == "victim_reported"


def test_satellite_alone_does_not_create_unsafe_area(analyzer):
    o = run(analyzer, [report(desc="noise complaint")], satellite_intelligence=[{"bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": 0.9}])
    assert o["potentially_unsafe_areas"] == []


def test_notice_conflict_stale_superseded(analyzer):
    n = [{"notice_id": "A", "status": "active", "area": "Ward 4", "shelter": "School 1", "updated_at": "2026-12-18T08:00:00Z"},
         {"notice_id": "B", "status": "active", "area": "ward 4", "shelter": "Hall 2", "updated_at": "2026-12-18T08:00:00Z"},
         {"notice_id": "C", "status": "active", "area": "Ward 9", "updated_at": "2026-12-10T08:00:00Z"},
         {"notice_id": "D", "status": "lifted", "area": "Ward 9", "updated_at": "2026-12-11T08:00:00Z"},
         {"notice_id": "E", "status": "active", "area": "Ward 1"}]
    t = {a["type"] for a in run(analyzer, [], evacuation_notices=n)["conflicting_or_outdated_alerts"]}
    assert {"conflicting_instruction", "outdated_instruction", "superseded_instruction_still_active", "undated_instruction"} <= t
    fresh = [{"notice_id": "A", "status": "active", "area": "Ward 4", "shelter": "School 1", "updated_at": "2026-12-18T08:00:00Z"}]
    assert run(analyzer, [], evacuation_notices=fresh)["conflicting_or_outdated_alerts"] == []


def test_cross_department_sanitised(analyzer):
    o = run(analyzer, [report(desc="two injured, family trapped, no food")],
            department_updates=[{"from_department": "Rescue", "request": "Cordon support", "patrol_routes": ["secret"], "officer_location": [1, 2]},
                                {"from_department": "Medical", "request": "Patrol route via Gangapur road"}, "x"])
    assert all(set(r) == {"from_department", "request", "incident_id", "status", "basis"} for r in o["cross_department_requests"])
    assert o["cross_department_requests"][1]["request"].startswith("[redacted")
    assert {a["department"] for a in o["cross_department_assistance"]} == {"Medical", "Rescue", "Food & Resources"}
    assert "secret" not in str(o)


def test_output_contains_no_sensitive_keys(analyzer):
    o = str(run(analyzer, [report(patrol_route="X", officer_location="Y", deployment="Z")]))
    assert "patrol_route" not in o and "officer_location" not in o and "deployment" not in o


def test_priority_order_and_labels(analyzer):
    o = run(analyzer, [report("A", desc="noise", sev="Low", lat=21, lon=74, addr="Q"), report("B", desc="trapped need evacuation", sev="Critical")])
    assert [i["incident_id"] for i in o["incident_summaries"]] == ["B", "A"]
    assert o["ai_generated"] is True and o["sitrep_source"] == "rule_based"


def test_bedrock_failure_falls_back(monkeypatch):
    from app.ai.security.services.analyzer import SecurityAIAnalyzer
    monkeypatch.setenv("AEGIS_USE_BEDROCK", "true")
    o = SecurityAIAnalyzer(now_dt=NOW).analyze({"victim_reports": [report()]}).to_dict()
    assert o["sitrep_source"] == "rule_based" and "BEDROCK_MODEL_ID" in o["sitrep_note"]
    monkeypatch.setenv("BEDROCK_MODEL_ID", "some.model")
    import sys, types
    boto = types.ModuleType("boto3")
    boto.client = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no creds"))
    monkeypatch.setitem(sys.modules, "boto3", boto)
    o = SecurityAIAnalyzer(now_dt=NOW).analyze({"victim_reports": [report()]}).to_dict()
    assert o["sitrep_source"] == "rule_based" and "unavailable" in o["sitrep_note"]


def test_bedrock_output_validated(monkeypatch):
    import io, json, sys, types
    from app.ai.security.services.analyzer import SecurityAIAnalyzer
    monkeypatch.setenv("AEGIS_USE_BEDROCK", "true"); monkeypatch.setenv("BEDROCK_MODEL_ID", "m")
    text = {"v": "Two incidents reported near Godavari Bridge."}
    class C:
        def invoke_model(self, **k):
            return {"body": io.BytesIO(json.dumps({"content": [{"text": text["v"]}]}).encode())}
    boto = types.ModuleType("boto3"); boto.client = lambda *a, **k: C()
    monkeypatch.setitem(sys.modules, "boto3", boto)
    a = SecurityAIAnalyzer(now_dt=NOW)
    assert a.analyze({"victim_reports": [report()]}).sitrep_source == "bedrock"
    text["v"] = "The area is now safe."
    assert a.analyze({"victim_reports": [report()]}).sitrep_source == "rule_based"
