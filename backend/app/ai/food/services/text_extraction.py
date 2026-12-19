"""Deterministic extraction of supply requirements from free-text reports.

Key correctness properties (fixing the original Gemini extractor):

- Word-boundary category matching: substrings like ``ors`` inside "monitors",
  "kit" inside "kitchen" or "medical" inside "medical team" no longer create
  false supply requirements.
- Drinking water vs water rescue: drinking/potable/bottled water is a supply
  requirement; trapped/stranded/rescue/flood-water situations are recorded as
  ``water_rescue_indicators`` for referral and are never counted as drinking
  water demand.
- Negation / lack semantics: "no food needed" or "we have enough blankets" is
  excluded (recorded in ``negated_mentions``); "we have no food" or "without
  water" means the supply IS needed (lack of a resource).
- No invented quantities: a mentioned item without an explicit quantity has
  ``quantity=None`` and is reported in ``unquantified_requirements`` instead
  of being counted as 1 unit. Ranges ("5-10 blankets") stay ambiguous.
- Population counts ("for 5 people", "family of 4") are not treated as item
  quantities.
- Affected population, urgency and (in the analyzer) location are recorded
  only when present in the data.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.ai.food.models.contracts import CATEGORY_ALIASES, RESOURCE_CATEGORIES

# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS_RE = re.compile(r"\s+")


def normalize_text(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    cleaned = _CONTROL_RE.sub(" ", text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = (
        cleaned.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u00a0", " ")
    )
    return _WS_RE.sub(" ", cleaned).strip().lower()


def normalize_category(raw: Any) -> Tuple[Optional[str], bool]:
    """Return (canonical_category, recognised).

    Unknown strings map to ``other`` but ``recognised`` is False so the caller
    can flag it. Water-rescue aliases map to ``None`` (never drinking water).
    """
    if not isinstance(raw, str):
        return None, False
    key = _WS_RE.sub(" ", raw.strip().lower())
    if not key:
        return None, False
    if key in RESOURCE_CATEGORIES:
        return key, True
    if key in CATEGORY_ALIASES:
        mapped = CATEGORY_ALIASES[key]
        return mapped, mapped is not None
    normalized_key = key.replace("-", "_").replace(" ", "_")
    if normalized_key in CATEGORY_ALIASES:
        mapped = CATEGORY_ALIASES[normalized_key]
        return mapped, mapped is not None
    if normalized_key in RESOURCE_CATEGORIES:
        return normalized_key, True
    return "other", False


_URGENCY_MAP = {
    "critical": "Critical",
    "emergency": "Critical",
    "severe": "Critical",
    "red": "Critical",
    "immediate": "Critical",
    "high": "High",
    "urgent": "High",
    "orange": "High",
    "medium": "Medium",
    "moderate": "Medium",
    "normal": "Medium",
    "yellow": "Medium",
    "low": "Low",
    "minor": "Low",
    "green": "Low",
}

URGENCY_SCORE = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}


def normalize_urgency(raw: Any, default: str = "Medium") -> Tuple[str, bool]:
    """Return (canonical_urgency, defaulted)."""
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in _URGENCY_MAP:
            return _URGENCY_MAP[key], False
    return default, True


# ---------------------------------------------------------------------------
# Category keyword patterns (word-boundary, explicit phrases only)
# ---------------------------------------------------------------------------

_DRINKING_WATER_WORDS = r"(?:drinking|potable|safe|clean|pure|packaged|bottled|mineral)"

ITEM_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "water": (
        rf"\b{_DRINKING_WATER_WORDS}\s+water\b",
        r"\bwater\s+(?:bottles?|cans?|pouches?|sachets?|tankers?|tanker|jerrycans?|jars?)\b",
        r"\bwater\s+for\s+drinking\b",
        r"\bwater\s+to\s+drink\b",
        r"पीने\s+का\s+पानी",
        r"पिण्याचे\s+पाणी",
        r"पाणी",
    ),
    "medicines": (
        r"\bmedicines?\b",
        r"\bmedications?\b",
        r"\bmeds\b",
        r"\btablets?\b",
        r"\bcapsules?\b",
        r"\bpills?\b",
        r"\bors\b",
        r"\boral\s+rehydration(?:\s+salts?)?\b",
        r"\bfirst[-\s]?aid(?:\s+kits?)?\b",
        r"\bbandages?\b",
        r"\bantiseptics?\b",
        r"\binsulin\b",
        r"\binhalers?\b",
        r"\bsyrups?\b",
        r"\bparacetamol\b",
        r"\bfever\s+medicines?\b",
        r"\bmedical\s+(?:supplies|kits?|kits?|boxes?)\b",
        r"\bmedicine\s+kits?\b",
        r"दवा",
        r"औषध(?:े|ं)?",
    ),
    "food": (
        r"\bfood\b",
        r"\bfoods\b",
        r"\bmeals?\b",
        r"\bcooked\s+food\b",
        r"\bdry\s+(?:food|ration)s?\b",
        r"\bfood\s+(?:packets?|kits?|boxes?|parcels?|supplies)\b",
        r"\brations?\b",
        r"\bration\s+kits?\b",
        r"\bgrains?\b",
        r"\brice\b",
        r"\bwheat\b",
        r"\bflour\b",
        r"\batta\b",
        r"\bdal\b",
        r"\bpulses?\b",
        r"\bbiscuits?\b",
        r"\bbread\b",
        r"\bmilk\s+powder\b",
        r"\bbaby\s+food\b",
        r"\bready[-\s]?to[-\s]?eat\b",
        r"खाना",
        r"भोजन",
        r"अन्न",
        r"राशन",
    ),
    "clothing": (
        r"\bclothing\b",
        r"\bclothes\b",
        r"\bgarments?\b",
        r"\bshirts?\b",
        r"\bt[-\s]?shirts?\b",
        r"\btrousers?\b",
        r"\bpants\b",
        r"\bsarees?\b",
        r"\bsaris?\b",
        r"\bjackets?\b",
        r"\bsweaters?\b",
        r"\bfootwear\b",
        r"\bshoes?\b",
        r"\bchappals?\b",
        r"\bundergarments?\b",
        r"\bdupattas?\b",
        r"\bkurtas?\b",
        r"कपड़े",
        r"कपडे",
    ),
    "blankets": (
        r"\bblankets?\b",
        r"\bquilts?\b",
        r"\bbed\s*sheets?\b",
        r"\bbedsheets?\b",
        r"\bsleeping\s+bags?\b",
        r"\bshawls?\b",
        r"कंबल",
        r"ब्लँकेट",
        r"चादर",
    ),
    "other": (
        r"\bhygiene\s+kits?\b",
        r"\bhygiene\s+(?:supplies|items|products)\b",
        r"\bsanitary\s+(?:pads?|napkins?)\b",
        r"\bsoap\b",
        r"\bdetergent\b",
        r"\btarpaulins?\b",
        r"\btents?\b",
        r"\btorch(?:es)?\b",
        r"\bflashlights?\b",
        r"\bcandles?\b",
        r"\bmatchbox(?:es)?\b",
        r"\bsolar\s+lamps?\b",
        r"\blanterns?\b",
        r"\bbuckets?\b",
        r"\bcooking\s+utensils?\b",
        r"\butensils?\b",
        r"\bessential\s+supplies\b",
        r"\bother\s+essentials?\b",
        r"\bemergency\s+kits?\b",
        r"\bkitchen\s+kits?\b",
    ),
}

_COMPILED_ITEM_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = tuple(
    (category, re.compile(pattern))
    for category, patterns in ITEM_PATTERNS.items()
    for pattern in patterns
)

_GENERIC_WATER_RE = re.compile(r"\bwater\b")

_RESCUE_CONTEXT_RE = re.compile(
    r"\b(rescue|rescued|flood\s+water|water\s+level|waterlogged|water[-\s]logged|"
    r"rising\s+water|water\s+entered|entered\s+(?:the\s+)?house|submerged|swept\s+away|current)\b"
)

WATER_RESCUE_PATTERNS: Tuple[re.Pattern[str], ...] = tuple(
    re.compile(p)
    for p in (
        r"\btrapped\b",
        r"\bstranded\b",
        r"\bmarooned\b",
        r"\bwater\s+rescue\b",
        r"\brescue\b",
        r"\bevacuat(?:e|ed|ion|ing)\b",
        r"\bdrowning\b",
        r"\bswept\s+away\b",
        r"\bcut\s+off\b",
        r"\bsubmerged\b",
        r"\b(?:boat|raft)\b",
        r"\bflood\s+water\s+(?:rising|entered|entering|inside|in)\b",
        r"\bwater\s+level\s+(?:rising|rising\s+fast|increasing)\b",
        r"\bpeople\s+(?:are\s+)?missing\b",
    )
)

_RESCUE_NEGATED_RE = re.compile(
    r"(?:\b(?:not|no\s+one|nobody|none|never)\b.{0,25}\b(?:trapped|stranded|marooned|drowning|rescue|rescued)\b)"
    r"|(?:\b(?:already\s+rescued|rescued\s+already|already\s+evacuated|evacuated\s+already|safe\s+now)\b)"
    r"|(?:\bno\s+(?:rescue|evacuation)\s+(?:needed|required)\b)"
)

# ---------------------------------------------------------------------------
# Polarity cues (resource-need semantics)
# ---------------------------------------------------------------------------

_LACK_CUES = re.compile(
    r"\b(?:"
    r"not\s+enough|insufficient|short\s+of|shortage\s+of|lack\s+of|lacking|lacks?|"
    r"ran\s+out\s+of|run\s+out\s+of|running\s+out\s+of|out\s+of|"
    r"without|"
    r"don'?t\s+have|do\s+not\s+have|doesn'?t\s+have|does\s+not\s+have|"
    r"have\s+no|has\s+no|having\s+no|no\s+longer\s+have|"
    r"are\s+in\s+need\s+of|in\s+urgent\s+need\s+of"
    r")\b"
)

_NON_NEED_CUES = re.compile(
    r"\b(?:"
    r"no\s+(?:[\w'-]+\s+){0,4}?(?:needed|required|necessary)|"
    r"not\s+(?:needed|required|necessary)|"
    r"no\s+need(?:\s+for)?|"
    r"(?:don'?t|do\s+not|doesn'?t|does\s+not|never|no\s+longer)\s+(?:need|require|want)|"
    r"don'?t\s+send|do\s+not\s+send|stop\s+sending|"
    r"already\s+(?:have|got|stocked|arranged|received)|"
    r"(?:have|has|got)\s+(?:enough|sufficient|plenty)|"
    r"have\s+enough|has\s+enough|"
    r"enough|sufficient|plenty|"
    r"stocked|"
    r"no\s+requirement"
    r")\b"
)

_LACK_OVERRIDES_NON_NEED_RE = re.compile(r"\bnot\s+enough\b")
_RESOURCE_NON_NEED_EXCLUSION_RE = re.compile(
    r"\b(?:have|has|got)\s+(?:enough|sufficient)\b|\benough\b|\bsufficient\b"
)

_POSITIVE_CUES = re.compile(
    r"\b(?:"
    r"need|needs|needed|require|requires|required|"
    r"request|requests|requested|"
    r"send|provide|supply|give|distribute|arrange|deliver|"
    r"urgent|urgently|immediately|asap|emergency|"
    r"please|want|demand|demanding"
    r")\b"
)

_NEGATED_POSITIVE_CUE_RE = re.compile(
    r"\b(?:don'?t|do\s+not|doesn'?t|does\s+not|no\s+longer|never)\s+(?:need|require|want)\b"
)

_URGENCY_HINTS = (
    (re.compile(r"\b(?:immediate|immediately|life[-\s]?threatening|critical|emergency|dying)\b"), "Critical"),
    (re.compile(r"\b(?:urgent|urgently|asap|right\s+away|at\s+once|soon)\b"), "High"),
)

_UNIT_MAP = {
    "packet": "packets", "packets": "packets",
    "bottle": "bottles", "bottles": "bottles",
    "box": "boxes", "boxes": "boxes",
    "kit": "kits", "kits": "kits",
    "unit": "units", "units": "units",
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gram": "g", "grams": "g",
    "litre": "litres", "litres": "litres", "liter": "litres", "liters": "litres", "l": "litres",
    "ml": "ml",
    "can": "cans", "cans": "cans",
    "pouch": "pouches", "pouches": "pouches",
    "sachet": "sachets", "sachets": "sachets",
    "bag": "bags", "bags": "bags",
    "sack": "sacks", "sacks": "sacks",
    "bundle": "bundles", "bundles": "bundles",
    "set": "sets", "sets": "sets",
    "pair": "pairs", "pairs": "pairs",
    "carton": "cartons", "cartons": "cartons",
    "crate": "crates", "crates": "crates",
    "piece": "pieces", "pieces": "pieces", "pcs": "pieces",
    "tin": "tins", "tins": "tins",
    "jar": "jars", "jars": "jars",
    "dozen": "dozen",
}

_FILLER_WORDS = {
    "of", "clean", "safe", "pure", "fresh", "packaged", "bottled", "sealed", "new",
    "dry", "cooked", "ready", "emergency", "basic", "large", "small", "medium",
    "extra", "more", "essential", "drinking", "potable", "urgent", "medical",
}

_PEOPLE_NOUNS = r"(?:people|persons?|members?|victims?|residents?|individuals?|souls?)"
_POPULATION_NUMBER_RE = re.compile(rf"\b(\d+)\s+{_PEOPLE_NOUNS}\b")
_POPULATION_FAMILY_OF_RE = re.compile(
    r"\bfamily\s+of\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b"
)
_HOUSEHOLDS_RE = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+famil(?:y|ies)\b")

_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "dozen": 12,
}
_WORD_NUMBER_RE = re.compile(r"\b(" + "|".join(_WORD_NUMBERS) + r")\b")
_NUMBER_RE = re.compile(r"(?<![\w.])(\d+(?:,\d{2,3})+|\d+(?:\.\d+)?)(?![\w.])")
_RANGE_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)(?![\w.])")
_APPROX_PREFIX_RE = re.compile(
    r"\b(?:about|approx(?:imately)?|around|roughly|nearly|almost|at\s+least|more\s+than|over)\s+$"
)

_NON_QUANTITY_FOLLOW_RE = re.compile(
    r"^\s*(?:%|percent\b|km\b|kms\b|kilomet(?:er|re)s?\b|m\b|meters?\b|metres?\b|"
    r"hours?\b|hrs?\b|minutes?\b|mins?\b|days?\b|weeks?\b|months?\b|years?\b|"
    r"am\b|pm\b|:[0-5]\d\b|rs\b|inr\b|rupees?\b|₹)"
)
_NON_QUANTITY_PRECEDE_RE = re.compile(r"(?:₹|\brs\.?\s*|\binr\s*|\+)\s*$")


@dataclass
class ExtractionResult:
    items: List[Dict[str, Any]] = field(default_factory=list)
    negated_mentions: List[Dict[str, Any]] = field(default_factory=list)
    water_rescue_indicators: List[Dict[str, Any]] = field(default_factory=list)
    affected_population: Optional[int] = None
    affected_households: Optional[int] = None
    population_source: Optional[str] = None
    urgency_hint: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "items": self.items,
            "negated_mentions": self.negated_mentions,
            "water_rescue_indicators": self.water_rescue_indicators,
            "affected_population": self.affected_population,
            "affected_households": self.affected_households,
            "population_source": self.population_source,
            "urgency_hint": self.urgency_hint,
        }


# ---------------------------------------------------------------------------
# Sentence / segment handling
# ---------------------------------------------------------------------------

_SENTENCE_SPLIT_RE = re.compile(r"[;!?\n]+|(?<!\d)\.(?!\d)")
_CONTRASTIVE_RE = re.compile(r"\b(but|however|instead|though|although|yet|except)\b")


def _split_sentence_segments(sentence: str) -> List[Tuple[str, bool]]:
    """Split a sentence into (segment, is_contrastive_boundary) tuples."""
    parts: List[Tuple[str, bool]] = []
    # split commas first
    comma_parts = [p.strip() for p in re.split(r"(?<!\d),(?!\d)", sentence)]
    for idx, chunk in enumerate(comma_parts):
        if not chunk:
            continue
        current = chunk
        contrastive = idx > 0
        pieces = _CONTRASTIVE_RE.split(current)
        for j, piece in enumerate(pieces):
            piece = piece.strip()
            if not piece:
                continue
            parts.append((piece, contrastive if j == 0 else True))
            if j > 0:
                contrastive = True
    return parts


def _split_subphrases(segment: str) -> List[Tuple[str, int]]:
    """Return (subphrase, start_offset_in_segment) tuples."""
    pieces: List[Tuple[str, int]] = []
    last = 0
    for m in re.finditer(r"\s+and\s+|\s*&\s*|\s+plus\s+", segment):
        chunk_start, chunk_end = last, m.start()
        chunk = segment[chunk_start:chunk_end]
        if chunk.strip():
            lead = len(chunk) - len(chunk.lstrip())
            pieces.append((chunk.strip(), chunk_start + lead))
        last = m.end()
    tail = segment[last:]
    if tail.strip():
        lead = len(tail) - len(tail.lstrip())
        pieces.append((tail.strip(), last + lead))
    return pieces


def _no_needed_spans(segment: str) -> List[Tuple[int, int]]:
    return [
        m.span()
        for m in re.finditer(r"\bno\b[^.;]{0,80}?\b(?:needed|required|necessary)\b", segment)
    ]


def _has_negated_positive_cue(text: str) -> bool:
    return bool(_NEGATED_POSITIVE_CUE_RE.search(text))


def _has_positive_cue(text: str) -> bool:
    if _has_negated_positive_cue(text):
        stripped = _NEGATED_POSITIVE_CUE_RE.sub(" ", text)
        return bool(_POSITIVE_CUES.search(stripped))
    return bool(_POSITIVE_CUES.search(text))


def _local_non_need(text: str) -> bool:
    """True when the phrase expresses sufficiency / no need (not lack)."""
    if _LACK_CUES.search(text) and not _RESOURCE_NON_NEED_EXCLUSION_RE.search(text):
        return False
    # "enough/sufficient" inside "not enough" / "insufficient" is a LACK
    cleaned = re.sub(r"\b(?:not\s+enough|insufficient)\b", " ", text)
    return bool(_NON_NEED_CUES.search(cleaned))


def _local_lack(text: str) -> bool:
    return bool(_LACK_CUES.search(text))


def _segment_global_non_need(segment: str) -> bool:
    cleaned = re.sub(r"\b(?:not\s+enough|insufficient)\b", " ", segment)
    if re.search(r"\b(?:don'?t|do\s+not|doesn'?t|does\s+not|no\s+longer|never)\s+(?:need|require|want)\b", cleaned):
        return True
    if re.search(r"\bno\s+need(?:\s+for)?\b", cleaned):
        return True
    if re.search(r"\balready\s+(?:have|got|stocked|arranged|received)\b", cleaned):
        return True
    if re.search(r"\b(?:have|has|got)\s+(?:enough|sufficient|plenty)\b", cleaned):
        return True
    # "enough/sufficient" only when not "not enough" (already removed above)
    if re.search(r"\benough\b|\bsufficient\b", cleaned) and not _LACK_CUES.search(cleaned):
        return True
    return False


# ---------------------------------------------------------------------------
# Item mention matching
# ---------------------------------------------------------------------------

@dataclass
class _ItemMatch:
    category: str
    start: int
    end: int
    matched: str
    category_basis: str = "keyword_match"
    ambiguous_category: bool = False


def _find_item_matches(text: str) -> List[_ItemMatch]:
    raw: List[_ItemMatch] = []
    for category, pattern in _COMPILED_ITEM_PATTERNS:
        for m in pattern.finditer(text):
            raw.append(
                _ItemMatch(
                    category=category,
                    start=m.start(),
                    end=m.end(),
                    matched=m.group(0),
                )
            )
    # Longest match wins on overlap
    raw.sort(key=lambda x: (-(x.end - x.start), x.start))
    chosen: List[_ItemMatch] = []
    for cand in raw:
        if any(not (cand.end <= c.start or cand.start >= c.end) for c in chosen):
            continue
        chosen.append(cand)

    # Generic "water" fallback: only if not part of rescue/flood context and
    # not overlapping an existing match.
    for m in _GENERIC_WATER_RE.finditer(text):
        span = (m.start(), m.end())
        if any(not (span[1] <= c.start or span[0] >= c.end) for c in chosen):
            continue
        window_start = max(0, m.start() - 30)
        window_end = min(len(text), m.end() + 30)
        context = text[window_start:window_end]
        if _RESCUE_CONTEXT_RE.search(context):
            # water in rescue/flood context is not drinking water
            continue
        chosen.append(
            _ItemMatch(
                category="water",
                start=m.start(),
                end=m.end(),
                matched=m.group(0),
                category_basis="generic_water_request",
                ambiguous_category=True,
            )
        )
    chosen.sort(key=lambda x: x.start)
    return chosen


# ---------------------------------------------------------------------------
# Quantity extraction
# ---------------------------------------------------------------------------

def _find_unit_after(text: str, pos: int) -> Tuple[Optional[str], int]:
    """Return (canonical_unit, end_pos) for a unit word at/after pos."""
    m = re.match(r"\s*([a-zA-Z]+)\b", text[pos:])
    if not m:
        return None, pos
    token = m.group(1).lower()
    if token in _UNIT_MAP:
        return _UNIT_MAP[token], pos + m.end()
    return None, pos


def _bridge_before_item(bridge: str) -> Optional[str]:
    """Validate text between a quantity token and an item mention.

    Returns the unit found in the bridge (or '') when valid, else None.
    """
    bridge = bridge.strip()
    if not bridge:
        return ""
    words = re.findall(r"[a-zA-Z]+", bridge)
    non_words = re.sub(r"[a-zA-Z\s]", "", bridge)
    if non_words:
        return None
    unit: Optional[str] = None
    for word in words:
        low = word.lower()
        if low in _UNIT_MAP and unit is None:
            unit = _UNIT_MAP[low]
            continue
        if low in _FILLER_WORDS:
            continue
        return None
    return unit or ""


def _bridge_after_item(bridge: str) -> bool:
    bridge = bridge.strip()
    if bridge == "":
        return True
    # allow ":", "=", "-", "x", "quantity", "qty", "of" and unit words
    cleaned = bridge
    for token in (":", "=", "-", "x", "quantity", "qty", "of"):
        cleaned = cleaned.replace(token, " ")
    words = re.findall(r"[a-zA-Z]+", cleaned)
    return all(w.lower() in _UNIT_MAP for w in words)


def _parse_number_token(token: str) -> Optional[float]:
    try:
        value = float(token.replace(",", ""))
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


@dataclass
class _QtyCandidate:
    value: float
    unit: Optional[str]
    estimated: bool
    start: int
    end: int
    text: str
    ambiguous_range_text: Optional[str] = None


def _collect_quantity_candidates(text: str) -> List[_QtyCandidate]:
    candidates: List[_QtyCandidate] = []
    consumed_spans: List[Tuple[int, int]] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= cs or s >= ce) for cs, ce in consumed_spans)

    # Ranges first: "5-10 blankets" or "5 to 10 blankets" -> ambiguous, not invented
    for m in _RANGE_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        consumed_spans.append((m.start(), m.end()))
        candidates.append(
            _QtyCandidate(
                value=0.0,
                unit=None,
                estimated=False,
                start=m.start(),
                end=m.end(),
                text=m.group(0),
                ambiguous_range_text=m.group(0).strip(),
            )
        )

    # Digit numbers
    for m in _NUMBER_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        token = m.group(1)
        digits_only = token.replace(",", "").replace(".", "")
        if len(digits_only) > 7:  # phone numbers / long ids
            continue
        if _NON_QUANTITY_FOLLOW_RE.match(text[m.end():]):
            continue
        if _NON_QUANTITY_PRECEDE_RE.search(text[: m.start()]):
            continue
        value = _parse_number_token(token)
        if value is None:
            continue
        prefix = text[max(0, m.start() - 16): m.start()]
        estimated = bool(_APPROX_PREFIX_RE.search(prefix))
        unit, unit_end = _find_unit_after(text, m.end())
        consumed_spans.append((m.start(), max(m.end(), unit_end)))
        candidates.append(
            _QtyCandidate(
                value=value,
                unit=unit,
                estimated=estimated,
                start=m.start(),
                end=max(m.end(), unit_end),
                text=text[m.start():max(m.end(), unit_end)].strip(),
            )
        )

    # Word numbers ("two blankets", "a dozen blankets")
    for m in _WORD_NUMBER_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        word = m.group(1)
        value = float(_WORD_NUMBERS[word])
        # Do not treat "one" in "no one", "anyone" (boundary handles anyone), "one of"
        before = text[max(0, m.start() - 6): m.start()]
        if re.search(r"\bno\s+$", before):
            continue
        if re.match(r"\s+of\b", text[m.end():]) and word == "one":
            continue
        unit = "units" if word == "dozen" else None
        # check "a dozen"
        if word == "dozen" and re.search(r"\ba\s+$", before):
            unit = "units"
        candidates.append(
            _QtyCandidate(
                value=value,
                unit=unit,
                estimated=False,
                start=m.start(),
                end=m.end(),
                text=m.group(0),
            )
        )
    return candidates


def _quantity_for_match(
    text: str,
    item: _ItemMatch,
    all_items: List[_ItemMatch],
    candidates: List[_QtyCandidate],
) -> Tuple[Optional[float], Optional[str], bool, bool, Optional[str], Optional[str], Optional[str]]:
    """Return (qty, unit, known, estimated, ambiguous_text, raw_text, issue)."""
    relevant: List[Tuple[_QtyCandidate, str]] = []  # (candidate, position)
    for cand in candidates:
        if cand.end <= item.start:
            bridge = text[cand.end: item.start]
            unit = _bridge_before_item(bridge)
            if unit is None:
                continue
            # Reject if bridge is too long (> 4 words) to avoid cross-clause leakage
            if len(re.findall(r"[a-zA-Z]+", bridge)) > 4:
                continue
            # Ensure no other item mention sits between candidate and this item
            if any(cand.end <= other.start and other.end <= item.start and other is not item for other in all_items):
                continue
            relevant.append((cand, "before"))
        elif cand.start >= item.end:
            bridge = text[item.end: cand.start]
            if not _bridge_after_item(bridge):
                continue
            if any(item.end <= other.start and other.end <= cand.start and other is not item for other in all_items):
                continue
            relevant.append((cand, "after"))

    if not relevant:
        return None, None, False, False, None, None, None

    # If a number qualifies for more than one distinct category item, it is
    # ambiguous only when my match is not clearly adjacent to it.
    distinct_items_claimed = 0
    best: Optional[Tuple[_QtyCandidate, str]] = None
    for cand, position in relevant:
        claiming = []
        for other in all_items:
            if other.category == item.category:
                continue
            if position == "before" and cand.end <= other.start:
                bridge = text[cand.end: other.start]
                if _bridge_before_item(bridge) is not None and len(re.findall(r"[a-zA-Z]+", bridge)) <= 4:
                    claiming.append(other)
            if position == "after" and cand.start >= other.end:
                bridge = text[other.end: cand.start]
                if _bridge_after_item(bridge):
                    claiming.append(other)
        if claiming:
            distinct_items_claimed += 1
        if best is None:
            best = (cand, position)

    if best is None:
        return None, None, False, False, None, None, None

    cand, position = best
    if cand.ambiguous_range_text:
        return None, None, False, False, cand.ambiguous_range_text, cand.ambiguous_range_text, "ambiguous_quantity_range"
    if distinct_items_claimed and len(all_items) > 1 and any(c is not cand for c, _ in relevant):
        return None, None, False, False, None, cand.text, "ambiguous_quantity_multiple_items"

    unit = cand.unit
    if unit is None:
        if position == "before":
            bridge_unit = _bridge_before_item(text[cand.end: item.start])
            unit = bridge_unit or None
        if unit is None:
            # phrase like "10 drinking water bottles": unit immediately after item
            unit, _ = _find_unit_after(text, item.end)
    if cand.value <= 0:
        return None, unit, False, False, None, cand.text, "non_positive_quantity"
    return cand.value, unit or "units", True, cand.estimated, None, cand.text, None


# ---------------------------------------------------------------------------
# Main extraction entry point
# ---------------------------------------------------------------------------

def extract_requirements_from_text(description: Any) -> Dict[str, Any]:
    text = normalize_text(description)
    result = ExtractionResult()
    if not text:
        return result.to_dict()

    # Population from text
    population_values: List[int] = []
    for m in _POPULATION_NUMBER_RE.finditer(text):
        try:
            population_values.append(int(m.group(1)))
        except ValueError:
            pass
    for m in _POPULATION_FAMILY_OF_RE.finditer(text):
        val = m.group(1)
        n = int(val) if val.isdigit() else _WORD_NUMBERS.get(val)
        if n:
            population_values.append(n)
    if population_values:
        result.affected_population = max(population_values)
        result.population_source = "text"
    household_values = []
    for m in _HOUSEHOLDS_RE.finditer(text):
        val = m.group(1)
        n = int(val) if val.isdigit() else _WORD_NUMBERS.get(val)
        if n:
            household_values.append(n)
    if household_values:
        result.affected_households = max(household_values)
        if result.population_source is None:
            result.population_source = "text_households"

    # Urgency hint from text
    for pattern, level in _URGENCY_HINTS:
        if pattern.search(text):
            if result.urgency_hint is None or URGENCY_SCORE[level] > URGENCY_SCORE[result.urgency_hint]:
                result.urgency_hint = level

    # Sentence processing
    carry_negated = False
    for raw_sentence in _SENTENCE_SPLIT_RE.split(text):
        sentence = raw_sentence.strip()
        if not sentence:
            continue
        carry_negated = False

        # Water-rescue indicators (sentence-level, negation aware)
        if _RESCUE_NEGATED_RE.search(sentence):
            # record negated rescue mention only if a rescue pattern exists
            rescue_hit = next((p.search(sentence) for p in WATER_RESCUE_PATTERNS if p.search(sentence)), None)
            if rescue_hit:
                result.negated_mentions.append({
                    "category": "water_rescue",
                    "item_text": rescue_hit.group(0),
                    "evidence": rescue_hit.group(0),
                    "reason": "negated_or_resolved",
                })
        else:
            for pattern in WATER_RESCUE_PATTERNS:
                m = pattern.search(sentence)
                if m:
                    result.water_rescue_indicators.append({
                        "phrase": m.group(0),
                        "evidence": m.group(0),
                        "indicates": "water_rescue",
                    })
                    break

        segments = _split_sentence_segments(sentence)
        for segment_text, contrastive_boundary in segments:
            if contrastive_boundary:
                carry_negated = False
            global_non_need = _segment_global_non_need(segment_text)
            no_needed_spans = _no_needed_spans(segment_text)

            subphrases = _split_subphrases(segment_text)
            sub_carry_negated = carry_negated
            for sub, sub_offset in subphrases:
                local_non_need = _local_non_need(sub)
                local_lack = _local_lack(sub) and not local_non_need
                positive_cue = _has_positive_cue(sub) and not local_non_need
                in_no_needed_span = any(
                    span_start < sub_offset + len(sub) and span_end > sub_offset
                    for span_start, span_end in no_needed_spans
                )

                if local_non_need or in_no_needed_span:
                    negated = True
                elif global_non_need:
                    if positive_cue and not re.search(r"\b(?:no|not|never|don'?t)\b", sub):
                        negated = False
                    else:
                        negated = True
                elif local_lack or positive_cue:
                    negated = False
                else:
                    negated = sub_carry_negated

                matches = _find_item_matches(sub)
                if matches:
                    # Group same-category synonym matches within one subphrase
                    grouped: Dict[str, _ItemMatch] = {}
                    for match in matches:
                        existing = grouped.get(match.category)
                        if existing is None or (match.end - match.start) > (existing.end - existing.start):
                            grouped[match.category] = match
                    grouped_list = sorted(grouped.values(), key=lambda x: x.start)
                    candidates = _collect_quantity_candidates(sub)
                    for match in grouped_list:
                        qty, unit, known, estimated, ambiguous_text, raw_text, issue = _quantity_for_match(
                            sub, match, grouped_list, candidates
                        )
                        evidence_bits = [match.matched]
                        if raw_text:
                            evidence_bits.append(raw_text)
                        evidence = " ".join(dict.fromkeys(evidence_bits)).strip()
                        if negated:
                            result.negated_mentions.append({
                                "category": match.category,
                                "item_text": match.matched,
                                "evidence": evidence,
                                "reason": "sufficient_or_not_needed",
                            })
                        else:
                            item: Dict[str, Any] = {
                                "category": match.category,
                                "quantity": qty,
                                "unit": unit if known else None,
                                "quantity_known": known,
                                "quantity_estimated": estimated,
                                "quantity_ambiguous_text": ambiguous_text,
                                "matched_text": match.matched,
                                "category_basis": match.category_basis,
                                "ambiguous_category": match.ambiguous_category,
                                "quantity_issue": issue,
                                "evidence": evidence,
                                "basis": "estimated" if estimated else "reported",
                            }
                            result.items.append(item)

                sub_carry_negated = negated
            carry_negated = sub_carry_negated

    return result.to_dict()


def extract_affected_population_from_fields(record: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
    """Read numeric population fields from a report if present."""
    population: Optional[int] = None
    households: Optional[int] = None
    for key in ("affected_population", "population", "people_count", "affected_people", "people"):
        if key in record and record[key] is not None:
            raw = record[key]
            if isinstance(raw, bool):
                continue
            if isinstance(raw, (int, float)):
                value = int(raw)
            elif isinstance(raw, str) and raw.strip().isdigit():
                value = int(raw.strip())
            else:
                continue
            if 0 < value <= 10_000_000:
                population = max(population or 0, value)
            break
    for key in ("affected_households", "households", "families_count"):
        if key in record and record[key] is not None:
            raw = record[key]
            if isinstance(raw, bool):
                continue
            if isinstance(raw, (int, float)):
                value = int(raw)
            elif isinstance(raw, str) and raw.strip().isdigit():
                value = int(raw.strip())
            else:
                continue
            if 0 < value <= 1_000_000:
                households = max(households or 0, value)
            break
    return population, households
