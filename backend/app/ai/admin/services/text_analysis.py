"""Negation-aware text analysis used for department suggestions and priority.

The original module used naive substring checks (``"trap" in text``), which
turned "no trapped persons" into a rescue recommendation and "no water
shortage" into a food/resource shortage. This module adds clause splitting,
a bounded negation window, resource-shortage semantics ("no water" is a
need, "no water shortage" is not) and returns the evidence clauses used.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Tuple

_TOKEN_RE = re.compile(r"[a-z0-9']+")

NEGATION_CUES = {
    "no",
    "not",
    "without",
    "none",
    "never",
    "neither",
    "nor",
    "zero",
    "absence",
    "free",
    "lack",
    "lacking",
    "denied",
    "isnt",
    "arent",
    "wasnt",
    "werent",
    "dont",
    "doesnt",
    "didnt",
    "cant",
    "cannot",
    "couldnt",
    "wont",
    "wouldnt",
    "shouldnt",
    "hasnt",
    "havent",
    "hadnt",
}

_CLAUSE_SPLIT_RE = re.compile(
    r"[.,;!?\n]+|\b(?:but|however|although|though|while|whereas|yet|except)\b",
    re.IGNORECASE,
)

_RESOURCE_WORDS = (
    r"food|meal|meals|water|drinking water|ration|rations|blankets?|shelter|"
    r"clothes|clothing|supplies|baby food|milk|infant formula"
)


def split_clauses(text: str) -> List[str]:
    if not isinstance(text, str):
        return []
    normalized = text.replace("\u2019", "'").lower()
    parts = _CLAUSE_SPLIT_RE.split(normalized)
    return [part.strip() for part in parts if part.strip()]


def _tokens_with_pos(clause: str) -> List[Tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(clause)]


def is_negated(clause: str, match_start: int) -> bool:
    """Return True when a match start falls inside a negated phrase.

    The window is bounded to 4 preceding tokens inside the same clause and
    stops at coordinating ``and`` / adversative boundaries. ``or`` stays in
    scope so "no trapped persons or injuries" negates both terms.
    """
    tokens = _tokens_with_pos(clause)
    if not tokens:
        return False
    idx = None
    for i, (_tok, start, end) in enumerate(tokens):
        if start <= match_start < end:
            idx = i
            break
    if idx is None:
        for i, (_tok, start, _end) in enumerate(tokens):
            if start >= match_start:
                idx = i
                break
    if idx is None or idx == 0:
        return False

    for j in range(idx - 1, max(-1, idx - 5), -1):
        tok = tokens[j][0]
        if tok == "and":
            break
        if tok in ("but", "however", "although", "while", "yet"):
            break
        if tok == "not" and j + 1 < len(tokens) and tokens[j + 1][0] == "only":
            continue
        if tok in NEGATION_CUES or tok.endswith("n't"):
            return True
    return False


# Each rule: (signal_name, compiled regex, human-readable reason)
SIGNAL_RULES: Dict[str, List[Tuple[str, re.Pattern[str], str]]] = {
    "rescue": [
        (
            "trapped_or_missing",
            re.compile(
                r"\btrapp(?:ed|ing)\b|\bimprisoned\b|\bstuck\b|\bstranded\b|"
                r"\bmissing (?:person|people|child|woman|man|family|villager|worker|boy|girl|elder)\b|"
                r"\bmissing\b(?=\s*(?:,|$|\.))"
            ),
            "Trapped, stranded or missing persons reported",
        ),
        (
            "evacuation_rescue",
            re.compile(
                r"\bevacuat(?:e|ed|ion|ing)\b|\brescue\b|\bboats?\b|\braft\b|"
                r"\bflood(?:ed|ing|s)?\b|\bswept away\b|\bwashed away\b|\bdrown(?:ing|ed)?\b"
            ),
            "Flood, evacuation or rescue need reported",
        ),
        (
            "structural_collapse",
            re.compile(r"\bcollaps(?:e|ed|ing)\b|\bdebris\b|\brubble\b|\bbuilding collapse\b"),
            "Structural collapse / debris reported",
        ),
    ],
    "medical": [
        (
            "injury_or_trauma",
            re.compile(
                r"\binjur(?:y|ies|ed)\b|\bbleed(?:ing|s)?\b|\bburns?\b|"
                r"\bfractur(?:e|ed|es)\b|\bwounds?\b|\bcasualt(?:y|ies)\b|"
                r"\bunconscious\b|\bfainted\b"
            ),
            "Injury or trauma reported",
        ),
        (
            "medical_care_needed",
            re.compile(
                r"\bambulance\b|\bhospital\b|\bmedicine\b|\bmedical\b|\bdoctor\b|"
                r"\bnurse\b|\bfirst aid\b|\bclinic\b"
            ),
            "Medical care reported as needed",
        ),
        (
            "acute_medical",
            re.compile(
                r"\bfever\b|\bill(?:ness)?\b|\binfection\b|\bbreathing (?:difficulty|problem)\b|"
                r"\bnot breathing\b|\bcannot breathe\b|\bcan't breathe\b|\bno pulse\b|"
                r"\bheart attack\b|\bchest pain\b"
            ),
            "Acute medical emergency reported",
        ),
    ],
    "food_resources": [
        (
            "resource_shortage_or_need",
            re.compile(
                r"\b(?:no|without|not enough)\s+(?!shortage\b|scarcity\b|lack\b|problem\b|issue\b)"
                r"(?:\w+\s+){0,2}(?:" + _RESOURCE_WORDS + r")\b"
                r"(?!\s+(?:shortage|scarcity|problem|issue))"
                r"|\b(?:shortage of|lack(?:ing)? of|short on|running out of|out of)\s+"
                r"(?:\w+\s+){0,2}(?:" + _RESOURCE_WORDS + r")\b"
                r"|\b(?:need(?:s|ed)?|require(?:s|d)?)\s+(?:" + _RESOURCE_WORDS + r")\b"
            ),
            "Food, water or relief supplies reported as lacking/needed",
        ),
        (
            "resource_shortage",
            re.compile(
                r"\b(?:" + _RESOURCE_WORDS + r")\s+(?:shortage|scarce|scarcity|required|needed|running low|low)\b"
            ),
            "Resource shortage reported",
        ),
    ],
    "security": [
        (
            "blocked_route",
            re.compile(
                r"\b(?:road|roads|highway|street|route)\s+(?:is\s+|are\s+)?(?:blocked|closed|unsafe|impassable)\b|"
                r"\bblocked roads?\b|\bland ?slide\b"
            ),
            "Blocked or unsafe route reported",
        ),
        (
            "crowd_or_law_and_order",
            re.compile(
                r"\b(?:crowd|crowds|riot(?:ing)?|looting|law and order|violence|curfew|"
                r"stampede|panic|theft)\b"
            ),
            "Crowd or law-and-order concern reported",
        ),
        (
            "security_threat",
            re.compile(
                r"\b(?:security threat|terror(?:ism|ist)?|bomb|suspicious package|armed)\b"
            ),
            "Security threat reported",
        ),
    ],
}

HAZARD_DEPARTMENT_HINTS: Dict[str, Tuple[str, ...]] = {
    "flood": ("rescue",),
    "flooding": ("rescue",),
    "flash_flood": ("rescue",),
    "earthquake": ("rescue",),
    "landslide": ("rescue", "security"),
    "fire": ("rescue",),
    "building_collapse": ("rescue",),
    "cyclone": ("rescue",),
    "storm": ("rescue",),
    "tsunami": ("rescue",),
    "dam_breach": ("rescue",),
    "chemical_leak": ("rescue", "medical", "security"),
    "gas_leak": ("rescue", "medical", "security"),
    "explosion": ("rescue", "medical", "security"),
    "epidemic": ("medical",),
    "outbreak": ("medical",),
    "drought": ("food_resources",),
}

HIGH_RISK_HAZARDS = {
    "flood",
    "flooding",
    "flash_flood",
    "earthquake",
    "landslide",
    "fire",
    "building_collapse",
    "cyclone",
    "storm",
    "tsunami",
    "dam_breach",
    "chemical_leak",
    "gas_leak",
    "explosion",
}

TEXT_PRIORITY_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    "trapped_persons": [
        SIGNAL_RULES["rescue"][0][1],
    ],
    "immediate_danger": [
        re.compile(
            r"\b(?:water (?:level )?ris(?:ing|e)|rising water|rapidly rising|"
            r"building collapse|collapse(?:d| imminent)?|gas leak|live wire|"
            r"electrocut(?:ion|ed)|landslide|drown(?:ing|ed)?|swept away|washed away|"
            r"critical condition|unconscious|not breathing|cannot breathe|can't breathe|"
            r"no pulse|immediate danger|life threat(?:ening)?|trapped under|fire spread(?:ing)?)\b"
        ),
    ],
    "injuries": [
        SIGNAL_RULES["medical"][0][1],
        SIGNAL_RULES["medical"][2][1],
    ],
    "vulnerable_persons": [
        re.compile(
            r"\b(?:elderly|old (?:man|woman|person)|senior citizen|children|child|"
            r"infant|baby|babies|pregnant|disabled|handicapped|wheelchair|bedridden|"
            r"chronic(?:ally)? ill|sick)\b"
        ),
    ],
    "urgent_language": [
        re.compile(
            r"\b(?:urgent(?:ly)?|immediately|time critical|critical|asap|"
            r"within minutes|emergency|ambulance needed now)\b"
        ),
    ],
}


def _dedupe(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for item in items:
        key = (item.get("signal"), item.get("term"), item.get("evidence"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def extract_signals(text: str, rules: Dict[str, List[Tuple[str, re.Pattern[str], str]]] = SIGNAL_RULES) -> Dict[str, Any]:
    """Return positive and negated signal matches with evidence clauses."""
    positives: List[Dict[str, Any]] = []
    negatives: List[Dict[str, Any]] = []
    for clause in split_clauses(text):
        for dept, rule_list in rules.items():
            for signal_name, pattern, reason in rule_list:
                for match in pattern.finditer(clause):
                    entry = {
                        "department": dept,
                        "signal": signal_name,
                        "term": match.group(0),
                        "reason": reason,
                        "evidence": clause,
                    }
                    if is_negated(clause, match.start()):
                        negatives.append(entry)
                    else:
                        positives.append(entry)
    return {"positives": _dedupe(positives), "negatives": _dedupe(negatives)}


def extract_priority_evidence(text: str) -> Dict[str, List[Dict[str, Any]]]:
    """Extract priority factors with negation awareness."""
    positives: Dict[str, List[Dict[str, Any]]] = {}
    negated: List[Dict[str, Any]] = []
    for clause in split_clauses(text):
        for factor, patterns in TEXT_PRIORITY_PATTERNS.items():
            for pattern in patterns:
                for match in pattern.finditer(clause):
                    entry = {"factor": factor, "term": match.group(0), "evidence": clause}
                    if is_negated(clause, match.start()):
                        negated.append(entry)
                    else:
                        positives.setdefault(factor, []).append(entry)
    for factor in list(positives):
        seen = set()
        deduped = []
        for entry in positives[factor]:
            key = (entry["term"], entry["evidence"])
            if key not in seen:
                seen.add(key)
                deduped.append(entry)
        positives[factor] = deduped
    return {"positives": positives, "negated": _dedupe(negated)}


def suggest_departments_with_reasons(
    description: str,
    hazard_type: str = "",
) -> Dict[str, Any]:
    """Suggest departments with evidence and without forcing a default.

    Returns suggested departments, per-department reasons, negated evidence
    excluded, and whether the evidence is insufficient.
    """
    text = description if isinstance(description, str) else ""
    hazard = normalize_hazard(hazard_type)
    extracted = extract_signals(text)
    by_dept: Dict[str, Dict[str, Any]] = {}
    suggestions: List[str] = []

    for entry in extracted["positives"]:
        dept = entry["department"]
        if dept not in by_dept:
            by_dept[dept] = {"reasons": [], "signals": []}
        if entry["signal"] not in by_dept[dept]["signals"]:
            by_dept[dept]["signals"].append(entry["signal"])
        by_dept[dept]["reasons"].append(
            {
                "type": "reported_need_or_hazard",
                "signal": entry["signal"],
                "detail": entry["reason"],
                "evidence": entry["evidence"],
                "basis": "reported",
            }
        )

    for dept in HAZARD_DEPARTMENT_HINTS.get(hazard, ()):
        if dept not in by_dept:
            by_dept[dept] = {"reasons": [], "signals": []}
        by_dept[dept]["reasons"].append(
            {
                "type": "hazard_baseline",
                "signal": f"hazard:{hazard}",
                "detail": f"Hazard type '{hazard}' commonly requires {dept.replace('_', ' ')} review; verify on ground.",
                "evidence": f"hazard_type={hazard}",
                "basis": "reported",
            }
        )

    order = ("rescue", "medical", "food_resources", "security")
    suggestions = [dept for dept in order if dept in by_dept]
    for entry in extracted["negatives"]:
        if entry["department"] not in by_dept:
            # Only record negated evidence for departments that might otherwise
            # be inferred, or for all; keeping all is useful audit evidence.
            pass
    return {
        "suggested_departments": suggestions,
        "reasons_by_department": {
            dept: by_dept[dept]["reasons"] for dept in suggestions
        },
        "signals_by_department": {
            dept: by_dept[dept]["signals"] for dept in suggestions
        },
        "negated_evidence_excluded": [
            {
                "department": e["department"],
                "signal": e["signal"],
                "term": e["term"],
                "evidence": e["evidence"],
            }
            for e in extracted["negatives"]
        ],
        "insufficient_information": not suggestions,
    }


def normalize_hazard(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    normalized = value.strip().lower()
    normalized = re.sub(r"[\s\-/]+", "_", normalized)
    normalized = re.sub(r"[^a-z0-9_]", "", normalized)
    return normalized.strip("_")


SEVERITY_ORDER = {"unknown": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def normalize_severity(value: Any) -> str:
    if not isinstance(value, str):
        return "unknown"
    lowered = value.strip().lower()
    if lowered in ("critical", "severe", "extremely high", "very high", "emergency"):
        return "critical"
    if lowered in ("high", "major"):
        return "high"
    if lowered in ("medium", "moderate", "normal"):
        return "medium"
    if lowered in ("low", "minor", "informational"):
        return "low"
    return "unknown"


def title_severity(level: str) -> str:
    return {
        "critical": "Critical",
        "high": "High",
        "medium": "Medium",
        "low": "Low",
    }.get(level, "Unknown")


def normalize_location(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    lowered = value.lower().strip()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


_STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "with",
    "of",
    "in",
    "at",
    "is",
    "are",
    "was",
    "were",
    "to",
    "for",
    "on",
    "near",
    "from",
    "has",
    "have",
}


def description_tokens(value: Any) -> set[str]:
    if not isinstance(value, str):
        return set()
    tokens = set(re.findall(r"[a-z0-9]+", value.lower()))
    return {token for token in tokens if token not in _STOPWORDS and len(token) > 1}


def text_similarity(left: Any, right: Any) -> float:
    left_tokens = description_tokens(left)
    right_tokens = description_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    union = left_tokens | right_tokens
    return round(len(left_tokens & right_tokens) / len(union), 3)


def normalize_department(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    lowered = value.strip().lower()
    lowered = re.sub(r"[\s\-&/]+", "_", lowered)
    lowered = re.sub(r"_+", "_", lowered).strip("_")
    aliases = {
        "food_and_resources": "food_resources",
        "food_and_resource": "food_resources",
        "food_resource": "food_resources",
        "food": "food_resources",
        "rescue_team": "rescue",
        "medical_team": "medical",
        "security_team": "security",
    }
    return aliases.get(lowered, lowered)
