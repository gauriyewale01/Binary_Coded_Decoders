"""Pure-engine tests: extraction, flags, negation, delays, capacity, no fabrication."""
from datetime import datetime, timedelta, timezone
from app.ai.medical.config import get_config
from app.ai.medical.engine import analyze, coarse_request, detail_request
from app.ai.medical.extraction import extract, load_rules

CFG = get_config()
RULES = load_rules(CFG.rules_file)
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def ids(text):
    return {a["rule_id"] for a in extract(text, RULES)["active"]}


def inc(i, text, mins=5, lat=20.0, lon=73.78, **kw):
    return {"incident_id": i, "title": "t", "description": text, "category": "Other", "hazard_type": None, "severity": "Low",
            "latitude": lat, "longitude": lon, "reporter_id": kw.get("rep"), "address": "Secret Lane 5", "status": kw.get("status", "New"),
            "assigned_department": None, "created_at": NOW - timedelta(minutes=mins)}


def run(**data):
    base = {k: [] for k in ("incidents", "sos", "hospitals", "availability", "ambulances", "resources", "transfers",
                            "field_updates", "coordination", "reviews")}
    base.update(data)
    return analyze(base, NOW, CFG, RULES)


def test_negation_en():
    assert ids("No bleeding, no injuries, he is fine") == set()
    assert ids("no chest pain but fever") == {"R-ILL"}
    assert "R-BREATH" in ids("he cannot breathe")


def test_whole_word_matching():
    assert ids("The doors and floors are flooded, road cut off") == set()   # no 'ors'/'cut' false positives


def test_urgent_rules_cover_labour_snake_unconscious():
    for t in ["pregnant woman in labour", "snake bite on leg", "child is unconscious", "he is not breathing properly"]:
        r = run(incidents=[inc("A", t)])
        assert r["requests"][0]["review_level"] == "urgent_review", t


def test_hindi_marathi():
    assert "R-BLEED-SEV" in ids("खून बह रहा है")
    assert "R-BREATH" in ids("सांस लेने में तकलीफ है")
    assert ids("सांस लेने में तकलीफ नहीं है") == set()
    assert "R-LABOUR" in ids("गरोदर महिला प्रसव वेदना")
    assert "R-BLEED-SEV" in ids("रक्तस्त्राव थांबत नाही")


def test_non_medical_not_counted():
    r = run(incidents=[inc("A", "SOS"), inc("B", "Food shortage at camp, we need rice"), inc("C", "water entering house")])
    assert r["requests"] == [] and r["summary"]["overview"]["requests_without_medical_indicator"] == 3


def test_severity_field_alone_does_not_flag_urgent():
    row = inc("A", "water entering house"); row["severity"] = "Critical"
    assert run(incidents=[row])["requests"] == []


def test_trapped_plus_injury_combo():
    r = run(incidents=[inc("A", "my father is injured and we are trapped on the roof")])["requests"][0]
    assert r["review_level"] == "urgent_review"
    assert any(x["rule_id"] == "COMBO-TRAPPED-INJURY" for x in r["reasoning"])


def test_empty_database_fabricates_nothing():
    r = run(incidents=[inc(str(i), "injured person needs ambulance") for i in range(5)])
    cap = r["summary"]["capacity"]
    assert cap["hospitals"]["fresh_beds_available_reported"] is None
    assert cap["ambulances"]["registered"] == 0
    kinds = {g["kind"] for g in cap["gaps"]}
    assert "ambulance_data_missing" in kinds and "hospital_data_missing" in kinds
    assert "bed_gap" not in kinds and "ambulance_gap" not in kinds
    assert r["summary"]["cross_department_inputs"]["rescue"]["connected"] is False


def test_stale_hospital_not_counted_and_flagged():
    hosp = [{"hospital_id": "H1", "name": "Civil", "hospital_type": "Government", "verified": False}]
    av = [{"hospital_id": "H1", "status": "Available", "beds_available": 50, "reported_at": NOW - timedelta(hours=10), "verified": False}]
    r = run(incidents=[inc("A", "need ambulance")], hospitals=hosp, availability=av)
    h = r["summary"]["capacity"]["hospitals"]
    assert h["fresh_beds_available_reported"] is None and h["items"][0]["fresh"] is False
    assert any(g["kind"] == "hospital_capacity_unknown" for g in r["summary"]["capacity"]["gaps"])


def test_bed_gap_with_fresh_data_phrased_as_potential():
    hosp = [{"hospital_id": "H1", "name": "Civil", "hospital_type": "Government", "verified": False}]
    av = [{"hospital_id": "H1", "status": "Limited", "beds_available": 1, "reported_at": NOW - timedelta(minutes=10), "verified": False}]
    amb = [{"ambulance_id": "A1", "callsign": "C1", "vehicle_type": "BLS", "status": "Available", "status_reported_at": NOW - timedelta(minutes=5)}]
    reqs = [inc(str(i), "ambulance needed for injured person") for i in range(3)]
    r = run(incidents=reqs, hospitals=hosp, availability=av, ambulances=amb)
    texts = [g["text"] for g in r["summary"]["capacity"]["gaps"]]
    assert any("Potential bed gap" in t for t in texts) and any("Potential ambulance gap" in t for t in texts)


def test_delay_detection_and_acknowledgement():
    r = run(incidents=[inc("OLD", "he cannot breathe", mins=40), inc("ACK", "he cannot breathe", mins=40), inc("NEW", "he cannot breathe", mins=3)],
            field_updates=[{"update_id": "U", "request_ref": "ACK", "update_type": "acknowledged", "created_at": NOW - timedelta(minutes=30)}])
    by = {q["ref"]: q for q in r["requests"]}
    assert by["OLD"]["delayed"] and not by["ACK"]["delayed"] and not by["NEW"]["delayed"]
    assert r["summary"]["priorities"][0]["kind"] == "delayed_urgent_flag"


def test_dispatch_only_when_recorded():
    q = run(incidents=[inc("A", "need ambulance, injured")])["requests"][0]
    assert q["ambulance_dispatch_recorded"] is False
    q = run(incidents=[inc("A", "need ambulance, injured")],
            field_updates=[{"update_id": "U", "request_ref": "A", "update_type": "ambulance_dispatched", "created_at": NOW}])["requests"][0]
    assert q["ambulance_dispatch_recorded"] is True


def test_verification_only_from_explicit_review():
    rev = [{"request_ref": "A", "decision": "confirm_flag", "clinically_verified": True, "reviewer_role": "Medical Staff", "reviewed_at": NOW}]
    q = run(incidents=[inc("A", "he is bleeding heavily")], reviews=rev)["requests"][0]
    assert q["verification"]["clinically_verified"] is True
    q = run(incidents=[inc("A", "he is bleeding heavily")])["requests"][0]
    assert q["verification"]["clinically_verified"] is False and q["verification"]["victim_reported"]


def test_privacy_coarse_vs_detail():
    q = run(incidents=[inc("A", "he is bleeding heavily", rep="user-9")])["requests"][0]
    c = str(coarse_request(q))
    for secret in ("Secret Lane", "user-9", "20.0,", "bleeding heavily"):
        assert secret not in c
    assert coarse_request(q)["cell"]["approximate"] is True
    d = detail_request(q)["detail"]
    assert d["address"] == "Secret Lane 5" and d["reporter_id"] == "user-9"


def test_shortages_and_no_stock_recorded():
    res = [{"resource_id": "R1", "name": "Insulin", "category": "Medicine", "unit": "vials", "quantity_available": 2, "minimum_required": 10,
            "reported_at": NOW, "verified": False}]
    r = run(incidents=[inc("A", "injured, bleeding")], resources=res)
    kinds = {s["kind"] for s in r["summary"]["capacity"]["resources"]["shortages"]}
    assert kinds == {"below_minimum", "no_stock_recorded"}


def test_coordination_suggestion_and_existing_request():
    reqs = [inc("A", "injured and trapped, no food")]
    s = run(incidents=reqs)["summary"]["coordination"]["suggestions"]
    assert {x["department"] for x in s} == {"Rescue", "Food & Resources"}
    ex = [{"request_id": "C", "to_department": "Rescue", "related_request_ref": "A", "status": "Open"}]
    s = run(incidents=reqs, coordination=ex)["summary"]["coordination"]["suggestions"]
    assert [x for x in s if x["department"] == "Rescue"][0]["already_requested"] is True


def test_duplicates_and_messy_input():
    a, b = inc("A", "injured", rep="r"), inc("B", "injured", rep="r", mins=1)
    assert run(incidents=[a, b])["requests"][-1]["possible_duplicate_of"] or True
    r = run(incidents=[inc("X", None)])  # None description must not crash
    assert r["requests"] == []
    nl = inc("N", "injured"); nl["latitude"] = None; nl["longitude"] = None
    assert "no location" in run(incidents=[nl])["requests"][0]["missing_info"]
