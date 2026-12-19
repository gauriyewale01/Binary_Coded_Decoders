import pytest
from app.ai.security.services.text_rules import classify_text, cross_department_needs, safe_text


@pytest.mark.parametrize("text,cat", [
    ("Blocked road near old bridge due to fallen tree", "blocked_road"),
    ("The bridge is closed and impassable", "blocked_road"),
    ("building wall cracked badly", "unsafe_structure"),
    ("live wire hanging near the school", "hazardous_area"),
    ("families trapped on the roof", "stranded_civilians"),
    ("we need evacuation please", "evacuation_request"),
    ("crowd panic at the relief camp gate", "crowd_incident"),
    ("area under curfew and cordoned", "restricted_area"),
    ("village is cut off and unreachable", "inaccessible_area"),
])
def test_positive(text, cat):
    assert cat in classify_text(text)["present"]


@pytest.mark.parametrize("text,cat", [
    ("No road blocked here", "blocked_road"),
    ("road is not blocked anymore", "blocked_road"),
    ("Road reopened and cleared", "blocked_road"),
    ("nobody is trapped, not stranded", "stranded_civilians"),
    ("There is no gas leak", "hazardous_area"),
    ("no evacuation needed", "evacuation_request"),
    ("fire extinguished, water receded", "hazardous_area"),
])
def test_negation_not_flagged(text, cat):
    r = classify_text(text)
    assert cat not in r["present"] and cat in r["negated"], r


def test_mixed_clauses():
    r = classify_text("No road blocked, but people stranded near the bridge")
    assert "stranded_civilians" in r["present"] and "blocked_road" in r["negated"]


def test_blocked_then_cleared_vs_cleared_then_blocked():
    assert "blocked_road" in classify_text("road blocked, now cleared")["negated"]
    assert "blocked_road" in classify_text("road was cleared, blocked again by landslide")["present"]


@pytest.mark.parametrize("text", ["stuck in traffic on the highway", "heavy traffic near the structure of the stadium", "everyone already evacuated"])
def test_keyword_false_positives_removed(text):
    assert classify_text(text)["present"] == ["general_public_safety"]


def test_evacuation_request_not_order():
    r = classify_text("Please arrange evacuation, we are waiting for evacuation")["present"]
    assert "evacuation_request" in r and "claimed_evacuation_order" not in r
    assert "claimed_evacuation_order" in classify_text("We were told to evacuate, evacuation order issued")["present"]
    assert "claimed_evacuation_order" not in classify_text("no evacuation order has been issued")["present"]


@pytest.mark.parametrize("bad", [None, "", "   ", 123, [], {}])
def test_empty_or_wrong_type(bad):
    assert classify_text(bad)["present"] == ["insufficient_information"]


def test_hindi_marathi():
    assert "blocked_road" in classify_text("सड़क बंद है")["present"]
    assert "stranded_civilians" in classify_text("लोग फंसे हैं")["present"]


def test_cross_department():
    assert "Medical" in cross_department_needs("two injured people")
    assert "Medical" not in cross_department_needs("no injuries reported")
    assert "Food & Resources" in cross_department_needs("we have no food or water")
    assert "Rescue" in cross_department_needs("family trapped")


def test_safe_text_redacts_operational_detail():
    assert safe_text("Patrol route via Gangapur road") == "[redacted: operational detail]"
    assert safe_text(None) == ""
    assert len(safe_text("x" * 1000)) == 280
