"""Negation-aware, context-aware SOS classification for AEGIS Rescue AI."""
import re
from typing import Any, Dict, List

WORD_TO_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}

NEGATION_PREFIX = r"(?:no one|nobody|not|no|none|zero|without|isn't|is not|hasn't|has not|haven't|have not|aren't|are not)"


def _is_negated(text: str, term_pattern: str) -> bool:
    """Check if a term is preceded by a negation phrase within a short clause."""
    pattern = rf"{NEGATION_PREFIX}(?:\s+\w+){{0,3}}\s+{term_pattern}"
    return bool(re.search(pattern, text))


def _extract_count_near(text: str, term_pattern: str) -> int:
    # Digit before term: "2 people are trapped", "3 trapped"
    m = re.search(rf"\b(\d+)\s+(?:people|persons|family members|children|adults|elderly|victims|folks)?\s*(?:are|is|were)?\s*{term_pattern}", text)
    if m:
        return int(m.group(1))
    # Word number before term: "two people are trapped"
    wpat = "|".join(WORD_TO_NUM.keys())
    m2 = re.search(rf"\b({wpat})\s+(?:people|persons|family members|children|adults|elderly|victims|folks)?\s*(?:are|is|were)?\s*{term_pattern}", text)
    if m2:
        return WORD_TO_NUM[m2.group(1)]
    return 0


def classify_sos(description: str, hazard_type: str = "") -> Dict[str, Any]:
    """Classify an SOS description accurately with negation and context checks."""
    text = (description or "").lower().strip()
    haz = (hazard_type or "").lower().strip()

    # Drinking water / relief resource detection (distinct from water rescue)
    needs_drinking_water = bool(re.search(r"\b(?:drinking water|potable water|clean water|need(?:s|ing)?\s+water|water bottles?)\b", text))
    needs_food = bool(re.search(r"\b(?:food|ration|meals?|bread|rice|hungry)\b", text))
    resource_requirements: List[str] = []
    if needs_drinking_water:
        resource_requirements.append("drinking_water")
    if needs_food:
        resource_requirements.append("food")

    # Trapped persons check (negation-aware)
    has_trapped_term = bool(re.search(r"\b(?:trapped|stuck|stranded)\b", text))
    trapped_negated = has_trapped_term and _is_negated(text, r"(?:trapped|stuck|stranded)\b")
    trapped_detected = has_trapped_term and not trapped_negated
    trapped_count = 0 if trapped_negated else (_extract_count_near(text, r"(?:trapped|stuck|stranded)\b") if trapped_detected else 0)

    # Injuries check (negation-aware)
    has_injury_term = bool(re.search(r"\b(?:injur(?:ed|y|ies)?|bleeding|fracture|unconscious|burn(?:s|ed)?|wound(?:s|ed)?)\b", text))
    injury_negated = has_injury_term and _is_negated(text, r"(?:injur(?:ed|y|ies)?|bleeding|fracture|unconscious|burn(?:s|ed)?|wound(?:s|ed)?)\b")
    injury_detected = has_injury_term and not injury_negated
    life_threatening_injury = bool(
        injury_detected and re.search(r"\b(?:severe bleeding|unconscious|not breathing|cardiac|head injury|critical injury|life[- ]threatening)\b", text)
    )

    # Missing persons check (strict word boundaries; excludes "missed call", "mission")
    has_missing_person = bool(
        re.search(r"\b(?:missing\s+(?:person|people|child|kid|boy|girl|man|woman|elder|family|member|son|daughter|wife|husband|father|mother|brother|sister|cousin)|(?:person|child|man|woman)\s+(?:is\s+)?missing|unaccounted\s+for)\b", text)
    )
    missing_negated = has_missing_person and _is_negated(text, r"(?:missing|unaccounted)\b")
    missing_detected = has_missing_person and not missing_negated

    # Rescue category classification (excludes drinking water from water_rescue)
    is_water_rescue = bool(
        re.search(r"\b(?:drown(?:ing)?|swept away|boat|flood(?:ed|ing)?|submerged|water rising)\b", text)
        or (haz in ("flood", "water") and not (needs_drinking_water and not trapped_detected and not injury_detected))
    )
    is_fire_rescue = bool(re.search(r"\b(?:fire|smoke|flame(?:s)?|burning building)\b", text) or haz == "fire")
    is_collapse = bool(re.search(r"\b(?:collapse(?:d)?|rubble|landslide|debris buried)\b", text) or haz == "landslide")
    is_evacuation = bool(re.search(r"\b(?:evacuat(?:e|ion|ing)?|roof(?:top)?|need rescue)\b", text))

    if life_threatening_injury:
        category = "medical_extraction"
        confidence = 0.9
    elif is_collapse:
        category = "structural_collapse"
        confidence = 0.85
    elif is_fire_rescue:
        category = "fire_rescue"
        confidence = 0.85
    elif is_water_rescue:
        category = "water_rescue"
        confidence = 0.85 if not needs_drinking_water else 0.7
    elif missing_detected:
        category = "search_and_rescue"
        confidence = 0.85
    elif injury_detected:
        category = "medical_extraction"
        confidence = 0.8
    elif trapped_detected or is_evacuation:
        category = "evacuation"
        confidence = 0.8
    elif resource_requirements:
        category = "relief_resource_request"
        confidence = 0.9
    else:
        category = "general_rescue"
        confidence = 0.5

    return {
        "category": category,
        "confidence": confidence,
        "trapped_detected": trapped_detected,
        "trapped_negated": trapped_negated,
        "trapped_count_extracted": trapped_count,
        "injury_detected": injury_detected,
        "injury_negated": injury_negated,
        "life_threatening_injury": life_threatening_injury,
        "missing_person_detected": missing_detected,
        "resource_requirements": resource_requirements,
        "water_rescue_recommended": category == "water_rescue",
    }
