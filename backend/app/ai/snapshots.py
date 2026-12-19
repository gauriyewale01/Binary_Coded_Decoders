"""Build each AI module's input snapshot from the AEGIS PostgreSQL database.

The AI analyzers were originally delivered as standalone Lambda modules that
accepted a JSON snapshot. In the integrated project every snapshot is read from
the real AEGIS tables (``incidents``, ``sos_requests``, ``department_records``,
the medical registry tables, ``satellite_analysis_jobs`` and the satellite
engine outputs) so the modules analyse live data rather than placeholders.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger("aegis.ai.snapshots")

AEGIS_ROOT = Path(__file__).resolve().parents[3]
SATELLITE_OUTPUTS = AEGIS_ROOT / "satellite" / "outputs"

MAX_ROWS = 1000


# ---------------------------------------------------------------------------
# value helpers
# ---------------------------------------------------------------------------
def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def _data(row: Dict[str, Any]) -> Dict[str, Any]:
    raw = row.get("data")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _first(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _int(value: Any) -> Optional[int]:
    number = _num(value)
    return int(round(number)) if number is not None else None


def _text(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _fetch(conn, sql: str, params: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    try:
        return conn.execute(sql, tuple(params)).fetchall()
    except Exception:  # noqa: BLE001 - a missing optional table must not crash every module
        logger.exception("snapshot query failed")
        return []


def _records(conn, department: str, resource_types: Iterable[str], limit: int = MAX_ROWS) -> List[Dict[str, Any]]:
    types = list(resource_types)
    if not types:
        return []
    placeholders = ",".join(["%s"] * len(types))
    return _fetch(
        conn,
        f"SELECT * FROM department_records WHERE department=%s AND resource_type IN ({placeholders}) "
        "ORDER BY COALESCE(updated_at, created_at) DESC LIMIT %s",
        [department, *types, limit],
    )


# ---------------------------------------------------------------------------
# shared domain mappings
# ---------------------------------------------------------------------------
_DEPT_LABEL = {
    "rescue": "Rescue",
    "medical": "Medical",
    "food-resources": "Food & Resources",
    "security": "Security",
    "administration": "Administration",
}

_STATUS_VERIFIED = {"verified", "field_verified", "field verified", "completed", "resolved"}


def _incident_items(conn, limit: int = MAX_ROWS) -> List[Dict[str, Any]]:
    rows = _fetch(conn, "SELECT * FROM incidents ORDER BY created_at DESC LIMIT %s", [limit])
    items: List[Dict[str, Any]] = []
    for row in rows:
        status = _text(row.get("status")) or "New"
        verified = status.strip().lower() in {"verified", "field_verified", "field verified"}
        items.append(
            {
                "incident_id": row.get("incident_id"),
                "title": row.get("title"),
                "description": _text(row.get("description"), row.get("title")),
                "hazard_type": _text(row.get("hazard_type"), row.get("category")),
                "category": row.get("category"),
                "severity": row.get("severity"),
                "address": _text(row.get("address")) or (
                    f"{row.get('latitude')}, {row.get('longitude')}" if row.get("latitude") is not None else ""
                ),
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "timestamp": _iso(row.get("created_at")),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
                "status": status,
                "assigned_department": row.get("assigned_department"),
                "reporter_id": row.get("reporter_id"),
                "verified": verified,
                "field_verified": verified,
                "sources": ["citizen_report" if row.get("reporter_id") else "department_report"],
            }
        )
    return items


def _sos_items(conn, limit: int = MAX_ROWS) -> List[Dict[str, Any]]:
    rows = _fetch(conn, "SELECT * FROM sos_requests ORDER BY created_at DESC LIMIT %s", [limit])
    items: List[Dict[str, Any]] = []
    for row in rows:
        items.append(
            {
                "request_id": row.get("request_id"),
                "incident_id": row.get("request_id"),
                "description": _text(row.get("description"), row.get("emergency_type")) or "Emergency SOS",
                "emergency_type": row.get("emergency_type"),
                "hazard_type": row.get("emergency_type"),
                "address": f"{row.get('latitude')}, {row.get('longitude')}",
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "status": row.get("status") or "Received",
                "timestamp": _iso(row.get("created_at")),
                "created_at": _iso(row.get("created_at")),
                "reporter_id": row.get("reporter_id"),
            }
        )
    return items


def satellite_intelligence() -> List[Dict[str, Any]]:
    """Latest Sentinel engine metadata, labelled as satellite estimates."""
    items: List[Dict[str, Any]] = []
    for sensor_dir in ("sentinel1", "sentinel2"):
        metadata_path = SATELLITE_OUTPUTS / sensor_dir / "processed" / "metadata.json"
        if not metadata_path.is_file():
            continue
        try:
            meta = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        if meta.get("sensor") and meta.get("bbox_wgs84"):
            analysis = meta.get("analysis") if isinstance(meta.get("analysis"), dict) else {}
            items.append(
                {
                    "sensor": meta.get("sensor"),
                    "disaster_type": meta.get("disaster_type"),
                    "bbox_wgs84": meta.get("bbox_wgs84"),
                    "aoi": meta.get("aoi"),
                    "confidence": meta.get("confidence") or "unknown",
                    "observed_at": meta.get("observed_at")
                    or (meta.get("acquisition_dates") or {}).get("after"),
                    "warning": meta.get("warning") or analysis.get("warning"),
                    "hazard_type": meta.get("disaster_type")
                    or ("flood" if "flood" in str(meta.get("module", "")).lower() else None),
                    "location": meta.get("region_name") or meta.get("location"),
                    "ground_truth": False,
                }
            )
        break
    return items


# ---------------------------------------------------------------------------
# department_records → module-specific rows
# ---------------------------------------------------------------------------
def _record_location(row: Dict[str, Any], data: Dict[str, Any]) -> Optional[str]:
    return _first(row.get("location"), data.get("location_name"), data.get("address"), data.get("location"))


def _food_category_from_text(text: str) -> Optional[str]:
    """Use the Food AI module's own text extractor to read category/quantity."""
    if not text:
        return None
    try:
        from app.ai.food.services.text_extraction import extract_requirements_from_text

        extracted = extract_requirements_from_text(text) or {}
        requirements = extracted.get("requirements") or []
        if requirements and isinstance(requirements[0], dict):
            category = requirements[0].get("category")
            return category if isinstance(category, str) else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _food_quantity_from_text(text: str) -> Optional[int]:
    try:
        from app.ai.food.services.text_extraction import extract_requirements_from_text

        extracted = extract_requirements_from_text(text) or {}
        requirements = extracted.get("requirements") or []
        if requirements and isinstance(requirements[0], dict):
            qty = requirements[0].get("quantity")
            if isinstance(qty, (int, float)):
                return int(qty)
    except Exception:  # noqa: BLE001
        return None
    return None


def _food_category(row: Dict[str, Any], data: Dict[str, Any]) -> Optional[str]:
    explicit = _first(data.get("category"), data.get("item_category"), data.get("resource_type"), data.get("type"))
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    text = " ".join(filter(None, [_text(row.get("title")), _text(data.get("notes"), data.get("description"))]))
    derived = _food_category_from_text(text)
    if derived:
        return derived
    # Fall back to scanning the title for a known category word.
    lowered = text.lower()
    for word, category in (
        ("food", "food"), ("meal", "food"), ("ration", "food"),
        ("water", "water"), ("drinking", "water"),
        ("cloth", "clothing"), ("blanket", "blankets"),
        ("medicine", "medicines"), ("medical", "medicines"), ("medication", "medicines"),
    ):
        if word in lowered:
            return category
    return None


def _record_geo(row: Dict[str, Any], data: Dict[str, Any]):
    lat = _num(_first(data.get("latitude"), data.get("lat"), row.get("latitude")))
    lon = _num(_first(data.get("longitude"), data.get("lng"), data.get("lon"), row.get("longitude")))
    return lat, lon


def _food_inventory_items(conn) -> List[Dict[str, Any]]:
    rows = _records(conn, "food-resources", ("inventory", "warehouses"))
    items: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        if str(row.get("resource_type")) == "warehouses":
            continue
        lat, lon = _record_geo(row, data)
        qty = _first(
            data.get("quantity_available"), data.get("quantity"), data.get("stock"),
            data.get("quantity_in_stock"),
        )
        last_updated = _first(data.get("last_updated"), data.get("updated_at"), _iso(row.get("updated_at")))
        items.append(
            {
                "item_id": row.get("record_id"),
                "category": _food_category(row, data),
                "quantity_available": _num(qty) if qty is not None else None,
                "unit": _first(data.get("unit"), "units"),
                "warehouse_name": _first(data.get("warehouse_name"), data.get("warehouse"), row.get("location"), row.get("title")),
                "organisation": _first(data.get("organisation"), data.get("organization"), data.get("supplier")),
                "latitude": lat,
                "longitude": lon,
                "expiry_date": _first(data.get("expiry_date"), data.get("expiry")),
                "last_updated": last_updated,
                "verified": bool(data.get("verified")) if "verified" in data else False,
                "verification_status": _first(data.get("verification_status"), data.get("verification_level")),
                "status": row.get("status"),
            }
        )
    return items


def _food_resource_requests(conn) -> List[Dict[str, Any]]:
    rows = _records(conn, "food-resources", ("requests", "shortages"))
    items: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        lat, lon = _record_geo(row, data)
        text = " ".join(filter(None, [_text(row.get("title")), _text(data.get("notes"), data.get("description"))]))
        qty = _first(
            data.get("quantity_requested"), data.get("quantity_required"), data.get("quantity"),
            data.get("quantity_needed"),
        )
        if qty is None:
            qty = _food_quantity_from_text(text)
        items.append(
            {
                "request_id": row.get("record_id"),
                "category": _food_category(row, data),
                "quantity_requested": _num(qty) if qty is not None else None,
                "urgency": _first(data.get("urgency"), row.get("priority"), "Medium"),
                "location_name": _record_location(row, data),
                "latitude": lat,
                "longitude": lon,
                "status": row.get("status"),
                "created_at": _iso(row.get("created_at")),
                "incident_id": row.get("incident_id"),
                "title": row.get("title"),
                "notes": _text(data.get("notes"), data.get("description")),
            }
        )
    return items


def _food_distributions(conn) -> List[Dict[str, Any]]:
    rows = _records(conn, "food-resources", ("distributions", "allocations"))
    items: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        qty_alloc = _first(data.get("quantity_allocated"), data.get("quantity"), data.get("allocated"))
        qty_disp = _first(data.get("quantity_dispatched"), data.get("dispatched"))
        qty_deliv = _first(data.get("quantity_delivered"), data.get("delivered"))
        status = (_text(row.get("status")) or "").lower()
        # Derive quantities only from recorded status when explicit fields are absent.
        if qty_alloc is None and qty_disp is None and qty_deliv is None:
            single = _first(data.get("quantity"), data.get("quantity_allocated"))
            qty_alloc = _num(single)
            if status in ("dispatched", "in transit", "in_transit", "out for delivery"):
                qty_disp = _num(single)
            elif status in ("delivered", "completed"):
                qty_disp = _num(single)
                qty_deliv = _num(single)
        items.append(
            {
                "distribution_id": row.get("record_id"),
                "category": _food_category(row, data),
                "quantity_allocated": _num(qty_alloc) if qty_alloc is not None else 0,
                "quantity_dispatched": _num(qty_disp) if qty_disp is not None else 0,
                "quantity_delivered": _num(qty_deliv) if qty_deliv is not None else 0,
                "location_name": _record_location(row, data),
                "status": row.get("status"),
            }
        )
    return items


def _food_deliveries(conn) -> List[Dict[str, Any]]:
    rows = _records(conn, "food-resources", ("deliveries",))
    items: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        items.append(
            {
                "delivery_id": row.get("record_id"),
                "category": _food_category(row, data),
                "status": _first(data.get("delivery_status"), row.get("status")),
                "destination": _record_location(row, data),
                "quantity_delivered": _num(_first(data.get("quantity_delivered"), data.get("delivered"), data.get("quantity"))),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
            }
        )
    return items


def _coordination_requests(conn, *, to_key: Optional[str] = None, from_key: Optional[str] = None) -> List[Dict[str, Any]]:
    rows = _fetch(
        conn,
        "SELECT * FROM department_records WHERE resource_type='coordination-requests' ORDER BY created_at DESC LIMIT %s",
        [MAX_ROWS],
    )
    items: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        from_key_row = (_text(row.get("department")) or "").lower()
        to_dept_raw = _text(data.get("to_department"), data.get("to"), data.get("target_department"))
        from_dept_raw = _text(data.get("from_department"), data.get("from"), data.get("requesting_department"))
        from_label = from_dept_raw or _DEPT_LABEL.get(from_key_row, from_key_row or "Unknown")
        to_label = to_dept_raw or (_DEPT_LABEL.get(to_key or "", ""))
        to_norm = _dept_key(to_label)
        if to_key and to_norm != to_key and _text(row.get("department")).lower() != to_key:
            continue
        if from_key and _dept_key(from_label) != from_key and from_key_row != from_key:
            continue
        status = (_text(row.get("status")) or "Open").lower()
        items.append(
            {
                "id": row.get("record_id"),
                "from_department": from_label,
                "to_department": to_label,
                "request": _text(row.get("title"), data.get("need_type"), data.get("request")),
                "need_type": _text(data.get("need_type"), data.get("category"), data.get("need")),
                "category": _text(data.get("category"), data.get("need_type")),
                "quantity": _num(_first(data.get("quantity"), data.get("quantity_requested"))),
                "reason": _text(data.get("details"), data.get("reason"), data.get("notes"), row.get("title")),
                "details": _text(data.get("details"), data.get("notes")),
                "priority": _text(data.get("priority"), row.get("priority")),
                "incident_id": row.get("incident_id"),
                "status": _text(row.get("status")) or "Open",
                "unresolved": status not in ("completed", "closed", "resolved", "cancelled", "declined"),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
            }
        )
    return items


def _dept_key(label: str) -> str:
    from app.auth import department_key

    return department_key(label)


def _satellite_for_legacy() -> List[Dict[str, Any]]:
    return satellite_intelligence()


# ---------------------------------------------------------------------------
# Admin snapshot
# ---------------------------------------------------------------------------
def _medical_department_output(conn) -> Optional[Dict[str, Any]]:
    try:
        from app.ai.medical import service as medical_service

        res = medical_service.run_analysis(conn)
        summary = res["summary"]
        shortages = ((summary.get("capacity") or {}).get("resources") or {}).get("shortages") or []
        return {
            "generated_at": summary.get("generated_at"),
            "situation_report": res.get("report_text"),
            "medical_resource_shortages": shortages[:50],
            "pending_or_blocked_tasks": (summary.get("delayed_requests") or [])[:20],
            "source": "medical_ai",
        }
    except Exception:  # noqa: BLE001
        logger.exception("medical department output failed")
        return None


def _food_department_output(conn) -> Optional[Dict[str, Any]]:
    try:
        from app.ai.food.models.contracts import DISCLAIMER  # noqa: F401
        from app.ai.food.services.analyzer import FoodResourcesAnalyzer

        snapshot = build_food_snapshot(conn)
        output = FoodResourcesAnalyzer().analyze(snapshot)
        data = output.to_dict() if hasattr(output, "to_dict") else output
        return {
            "generated_at": data.get("generated_at"),
            "situation_report": data.get("consolidated_situation_report") or data.get("situation_report"),
            "shortages_and_surplus": (data.get("shortages_and_surplus") or [])[:50],
            "pending_or_blocked_tasks": (data.get("delayed_or_blocked_deliveries") or [])[:20],
            "source": "food_resources_ai",
        }
    except Exception:  # noqa: BLE001
        logger.exception("food department output failed")
        return None


def _rescue_department_output(conn) -> Optional[Dict[str, Any]]:
    try:
        from app.ai.rescue.services.analyzer import RescueAIAnalyzer

        snapshot = build_rescue_snapshot(conn)
        output = RescueAIAnalyzer().analyze(snapshot, data_source="aegis_database")
        data = output.to_dict() if hasattr(output, "to_dict") else output
        return {
            "generated_at": data.get("generated_at"),
            "operational_briefing": data.get("operational_briefing"),
            "pending_or_blocked_tasks": (data.get("pending_or_blocked_tasks") or [])[:50],
            "source": "rescue_ai",
        }
    except Exception:  # noqa: BLE001
        logger.exception("rescue department output failed")
        return None


def _security_department_output(conn) -> Optional[Dict[str, Any]]:
    try:
        from app.ai.security.services.analyzer import SecurityAIAnalyzer

        snapshot = build_security_snapshot(conn)
        output = SecurityAIAnalyzer().analyze(snapshot, input_source="aegis_database")
        data = output.to_dict() if hasattr(output, "to_dict") else output
        return {
            "generated_at": data.get("generated_at"),
            "situation_report": data.get("situation_report"),
            "pending_or_blocked_tasks": (data.get("delayed_requests") or [])[:20],
            "source": "security_ai",
        }
    except Exception:  # noqa: BLE001
        logger.exception("security department output failed")
        return None


def _admin_tasks(conn) -> List[Dict[str, Any]]:
    rows = _fetch(
        conn,
        """SELECT * FROM department_records
           WHERE resource_type IN ('assignments','requirements','field-updates')
           ORDER BY created_at DESC LIMIT %s""",
        [MAX_ROWS],
    )
    tasks: List[Dict[str, Any]] = []
    for row in rows:
        data = _data(row)
        tasks.append(
            {
                "task_id": row.get("record_id"),
                "title": row.get("title"),
                "department": _DEPT_LABEL.get(_text(row.get("department")).lower(), row.get("department")),
                "status": _first(data.get("task_status"), row.get("status")),
                "priority": row.get("priority"),
                "incident_id": row.get("incident_id"),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
                "due_at": _first(data.get("due_at"), data.get("deadline")),
            }
        )
    return tasks


def _admin_records_section(conn) -> Dict[str, Any]:
    assignments = _fetch(
        conn,
        "SELECT * FROM department_records WHERE resource_type='assignments' AND lower(status) IN ('open','pending','assigned','acknowledged','un acknowledged','blocked','in progress') ORDER BY created_at DESC LIMIT %s",
        [500],
    )
    pending_acks = []
    for row in assignments:
        data = _data(row)
        pending_acks.append(
            {
                "record_id": row.get("record_id"),
                "department": _DEPT_LABEL.get(_text(row.get("department")).lower(), row.get("department")),
                "incident_id": row.get("incident_id") or data.get("incident_id"),
                "title": row.get("title"),
                "status": row.get("status"),
                "requested_at": _iso(row.get("created_at")),
            }
        )
    overdue = []
    for row in assignments:
        if _text(row.get("status")).lower() in ("completed", "resolved", "cancelled", "closed"):
            continue
        overdue.append(
            {
                "task_id": row.get("record_id"),
                "title": row.get("title"),
                "department": _DEPT_LABEL.get(_text(row.get("department")).lower(), row.get("department")),
                "status": row.get("status"),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
                "incident_id": row.get("incident_id"),
            }
        )
    unresolved = [
        {
            "id": item["id"],
            "from": item["from_department"],
            "to": item["to_department"],
            "note": item["request"] or item["reason"],
            "details": item["details"],
            "status": item["status"],
            "created_at": item["created_at"],
        }
        for item in _coordination_requests(conn)
        if item["unresolved"]
    ]
    return {
        "pending_acknowledgements": pending_acks,
        "overdue_tasks": overdue,
        "unresolved_cross_department_requests": unresolved,
        "conflicts": [],
    }


def build_admin_snapshot(conn) -> Dict[str, Any]:
    dept_outputs: Dict[str, Any] = {}
    medical = _medical_department_output(conn)
    if medical:
        dept_outputs["medical"] = medical
    food = _food_department_output(conn)
    if food:
        dept_outputs["food_resources"] = food
    rescue = _rescue_department_output(conn)
    if rescue:
        dept_outputs["rescue"] = rescue
    security = _security_department_output(conn)
    if security:
        dept_outputs["security"] = security
    return {
        "incidents": _incident_items(conn),
        "sos_reports": _sos_items(conn),
        "department_ai_outputs": dept_outputs,
        "admin_records": _admin_records_section(conn),
        "satellite_intelligence": _satellite_for_legacy(),
        "tasks": _admin_tasks(conn),
    }


# ---------------------------------------------------------------------------
# Food snapshot
# ---------------------------------------------------------------------------
def build_food_snapshot(conn) -> Dict[str, Any]:
    return {
        "victim_reports": [
            {
                "incident_id": item["incident_id"],
                "description": item["description"],
                "severity": item["severity"],
                "latitude": item["latitude"],
                "longitude": item["longitude"],
                "address": item["address"],
                "status": item["status"],
                "created_at": item["created_at"],
            }
            for item in _incident_items(conn)
        ],
        "resource_requests": _food_resource_requests(conn),
        "inventory": _food_inventory_items(conn),
        "distributions": _food_distributions(conn),
        "deliveries": _food_deliveries(conn),
        "assignments": [
            {
                "assignment_id": row.get("record_id"),
                "title": row.get("title"),
                "status": row.get("status"),
                "team_label": _data(row).get("team_label"),
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
                "incident_id": row.get("incident_id"),
            }
            for row in _records(conn, "food-resources", ("assignments", "deliveries", "teams"))
        ],
        "cross_department_requests": [
            {
                "id": item["id"],
                "from_department": item["from_department"],
                "category": _food_category({"title": item["request"]}, {"category": item["category"]}),
                "quantity": item["quantity"],
                "reason": item["reason"],
                "status": item["status"],
                "created_at": item["created_at"],
            }
            for item in _coordination_requests(conn, to_key="food-resources")
        ],
        "metadata": {"source": "aegis_postgres", "is_mock": False},
    }


# ---------------------------------------------------------------------------
# Rescue snapshot
# ---------------------------------------------------------------------------
def _rescue_team_status(raw: str) -> str:
    value = (raw or "").strip().lower().replace("_", " ").replace("-", " ")
    if value in ("available", "ready", "standby"):
        return "available"
    if value in ("busy", "deployed", "on duty", "busy deployed"):
        return "busy_deployed"
    if value in ("unavailable", "off duty", "maintenance"):
        return "unavailable"
    if value in ("assigned", "acknowledged", "in progress", "in_progress"):
        return value.replace(" ", "_")
    if value:
        return value.replace(" ", "_")
    return "unavailable"


def _rescue_teams(conn) -> List[Dict[str, Any]]:
    rows = _records(conn, "rescue", ("teams", "availability", "capabilities", "equipment"))
    by_id: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        data = _data(row)
        rtype = _text(row.get("resource_type"))
        if rtype in ("teams", "availability"):
            base_id = _text(data.get("team_id"), row.get("record_id")) or ""
            existing = by_id.get(base_id) or {}
            lat, lon = _record_geo(row, data)
            capabilities = _list(_first(data.get("capabilities"), data.get("capability"), data.get("specialties"), data.get("specialty")))
            by_id[base_id] = {
                **existing,
                "team_id": base_id,
                "name": _first(data.get("team_name"), existing.get("name"), row.get("title")),
                "status": _rescue_team_status(_text(data.get("availability"), data.get("team_status"), row.get("status"))),
                "capabilities": capabilities or existing.get("capabilities") or [],
                "latitude": lat if lat is not None else existing.get("latitude"),
                "longitude": lon if lon is not None else existing.get("longitude"),
                "location": _record_location(row, data),
                "record_id": existing.get("record_id") or row.get("record_id"),
            }
    return list(by_id.values())


def build_rescue_snapshot(conn) -> Dict[str, Any]:
    incidents = _incident_items(conn)
    sos = _sos_items(conn)
    reports: List[Dict[str, Any]] = []
    seen = set()
    for item in incidents + sos:
        rid = item.get("incident_id") or item.get("request_id")
        if not rid or rid in seen:
            continue
        seen.add(rid)
        reports.append(
            {
                "incident_id": rid,
                "description": item.get("description"),
                "hazard_type": item.get("hazard_type"),
                "severity": item.get("severity"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "address": item.get("address"),
                "created_at": item.get("created_at"),
                "status": item.get("status"),
                "field_verified": bool(item.get("field_verified")),
                "source": "aegis_database",
            }
        )
    operational_updates = []
    for row in _records(conn, "rescue", ("field-updates", "assignments")):
        data = _data(row)
        operational_updates.append(
            {
                "update_id": row.get("record_id"),
                "task_id": row.get("record_id"),
                "incident_id": row.get("incident_id"),
                "title": row.get("title"),
                "status": _first(data.get("update_status"), row.get("status")),
                "note": _text(data.get("notes"), data.get("description"), data.get("note")),
                "team_label": _first(data.get("team_label"), data.get("team")),
                "department": "Rescue",
                "created_at": _iso(row.get("created_at")),
                "updated_at": _iso(row.get("updated_at")),
            }
        )
    return {
        "victim_reports": reports,
        "rescue_teams": _rescue_teams(conn),
        "operational_updates": operational_updates,
        "satellite_intelligence": satellite_intelligence(),
        "cross_department_requests": [
            {
                "id": item["id"],
                "from_department": item["from_department"],
                "request": item["request"],
                "details": item["details"],
                "status": item["status"],
                "incident_id": item["incident_id"],
                "created_at": item["created_at"],
            }
            for item in _coordination_requests(conn, to_key="rescue")
        ],
    }


# ---------------------------------------------------------------------------
# Security snapshot
# ---------------------------------------------------------------------------
def build_security_snapshot(conn) -> Dict[str, Any]:
    reports = []
    for item in _incident_items(conn) + _sos_items(conn):
        reports.append(
            {
                "incident_id": item.get("incident_id") or item.get("request_id"),
                "description": item.get("description"),
                "severity": item.get("severity") or "Medium",
                "address": item.get("address"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "timestamp": item.get("timestamp"),
                "status": item.get("status"),
                "field_verified": bool(item.get("field_verified")),
                "officially_confirmed": (_text(item.get("status")).lower() in ("verified",)),
                "hazard_type": item.get("hazard_type"),
            }
        )
    security_updates = []
    for row in _records(conn, "security", ("assignments", "field-updates", "team-availability", "access-requests", "crowd-operations")):
        data = _data(row)
        security_updates.append(
            {
                "task_id": row.get("record_id"),
                "title": row.get("title"),
                "status": row.get("status"),
                "incident_id": row.get("incident_id"),
                "created_at": _iso(row.get("created_at")),
                "due_at": _first(data.get("due_at"), data.get("deadline")),
                "acknowledged_at": _first(data.get("acknowledged_at"), data.get("acknowledged")),
                "department": _DEPT_LABEL.get(_text(row.get("department")).lower(), row.get("department")),
                "notes": _text(data.get("notes"), data.get("description")),
            }
        )
    evacuation_notices = []
    evac_rows = _fetch(
        conn,
        "SELECT * FROM department_records WHERE resource_type='evacuations' ORDER BY created_at DESC LIMIT %s",
        [MAX_ROWS],
    )
    for row in evac_rows:
        data = _data(row)
        evacuation_notices.append(
            {
                "notice_id": row.get("record_id"),
                "title": row.get("title"),
                "status": row.get("status"),
                "area": _record_location(row, data),
                "shelter": _first(data.get("shelter"), data.get("shelter_name"), data.get("assembly_point")),
                "instruction": _text(data.get("instruction"), data.get("instructions"), data.get("notes"), row.get("title")),
                "updated_at": _iso(row.get("updated_at") or row.get("created_at")),
                "conflict_detected": bool(data.get("conflict_detected")) if "conflict_detected" in data else False,
                "conflict_reason": data.get("conflict_reason"),
            }
        )
    department_updates = [
        {
            "id": item["id"],
            "from_department": item["from_department"],
            "request": item["request"] or item["reason"],
            "message": item["request"] or item["reason"],
            "incident_id": item["incident_id"],
            "status": item["status"],
        }
        for item in _coordination_requests(conn, to_key="security")
    ]
    return {
        "victim_reports": reports,
        "satellite_intelligence": satellite_intelligence(),
        "evacuation_notices": evacuation_notices,
        "department_updates": department_updates,
        "security_updates": security_updates,
        "operational_updates": security_updates[:200],
    }


def build_medical_notes(conn) -> Dict[str, Any]:
    """Extra context the integrated Medical module can expose (not used by engine yet)."""
    return {"coordination_total": len(_coordination_requests(conn, to_key="medical"))}
