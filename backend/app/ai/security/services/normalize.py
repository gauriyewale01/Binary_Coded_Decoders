"""Defensive normalization of AEGIS records into canonical internal shapes.

FIELD ALIASES BELOW ARE ASSUMPTIONS (the real AEGIS schemas were not supplied).
Adjust the alias tuples once real response samples are available; see docs/ENDPOINT_MAPPING.md.
"""
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ALIASES = {
    "id": ("incident_id", "incidentId", "sos_id", "sosId", "request_id", "requestId", "id"),
    "description": ("description", "message", "details", "text", "notes"),
    "severity": ("severity", "urgency", "priority"),
    "address": ("address", "zone", "location_name", "locationName", "area"),
    "timestamp": ("timestamp", "created_at", "createdAt", "reported_at", "reportedAt"),
    "status": ("status", "state"),
    "lat": ("latitude", "lat"),
    "lon": ("longitude", "lng", "lon", "long"),
}
OPEN_STATUSES = {"pending", "received", "new", "open", "unresolved", "delayed", "submitted", "unacknowledged"}
ACTIVE_STATUSES = {"acknowledged", "in_progress", "in progress", "assigned", "dispatched", "ongoing", "en_route"}
CLOSED_STATUSES = {"resolved", "closed", "completed", "cancelled", "canceled", "done", "false_alarm"}
SEVERITIES = ("Critical", "High", "Medium", "Low")


def pick(d: Dict[str, Any], key: str) -> Any:
    for k in ALIASES[key]:
        v = d.get(k)
        if v is not None and not (isinstance(v, str) and not v.strip()):
            return v
    return None


def as_list(v: Any) -> List[Any]:
    return v if isinstance(v, list) else []


def truthy(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in {"true", "yes", "1", "y"}
    return isinstance(v, (int, float)) and v == 1


def parse_ts(v: Any) -> Optional[datetime]:
    """ISO-8601 string or epoch seconds/millis -> aware UTC datetime; None if invalid."""
    try:
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)):
            if not math.isfinite(v) or v <= 0:
                return None
            if v > 1e11:
                v = v / 1000.0
            return datetime.fromtimestamp(v, tz=timezone.utc)
        if isinstance(v, str) and v.strip():
            s = v.strip()
            if re.fullmatch(r"\d{9,13}(\.\d+)?", s):
                return parse_ts(float(s))
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return None


def parse_coords(lat: Any, lon: Any) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Return (lat, lon, issue). issue is None when coordinates are absent or valid."""
    if lat is None and lon is None:
        return None, None, None
    try:
        if isinstance(lat, bool) or isinstance(lon, bool):
            raise ValueError
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None, "non_numeric_coordinates"
    if not (math.isfinite(la) and math.isfinite(lo)) or not (-90 <= la <= 90 and -180 <= lo <= 180):
        return None, None, "coordinates_out_of_range"
    if la == 0 and lo == 0:
        return None, None, "null_island_coordinates"
    return la, lo, None


def norm_status(v: Any) -> str:
    return re.sub(r"[\s-]+", "_", v.strip().lower()) if isinstance(v, str) and v.strip() else "unknown"


def status_class(status: str) -> str:
    s = status.replace("_", " ")
    if status in CLOSED_STATUSES or s in CLOSED_STATUSES:
        return "closed"
    if status in ACTIVE_STATUSES or s in ACTIVE_STATUSES:
        return "active"
    if status in OPEN_STATUSES:
        return "open"
    return "unknown"


def norm_severity(v: Any) -> Optional[str]:
    if isinstance(v, str):
        c = v.strip().capitalize()
        return c if c in SEVERITIES else None
    return None


def norm_report(raw: Any, idx: int, issues: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        issues.append({"source": "incidents", "index": idx, "issue": "record_not_an_object"})
        return None
    rid_raw = pick(raw, "id")
    rid = str(rid_raw) if rid_raw is not None else f"UNIDENTIFIED-{idx + 1}"
    if rid_raw is None:
        issues.append({"source": "incidents", "id": rid, "issue": "missing_id"})
    loc = raw.get("location") if isinstance(raw.get("location"), dict) else {}
    lat_v = pick(raw, "lat") if pick(raw, "lat") is not None else pick(loc, "lat")
    lon_v = pick(raw, "lon") if pick(raw, "lon") is not None else pick(loc, "lon")
    lat, lon, cissue = parse_coords(lat_v, lon_v)
    if cissue:
        issues.append({"source": "incidents", "id": rid, "issue": cissue})
    ts_raw = pick(raw, "timestamp")
    ts = parse_ts(ts_raw)
    if ts is None:
        issues.append({"source": "incidents", "id": rid, "issue": "missing_timestamp" if ts_raw is None else "invalid_timestamp"})
    desc = pick(raw, "description")
    if desc is not None and not isinstance(desc, str):
        issues.append({"source": "incidents", "id": rid, "issue": "description_not_text"})
        desc = None
    address = pick(raw, "address")
    if address is None:
        address = pick(loc, "address")
    status = norm_status(pick(raw, "status"))
    stext = status.replace("_", " ")
    return {
        "id": rid, "description": desc or "", "severity": norm_severity(pick(raw, "severity")),
        "address": address.strip() if isinstance(address, str) else None,
        "lat": lat, "lon": lon, "ts": ts, "status": status, "status_class": status_class(status),
        "field_verified": truthy(raw.get("field_verified")) or stext in {"field verified"},
        "officially_confirmed": truthy(raw.get("officially_confirmed")) or truthy(raw.get("official")),
    }


def norm_task(raw: Any, idx: int, issues: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        issues.append({"source": "security_tasks", "index": idx, "issue": "record_not_an_object"})
        return None
    tid = raw.get("task_id") or raw.get("update_id") or raw.get("id") or f"TASK-{idx + 1}"
    status = norm_status(raw.get("status"))
    return {
        "id": str(tid), "status": status, "status_class": status_class(status),
        "incident_id": str(raw["incident_id"]) if raw.get("incident_id") is not None else None,
        "created": parse_ts(raw.get("created_at") or raw.get("timestamp")),
        "acknowledged": parse_ts(raw.get("acknowledged_at")),
        "due": parse_ts(raw.get("due_at") or raw.get("deadline")),
    }


def norm_notice(raw: Any, idx: int, issues: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        issues.append({"source": "evacuation_notices", "index": idx, "issue": "record_not_an_object"})
        return None
    status = norm_status(raw.get("status") or "active")
    area = raw.get("area") or raw.get("zone") or raw.get("ward") or raw.get("location")
    return {
        "id": str(raw.get("notice_id") or raw.get("id") or f"NOTICE-{idx + 1}"),
        "status": status,
        "active": status in {"active", "issued", "in_force", "ordered"},
        "updated": parse_ts(raw.get("updated_at") or raw.get("timestamp")),
        "area": area.strip().lower() if isinstance(area, str) and area.strip() else None,
        "instruction": (raw.get("shelter") or raw.get("instruction") or raw.get("assembly_point") or "").strip().lower()
        if isinstance(raw.get("shelter") or raw.get("instruction") or raw.get("assembly_point") or "", str) else "",
        "source_conflict_flag": truthy(raw.get("conflict_detected")),
        "source_conflict_reason": raw.get("conflict_reason") if isinstance(raw.get("conflict_reason"), str) else None,
    }


def norm_bbox(raw: Any) -> Optional[List[float]]:
    try:
        if not isinstance(raw, (list, tuple)) or len(raw) != 4 or any(isinstance(x, bool) for x in raw):
            return None
        w, s, e, n = (float(x) for x in raw)
        if not all(math.isfinite(x) for x in (w, s, e, n)):
            return None
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            return None
        return [w, s, e, n]
    except (TypeError, ValueError):
        return None


def norm_confidence(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        m = {"low": 0.3, "medium": 0.6, "moderate": 0.6, "high": 0.85}
        if v.strip().lower() in m:
            return m[v.strip().lower()]
        try:
            v = float(v)
        except ValueError:
            return None
    if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0:
        return round(v / 100.0 if v > 1 else float(v), 3) if v <= 100 else None
    return None


def norm_satellite(raw: Any, idx: int, issues: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        issues.append({"source": "satellite", "index": idx, "issue": "record_not_an_object"})
        return None
    bbox = norm_bbox(raw.get("bbox_wgs84") or raw.get("bbox"))
    if bbox is None:
        issues.append({"source": "satellite", "index": idx, "issue": "invalid_or_missing_bbox"})
        return None
    return {
        "id": str(raw.get("id") or raw.get("scene_id") or f"SAT-{idx + 1}"),
        "bbox": bbox, "confidence": norm_confidence(raw.get("confidence")),
        "observed": parse_ts(raw.get("observed_at") or raw.get("acquired_at") or raw.get("timestamp")),
        "sensor": raw.get("sensor") if isinstance(raw.get("sensor"), str) else None,
        "warning": raw.get("warning") if isinstance(raw.get("warning"), str) else None,
    }
