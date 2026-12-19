"""Disaster severity scoring from satellite change-analysis results.

Severity is a transparent, documented screening indicator derived from the
share of valid analysed pixels flagged as affected by the disaster-specific
analyzer. It is NOT an official damage figure and requires field validation.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

DISASTER_SEVERITY: Dict[str, Dict[str, Any]] = {
    "flood": {
        "metrics": ("potential_new_water_pixels", "potential_new_flood_pixels"),
        "area_keys": ("potential_new_water_area_hectares", "potential_new_flood_area_hectares"),
        "thresholds": (0.5, 2.0, 5.0, 12.0),
        "label": "potential new water / flood extent",
    },
    "wildfire": {
        "metrics": ("potential_burned_pixels",),
        "area_keys": (),
        "thresholds": (0.5, 2.0, 6.0, 15.0),
        "label": "potential burn-related change",
    },
    "drought": {
        "metrics": ("potential_stress_pixels",),
        "area_keys": (),
        "thresholds": (2.0, 8.0, 20.0, 40.0),
        "label": "potential vegetation stress",
    },
    "landslide": {
        "metrics": ("potential_disturbance_pixels",),
        "area_keys": (),
        "thresholds": (0.2, 1.0, 3.0, 8.0),
        "label": "potential terrain/vegetation disturbance",
    },
    "cyclone": {
        "metrics": ("potential_impact_pixels",),
        "area_keys": (),
        "thresholds": (0.5, 2.0, 6.0, 15.0),
        "label": "potential cyclone impact",
    },
}

LEVELS = ("minimal", "low", "moderate", "high", "severe")
LEVEL_RANKS = {name: index for index, name in enumerate(LEVELS)}


def _score_from_percent(pct: float, thresholds) -> int:
    if pct <= 0:
        return 0
    t0, t1, t2, t3 = thresholds
    anchors = [(0.0, 0.0), (t0, 20.0), (t1, 40.0), (t2, 65.0), (t3, 85.0), (t3 * 2.0, 100.0)]
    if pct >= anchors[-1][0]:
        return 100
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if pct <= x1:
            if x1 == x0:
                return int(round(y1))
            return min(100, int(round(y0 + (y1 - y0) * (pct - x0) / (x1 - x0))))
    return 100


def compute_severity(disaster_type: Optional[str], result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a severity dict for a satellite analysis result.

    Keys: level, label, score (0-100), rank (0-4), affected_pixels,
    valid_pixels, affected_percent, affected_area_hectares, thresholds_percent,
    basis, method, valid_common_percentage, disaster_type.
    """
    disaster = (disaster_type or "flood").strip().lower()
    spec = DISASTER_SEVERITY.get(disaster, DISASTER_SEVERITY["flood"])
    res = result if isinstance(result, dict) else {}
    thresholds = tuple(spec["thresholds"])

    affected_pixels = None
    metric_used = None
    for key in spec["metrics"]:
        value = res.get(key)
        if isinstance(value, (int, float)):
            affected_pixels = int(value)
            metric_used = key
            break
    valid_pixels = res.get("valid_common_pixels")
    valid_pixels = int(valid_pixels) if isinstance(valid_pixels, (int, float)) and valid_pixels > 0 else None
    valid_pct = res.get("valid_common_percentage")
    pixel_area = res.get("pixel_area_m2")

    if affected_pixels is None or valid_pixels is None:
        return {
            "level": "unknown",
            "label": "Unknown",
            "score": None,
            "rank": None,
            "disaster_type": disaster,
            "affected_pixels": affected_pixels,
            "valid_pixels": valid_pixels,
            "affected_percent": None,
            "affected_area_hectares": None,
            "metric": metric_used,
            "thresholds_percent": {"low": thresholds[0], "moderate": thresholds[1], "high": thresholds[2], "severe": thresholds[3]},
            "valid_common_percentage": valid_pct,
            "basis": "The analysis result did not include the pixel counts needed to compute severity.",
            "method": "affected share of valid analysed pixels",
        }

    pct = 100.0 * affected_pixels / valid_pixels
    if pct < thresholds[0]:
        level = "minimal"
    elif pct < thresholds[1]:
        level = "low"
    elif pct < thresholds[2]:
        level = "moderate"
    elif pct < thresholds[3]:
        level = "high"
    else:
        level = "severe"
    score = _score_from_percent(pct, thresholds)

    area_hectares = None
    for key in spec["area_keys"]:
        value = res.get(key)
        if isinstance(value, (int, float)):
            area_hectares = round(float(value), 2)
            break
    if area_hectares is None and isinstance(pixel_area, (int, float)):
        area_hectares = round(affected_pixels * float(pixel_area) / 10000.0, 2)

    area_text = f" ({area_hectares:.1f} ha)" if isinstance(area_hectares, (int, float)) else ""
    basis = (
        f"{pct:.2f}% of valid analysed pixels{area_text} show {spec['label']} "
        f"(thresholds: low ≥{thresholds[0]}%, moderate ≥{thresholds[1]}%, "
        f"high ≥{thresholds[2]}%, severe ≥{thresholds[3]}%)."
    )
    return {
        "level": level,
        "label": level.capitalize(),
        "score": score,
        "rank": LEVEL_RANKS[level],
        "disaster_type": disaster,
        "affected_pixels": affected_pixels,
        "valid_pixels": valid_pixels,
        "affected_percent": round(pct, 3),
        "affected_area_hectares": area_hectares,
        "metric": metric_used,
        "thresholds_percent": {"low": thresholds[0], "moderate": thresholds[1], "high": thresholds[2], "severe": thresholds[3]},
        "valid_common_percentage": valid_pct,
        "basis": basis,
        "method": "affected share of valid analysed pixels",
        "disclaimer": "Preliminary satellite screening indicator; validate with field reports and authorised agencies before operational use.",
    }
