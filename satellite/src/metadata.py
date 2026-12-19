"""Structured JSON metadata writer for AEGIS analyses."""
import json
import os
from datetime import datetime, timezone

from src.severity import compute_severity


def build_metadata(settings: dict, platform: str, product_type: str, analysis_result: dict,
                   output_files: list, **extra) -> dict:
    """Build metadata for the analysed AOI/disaster window (no fixed location)."""
    aoi = settings.get("aoi") or {}
    region = settings.get("region_name") or "Custom AOI"
    payload = {
        "project": "AEGIS",
        "disaster_type": settings.get("disaster_type", "flood"),
        "region_name": region,
        "location": region,
        "aoi": aoi,
        "bbox_wgs84": settings.get("bbox") or aoi.get("bbox"),
        "platform": platform,
        "product_type": product_type,
        "acquisition_dates": {
            "before_window": [settings.get("before_from"), settings.get("before_to")],
            "after_window": [settings.get("after_from"), settings.get("after_to")],
        },
        "search_windows": {
            "before": [settings.get("before_from"), settings.get("before_to")],
            "after": [settings.get("after_from"), settings.get("after_to")],
        },
        "dates_source": settings.get("dates_source", "fixed"),
        "rolling_params": settings.get("rolling_params"),
        "crs": settings.get("target_crs") or aoi.get("target_crs"),
        "valid_pixel_coverage_percent": analysis_result.get("valid_common_percentage"),
        "severity": compute_severity(settings.get("disaster_type", "flood"), analysis_result),
        "analysis": analysis_result,
        "output_files": output_files,
        "status": "completed_potential_screening",
        "disclaimer": (
            "Satellite indices indicate potential change only and do not verify "
            "disaster occurrence without independent validation."
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    for key, value in extra.items():
        if value is not None:
            payload[key] = value
    return payload


def write_metadata(path: str, payload: dict) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return path
