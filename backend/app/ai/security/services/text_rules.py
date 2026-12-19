"""Negation-aware, pattern-based classification of free-text reports.

Replaces bare substring matching. Each clause is checked separately so
"no road blocked, people stranded" yields stranded_civilians (present) and
blocked_road (negated).
"""
import re
from typing import Dict, List, Optional

SECURITY_CATEGORIES = (
    "blocked_road", "inaccessible_area", "unsafe_structure", "hazardous_area",
    "stranded_civilians", "evacuation_request", "claimed_evacuation_order",
    "crowd_incident", "restricted_area",
)
FALLBACK_CATEGORY = "general_public_safety"
EMPTY_CATEGORY = "insufficient_information"

_F = re.IGNORECASE | re.UNICODE
_ROAD = r"(?:road|bridge|highway|street|lane|route|junction|underpass|flyover)"

PATTERNS: Dict[str, List[re.Pattern]] = {
    "blocked_road": [re.compile(p, _F) for p in (
        rf"\b{_ROAD}\b.{{0,30}}?\b(?:block(?:ed|age)?|closed|submerged|washed\s*out|impassable)\b",
        rf"\b(?:block(?:ed|age)?|closed|impassable|fallen\s+tree|landslide)\b.{{0,20}}?\b{_ROAD}\b",
        r"\broad\s*block\b", r"रस्ता\s*बंद", r"सड़क\s*बंद",
    )],
    "inaccessible_area": [re.compile(p, _F) for p in (
        r"\b(?:inaccessible|unreachable|cut\s*off|marooned)\b",
    )],
    "unsafe_structure": [re.compile(p, _F) for p in (
        r"\b(?:building|house|wall|structure|roof|tower|hoarding|slab|balcony|bridge)\b.{0,30}?"
        r"\b(?:collaps\w*|crack(?:ed|s)?|tilt\w*|unsafe|leaning|unstable|sinking|fell|damaged)\b",
        r"\b(?:collaps\w*|crack(?:ed|s)?|unsafe|leaning|unstable)\b.{0,20}?"
        r"\b(?:building|house|wall|structure|roof|tower|bridge)\b",
        r"इमारत.{0,20}कोसळ", r"इमारत.{0,20}गिर",
    )],
    "hazardous_area": [re.compile(p, _F) for p in (
        r"\b(?:live\s*wires?|downed\s+(?:power\s*)?lines?|exposed\s+wires?|gas\s+leak\w*|toxic|"
        r"chemical\s+(?:spill|leak)\w*|fire|flood(?:ed|ing|water)?|rising\s+water|electrocut\w*|"
        r"short\s*circuit|hazard(?:ous)?|explosion|danger(?:ous)?\s+(?:area|zone))\b",
        r"खतरा", r"धोका", r"बाढ़", r"पूर",
    )],
    "stranded_civilians": [re.compile(p, _F) for p in (
        r"\b(?:stranded|trapped|marooned|stuck(?!\s+in\s+traffic)|"
        r"(?:cannot|can't|unable\s+to)\s+(?:leave|move|get\s+out))\b",
        r"अडकले", r"फंसे", r"अडकलेले",
    )],
    "evacuation_request": [re.compile(p, _F) for p in (
        r"\b(?:need|needs|needed|request(?:ing|ed)?|require[sd]?|want|waiting\s+for|asking\s+for|awaiting|please)\b"
        r".{0,25}?\b(?:evacuat\w*|rescue\s+boat|shelter|relocat\w*)\b",
        r"\bevacuat\w+\s+(?:needed|required|request\w*)\b",
        r"\bunable\s+to\s+evacuat\w*", r"स्थलांतर",
    )],
    "claimed_evacuation_order": [re.compile(p, _F) for p in (
        r"\bevacuation\s+(?:order|notice|alert)\b",
        r"\bevacuation\s+(?:ordered|issued|announced)\b",
        r"\b(?:ordered|told|instructed|advised)\s+to\s+evacuat\w*",
        r"\b(?:mandatory|compulsory)\s+evacuation\b",
    )],
    "crowd_incident": [re.compile(p, _F) for p in (
        r"\b(?:crowd|panic|stampede|riot(?:ing)?|unrest|looting|clash(?:es)?|brawl|mob)\b", r"गर्दी", r"भीड़",
    )],
    "restricted_area": [re.compile(p, _F) for p in (
        r"\b(?:curfew|cordon(?:ed)?|barricad\w+|no[-\s]entry|restricted\s+(?:area|zone|access)|sealed)\b", r"प्रतिबंधित",
    )],
}

# Phrases stating a condition has ended -> that category is "negated" (resolved).
RESOLVED: Dict[str, List[re.Pattern]] = {
    "blocked_road": [re.compile(rf"\b{_ROAD}\b.{{0,20}}?\b(?:reopened|re-opened|cleared|open|passable|clear|restored)\b", _F),
                     re.compile(r"\b(?:debris|tree|obstruction)\s+(?:cleared|removed)\b", _F)],
    "hazardous_area": [re.compile(r"\b(?:water\s+receded|fire\s+(?:out|extinguished|under\s+control)|"
                                  r"leak\s+(?:fixed|stopped|sealed)|wires?\s+(?:removed|cleared|disconnected))\b", _F)],
    "restricted_area": [re.compile(r"\b(?:curfew|cordon|restriction)s?\s+(?:lifted|removed|withdrawn)\b", _F)],
}

# Needs that matter to other departments (not security categories). Wording includes its own lack-words.
CROSS_DEPT: Dict[str, re.Pattern] = {
    "Medical": re.compile(r"\b(?:injur\w+|wounded|bleeding|unconscious|medical\s+(?:help|aid|emergency|assistance)|"
                          r"ambulance|heart\s+attack|pregnan\w+|casualt\w+)\b", _F),
    "Rescue": re.compile(r"\b(?:trapped|stranded|marooned|under\s+(?:the\s+)?(?:rubble|debris)|collaps\w+)\b", _F),
    "Food & Resources": re.compile(r"\b(?:no|out\s+of|run(?:ning)?\s+(?:out|short)\s+of|shortage\s+of|need)\s+"
                                   r"(?:food|drinking\s+water|water|ration\w*|medicine)\b", _F),
}

NEGATORS = {
    "no", "not", "never", "without", "none", "isn't", "isnt", "aren't", "arent", "wasn't", "wasnt",
    "weren't", "werent", "hasn't", "hasnt", "haven't", "havent", "doesn't", "doesnt", "didn't", "didnt",
    "neither", "nor", "nahi", "nahin", "नहीं", "नाही", "false", "rumour", "rumor", "unconfirmed-no",
}
_CLAUSE_SPLIT = re.compile(r"[.;!?\n,]|\bbut\b|\bhowever\b|\bwhile\b|\balthough\b", _F)
_WORD = re.compile(r"[\w'’]+", re.UNICODE)


def _words(t: str) -> List[str]:
    return [w.lower().replace("’", "'") for w in _WORD.findall(t)]


def _negated(prefix: str, matched: str = "") -> bool:
    """Negator within 4 words before the match, or inside it (after its first word, so "no entry" stays positive)."""
    return any(w in NEGATORS for w in _words(prefix)[-4:]) or any(w in NEGATORS for w in _words(matched)[1:])


_BARE_RESOLVER = re.compile(r"^\W*(?:(?:it|this|that)\s+)?(?:(?:is|was|has\s+been|now|already|all)\s+)*"
                            r"(?:cleared|reopened|re-opened|open|passable|restored|resolved|removed|clear)\b", _F)

_BARE_AGAIN = re.compile(r"^\W*(?:(?:it|road)\s+)?(?:is\s+|was\s+|got\s+)?(?:blocked|closed|flooded)\s+again\b", _F)


def classify_text(text) -> Dict[str, List[str]]:
    """Return {"present": [...], "negated": [...]}; never raises.

    Per category the *last* clause that speaks about it wins, so
    "road blocked, now cleared" -> negated and "cleared, blocked again" -> present.
    """
    if not isinstance(text, str) or not text.strip():
        return {"present": [EMPTY_CATEGORY], "negated": []}
    state: Dict[str, str] = {}
    last: Optional[str] = None
    for clause in _CLAUSE_SPLIT.split(text):
        if not clause or not clause.strip():
            continue
        touched = False
        for cat, pats in PATTERNS.items():
            if any(p.search(clause) for p in RESOLVED.get(cat, [])):
                state[cat], last, touched = "negated", cat, True
                continue
            for p in pats:
                m = p.search(clause)
                if m:
                    state[cat] = "negated" if _negated(clause[:m.start()], m.group(0)) else "present"
                    last, touched = cat, True
                    break
        if not touched and last:
            if _BARE_RESOLVER.search(clause):  # "road blocked, now cleared"
                state[last] = "negated"
            elif _BARE_AGAIN.search(clause):   # "cleared, blocked again"
                state[last] = "present"
    present = [c for c, v in state.items() if v == "present"]
    negated = [c for c, v in state.items() if v == "negated"]
    if not present and not negated:
        present = [FALLBACK_CATEGORY]
    return {"present": present, "negated": negated}


def cross_department_needs(text) -> List[str]:
    if not isinstance(text, str):
        return []
    out = []
    for dept, pat in CROSS_DEPT.items():
        for clause in _CLAUSE_SPLIT.split(text):
            m = pat.search(clause)
            if not m:
                continue
            # "Food & Resources" patterns carry their own lack-words ("no food"), so skip negation there.
            if dept == "Food & Resources" or not _negated(clause[:m.start()], m.group(0)):
                out.append(dept)
                break
    return out


SENSITIVE_TEXT = re.compile(
    r"\b(patrol\w*|deploy\w*|checkpoint|unit\s+location|officer\s+location|personnel\s+(?:location|position)|"
    r"convoy|stakeout|route\s+plan|operation\s+plan|safehouse)\b", _F)


def safe_text(text, limit: int = 280) -> str:
    """Redact operational detail and truncate text before echoing it."""
    if not isinstance(text, str):
        return ""
    t = text.strip()[:limit]
    return "[redacted: operational detail]" if SENSITIVE_TEXT.search(t) else t
