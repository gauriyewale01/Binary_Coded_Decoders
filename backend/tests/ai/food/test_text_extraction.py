"""Tests for requirement extraction, classification, quantity parsing and negation."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ai.food.services.text_extraction import (
    extract_requirements_from_text,
    normalize_category,
    normalize_urgency,
)


def items_by_cat(result):
    out = {}
    for item in result["items"]:
        out.setdefault(item["category"], []).append(item)
    return out


def test_extracts_categories_and_quantities_from_flood_report():
    r = extract_requirements_from_text(
        "Family trapped by flood, urgently need 10 drinking water bottles and 5 blankets"
    )
    by_cat = items_by_cat(r)
    assert by_cat["water"][0]["quantity"] == 10.0
    assert by_cat["water"][0]["unit"] == "bottles"
    assert by_cat["blankets"][0]["quantity"] == 5.0
    assert r["water_rescue_indicators"]
    assert r["urgency_hint"] == "High"


def test_drinking_water_does_not_trigger_rescue_indicator():
    r = extract_requirements_from_text("Need 20 litres drinking water at the camp")
    assert [i["category"] for i in r["items"]] == ["water"]
    assert r["items"][0]["quantity"] == 20.0
    assert r["items"][0]["unit"] == "litres"
    assert r["water_rescue_indicators"] == []


def test_water_rescue_not_counted_as_drinking_water():
    r = extract_requirements_from_text("Need boat for water rescue, 5 people trapped on roof")
    assert r["items"] == []
    assert r["water_rescue_indicators"]
    assert r["affected_population"] == 5


def test_flood_water_context_is_not_drinking_water_but_explicit_drinking_water_is():
    r = extract_requirements_from_text("Flood water entered our house; we have no drinking water")
    cats = [i["category"] for i in r["items"]]
    assert cats == ["water"]
    assert r["items"][0]["quantity_known"] is False
    assert r["water_rescue_indicators"]


def test_generic_water_request_marked_ambiguous_category():
    r = extract_requirements_from_text("We need water")
    assert len(r["items"]) == 1
    item = r["items"][0]
    assert item["category"] == "water"
    assert item["ambiguous_category"] is True
    assert item["category_basis"] == "generic_water_request"
    assert item["quantity_known"] is False


def test_negation_no_food_needed():
    r = extract_requirements_from_text("No food needed, but need 5 blankets")
    assert [i["category"] for i in r["items"]] == ["blankets"]
    assert r["items"][0]["quantity"] == 5.0
    assert any(n["category"] == "food" for n in r["negated_mentions"])


def test_sufficiency_negation_excluded():
    r = extract_requirements_from_text("We have enough food and water, need 2 blankets")
    assert [i["category"] for i in r["items"]] == ["blankets"]
    assert {n["category"] for n in r["negated_mentions"]} == {"food", "water"}


def test_lack_semantics_no_food_means_need():
    r = extract_requirements_from_text("We have no food and no drinking water")
    assert {i["category"] for i in r["items"]} == {"food", "water"}
    assert r["negated_mentions"] == []


def test_without_water_means_need():
    r = extract_requirements_from_text("Village without food or drinking water")
    assert {i["category"] for i in r["items"]} == {"food", "water"}


def test_not_enough_means_need_not_negation():
    r = extract_requirements_from_text("There is not enough food for the camp")
    assert [i["category"] for i in r["items"]] == ["food"]
    assert r["negated_mentions"] == []


def test_dont_need_vs_dont_have():
    r1 = extract_requirements_from_text("We don't need food")
    assert r1["items"] == []
    assert r1["negated_mentions"]
    r2 = extract_requirements_from_text("We don't have any food")
    assert [i["category"] for i in r2["items"]] == ["food"]


def test_no_food_or_water_needed_negates_both():
    r = extract_requirements_from_text("No food or water needed")
    assert r["items"] == []
    assert {n["category"] for n in r["negated_mentions"]} == {"food", "water"}


def test_no_food_and_water_needed_negates_both():
    r = extract_requirements_from_text("No food and water needed")
    assert r["items"] == []
    assert {n["category"] for n in r["negated_mentions"]} == {"food", "water"}


def test_do_not_need_blankets_but_need_shirts():
    r = extract_requirements_from_text("Do not need blankets and need 5 shirts")
    assert [i["category"] for i in r["items"]] == ["clothing"]
    assert r["items"][0]["quantity"] == 5.0
    assert {n["category"] for n in r["negated_mentions"]} == {"blankets"}


def test_negated_rescue_indicator_recorded_not_positive():
    r = extract_requirements_from_text("No one is trapped, but we need 2 blankets")
    assert r["water_rescue_indicators"] == []
    assert any(n["category"] == "water_rescue" for n in r["negated_mentions"])
    assert r["items"][0]["quantity"] == 2.0


def test_missing_quantity_is_unknown_not_one():
    r = extract_requirements_from_text("Need blankets")
    assert r["items"][0]["quantity"] is None
    assert r["items"][0]["quantity_known"] is False


def test_quantity_after_item_and_colon_format():
    r = extract_requirements_from_text("blankets 5 and medicines: 20 tablets")
    by_cat = items_by_cat(r)
    assert by_cat["blankets"][0]["quantity"] == 5.0
    assert by_cat["medicines"][0]["quantity"] == 20.0


def test_decimal_and_comma_quantity_and_units():
    r = extract_requirements_from_text("need 1,000 food packets and 2.5 kg rice and 10 litres drinking water")
    by_cat = items_by_cat(r)
    assert by_cat["food"][0]["quantity"] == 1000.0
    assert by_cat["food"][1]["quantity"] == 2.5
    assert by_cat["food"][1]["unit"] == "kg"
    assert by_cat["water"][0]["quantity"] == 10.0
    assert by_cat["water"][0]["unit"] == "litres"


def test_approximate_quantity_marked_estimated():
    r = extract_requirements_from_text("need about 10 blankets")
    assert r["items"][0]["quantity"] == 10.0
    assert r["items"][0]["quantity_estimated"] is True
    assert r["items"][0]["basis"] == "estimated"


def test_range_quantity_is_ambiguous_not_invented():
    r = extract_requirements_from_text("need 5-10 blankets")
    assert r["items"][0]["quantity"] is None
    assert r["items"][0]["quantity_known"] is False
    assert r["items"][0]["quantity_ambiguous_text"] == "5-10"
    assert r["items"][0]["quantity_issue"] == "ambiguous_quantity_range"


def test_word_numbers():
    r = extract_requirements_from_text("two quilts needed and a dozen blankets required")
    qs = sorted(i["quantity"] for i in r["items"])
    assert qs == [2.0, 12.0]


def test_population_not_treated_as_item_quantity():
    r = extract_requirements_from_text("medicines for 5 people")
    assert r["items"][0]["category"] == "medicines"
    assert r["items"][0]["quantity"] is None
    assert r["affected_population"] == 5


def test_family_of_and_households_extraction():
    r = extract_requirements_from_text("family of 6 needs 4 blankets")
    assert r["affected_population"] == 6
    assert r["items"][0]["quantity"] == 4.0
    r2 = extract_requirements_from_text("10 blankets needed for 3 families")
    assert r2["affected_households"] == 3
    assert r2["affected_population"] is None


def test_false_positive_words_not_classified():
    r = extract_requirements_from_text(
        "Control room has 3 monitors; kitchen utensils needed; medical team requested; "
        "tables and chairs; seafood meals? no, shelter manager notified"
    )
    cats = [i["category"] for i in r["items"]]
    # "shelter" alone must not create "other"; "monitors" must not create medicines; "medical team" no medicines
    assert "medicines" not in cats
    assert "other" in cats  # kitchen utensils is an explicit other-essentials request


def test_negation_false_positive_medical_team_no_medicine_item():
    r = extract_requirements_from_text("Medical team needed urgently, no medical assistance needed")
    assert r["items"] == []


def test_hindi_keywords():
    r = extract_requirements_from_text("पीने का पानी और भोजन चाहिए")
    cats = {i["category"] for i in r["items"]}
    assert "water" in cats
    assert "food" in cats


def test_empty_and_non_string_input():
    assert extract_requirements_from_text("") == {
        "items": [],
        "negated_mentions": [],
        "water_rescue_indicators": [],
        "affected_population": None,
        "affected_households": None,
        "population_source": None,
        "urgency_hint": None,
    }
    assert extract_requirements_from_text(None)["items"] == []
    assert extract_requirements_from_text(123)["items"] == []


def test_normalize_category_aliases_and_unknown():
    assert normalize_category("drinking water") == ("water", True)
    assert normalize_category("Water") == ("water", True)
    assert normalize_category("water_rescue") == (None, False)
    assert normalize_category("medical") == ("medicines", True)
    assert normalize_category("unknown stuff") == ("other", False)
    assert normalize_category(None) == (None, False)


def test_normalize_urgency():
    assert normalize_urgency("critical") == ("Critical", False)
    assert normalize_urgency("High") == ("High", False)
    assert normalize_urgency("bogus") == ("Medium", True)
    assert normalize_urgency(None) == ("Medium", True)
