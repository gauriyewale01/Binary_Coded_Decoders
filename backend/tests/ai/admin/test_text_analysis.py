from app.ai.admin.services.text_analysis import (
    extract_priority_evidence,
    extract_signals,
    is_negated,
    normalize_department,
    normalize_hazard,
    normalize_location,
    normalize_severity,
    suggest_departments_with_reasons,
    text_similarity,
)


def test_negation_window_basic():
    assert is_negated("no trapped persons", 3) is True
    assert is_negated("trapped persons", 0) is False
    text = "no trapped persons or injuries"
    assert is_negated(text, text.index("injuries")) is True
    text2 = "no injuries and trapped persons"
    assert is_negated(text2, text2.index("trapped")) is False
    assert is_negated("not only trapped but also injured", 9) is False


def test_negated_signals_do_not_suggest_departments():
    result = suggest_departments_with_reasons(
        "No trapped persons, no injuries, no water shortage, no road blocked, no security threat",
        "other",
    )
    assert result["suggested_departments"] == []
    assert result["insufficient_information"] is True
    assert len(result["negated_evidence_excluded"]) >= 4


def test_double_negation_scope_with_or():
    result = suggest_departments_with_reasons("No trapped persons or injuries", "other")
    assert result["suggested_departments"] == []


def test_clause_split_after_but_keeps_positive_signal():
    result = suggest_departments_with_reasons("No injuries but trapped family", "other")
    assert "rescue" in result["suggested_departments"]
    assert "medical" not in result["suggested_departments"]


def test_resource_lack_semantics():
    no_water = suggest_departments_with_reasons("Ward has no drinking water", "other")
    assert "food_resources" in no_water["suggested_departments"]

    no_shortage = suggest_departments_with_reasons("No water shortage in the ward", "other")
    assert "food_resources" not in no_shortage["suggested_departments"]

    no_shortage_of = suggest_departments_with_reasons("There is no shortage of water", "other")
    assert "food_resources" not in no_shortage_of["suggested_departments"]

    enough = suggest_departments_with_reasons("Water available and food available", "other")
    assert "food_resources" not in enough["suggested_departments"]


def test_flood_water_without_shortage_does_not_trigger_food_resources():
    result = suggest_departments_with_reasons("Flood water rising, no water shortage", "other")
    assert "rescue" in result["suggested_departments"]
    assert "food_resources" not in result["suggested_departments"]


def test_acute_medical_phrase_not_negated_by_not():
    result = suggest_departments_with_reasons("Patient not breathing, no pulse", "other")
    assert "medical" in result["suggested_departments"]
    evidence = extract_priority_evidence("Patient not breathing")
    assert "immediate_danger" in evidence["positives"]


def test_hazard_baseline_and_no_forced_default():
    flood = suggest_departments_with_reasons("", "flood")
    assert flood["suggested_departments"] == ["rescue"]
    assert flood["reasons_by_department"]["rescue"][0]["type"] == "hazard_baseline"

    empty = suggest_departments_with_reasons("Power cut in office", "other")
    assert empty["suggested_departments"] == []
    assert empty["insufficient_information"] is True

    none_text = suggest_departments_with_reasons("", "")
    assert none_text["suggested_departments"] == []


def test_multiple_departments_and_negated_evidence():
    result = suggest_departments_with_reasons(
        "Flooded ward, trapped family with injured elder, blocked road and water shortage. No injuries to children.",
        "flood",
    )
    assert set(result["suggested_departments"]) == {"rescue", "medical", "food_resources", "security"}
    negated = result["negated_evidence_excluded"]
    assert any(entry["term"] == "injuries" for entry in negated)


def test_priority_evidence_negation_and_vulnerable():
    negated = extract_priority_evidence("No trapped persons, no injuries, elderly safe")
    assert "trapped_persons" not in negated["positives"]
    assert "injuries" not in negated["positives"]
    assert "vulnerable_persons" in negated["positives"]

    positive = extract_priority_evidence("Trapped children, injured elder, rising water")
    assert {"trapped_persons", "injuries", "immediate_danger", "vulnerable_persons"} <= set(positive["positives"])


def test_normalizers_handle_bad_types():
    assert normalize_hazard(None) == ""
    assert normalize_hazard("Flash Flood") == "flash_flood"
    assert normalize_severity(12) == "unknown"
    assert normalize_severity("CRITICAL") == "critical"
    assert normalize_severity("moderate") == "medium"
    assert normalize_location("Panchavati, Nashik!") == "panchavati nashik"
    assert normalize_department("Food & Resources") == "food_resources"
    assert normalize_department(None) == ""
    assert text_similarity("flooded ward trapped family", "flooded ward trapped family") == 1.0
    assert text_similarity("", "anything") == 0.0


def test_signals_for_resource_needs_include_no_food_and_without_shelter():
    result = suggest_departments_with_reasons("Residents without food or shelter", "other")
    assert "food_resources" in result["suggested_departments"]
