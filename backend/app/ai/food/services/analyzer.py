"""Core decision-support engine for AEGIS Food & Resources AI.

Safety & reliability rules enforced:

- Never fabricates inventory quantities, deliveries, approvals or dispatches.
- Never counts an unquantified mention as 1 unit; quantities are reported only
  when explicitly present in the input, and approximate values are labelled
  ``estimated``.
- Never assumes reported stock is physically available: every inventory item
  carries ``availability_status`` (``verified`` or ``reported_unverified``),
  expiry status and freshness flags.
- Shortage/surplus compares usable non-expired reported stock with quantified
  demand; expired, zero and negative stock is excluded and listed.
- Suggested allocations draw from a shared remaining-stock ledger across all
  locations/categories, so the same warehouse/organisation is never suggested
  beyond its reported stock and multiple sources are used when needed. Every
  suggestion has ``requires_officer_approval: true`` and ``autonomous_action:
  false``; nothing is approved, dispatched or allocated.
- Duplicate requests (same request_id, or identical content within the
  configured time window) are detected and excluded from totals; conflicting
  duplicates are flagged. Victim reports are deduplicated per report, never
  per incident_id (multiple victims can report the same incident).
- Delivery tracking uses the actual AEGIS status model (requested, approved,
  assigned, dispatched, delivered, partially delivered) plus delayed, blocked,
  incomplete and unacknowledged-assignment flags.
- Uses Amazon Bedrock optionally for the narrative situation report
  (AEGIS_USE_BEDROCK=true) with a numeric-grounding guard and deterministic
  fallback; Bedrock never changes any structured figure.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.ai.food.config import Settings
from app.ai.food.exceptions import ValidationError
from app.ai.food.models.contracts import (
    AnalysisOutput,
    CATEGORY_ALIASES,
    DELIVERY_STAGES,
    DELIVERY_STATUS_ALIASES,
    DISCLAIMER,
    RESOURCE_CATEGORIES,
    SCHEMA_VERSION,
)
from app.ai.food.services.text_extraction import (
    URGENCY_SCORE,
    extract_affected_population_from_fields,
    extract_requirements_from_text,
    normalize_category,
    normalize_text,
    normalize_urgency,
)

logger = logging.getLogger("aegis.food_resources_ai.analyzer")

ALLOWED_DATASETS = (
    "victim_reports",
    "resource_requests",
    "inventory",
    "distributions",
    "deliveries",
    "assignments",
    "cross_department_requests",
)
IGNORED_AND_VALID_KEYS = set(ALLOWED_DATASETS) | {"metadata"}

_NEGATIVE_VERIFICATION = {"false", "no", "0", "unverified", "reported", "unconfirmed", "pending"}
_POSITIVE_VERIFICATION = {"true", "yes", "1", "verified", "confirmed", "field_verified", "officially_confirmed", "physical_verified"}
_PENDING_REQUEST_STATUSES = {"", "pending", "requested", "received", "under review", "under_review", "new", "submitted", "open"}

_PROHIBITED_BEDROCK_RE = re.compile(
    r"(?:\bauto(?:matically)?[-\s]?(?:approved|dispatched|allocated)\b)"
    r"|(?:\bapproved\s+automatically\b)"
    r"|(?:\bAI\s+has\s+(?:approved|dispatched|allocated)\b)"
    r"|(?:\bhas\s+been\s+(?:dispatched|approved|allocated)\s+by\s+(?:the\s+)?AI\b)",
    re.IGNORECASE,
)


def _parse_iso(ts: Any) -> Tuple[Optional[datetime], Optional[str]]:
    """Return (datetime_utc, error_code)."""
    if ts is None or ts == "":
        return None, None
    if not isinstance(ts, str):
        return None, "invalid_timestamp_type"
    text = ts.strip()
    if not text:
        return None, None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None, "invalid_timestamp_format"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc), None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(1 - a, 0.0)))


def _to_number(value: Any, *, minimum: float = 0.0, allow_zero: bool = True) -> Tuple[Optional[float], Optional[str]]:
    """Parse a finite number >= minimum. Returns (value, error)."""
    if value is None or value == "":
        return None, None
    if isinstance(value, bool):
        return None, "invalid_number"
    if isinstance(value, (int, float)):
        parsed = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None, None
        try:
            parsed = float(text)
        except ValueError:
            return None, "invalid_number"
    else:
        return None, "invalid_number"
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None, "invalid_number"
    if parsed < minimum:
        return None, "negative_number" if parsed < 0 else "zero_not_allowed"
    if parsed == 0 and not allow_zero:
        return None, "zero_not_allowed"
    if parsed > 1e12:
        return None, "unrealistic_number"
    return parsed, None


def _clean_str(value: Any) -> Optional[str]:
    if isinstance(value, str):
        cleaned = " ".join(value.split())
        return cleaned or None
    return None


def _parse_coord(value: Any, *, is_lat: bool) -> Tuple[Optional[float], Optional[str]]:
    num, err = _to_number(value, minimum=-1e9) if value is not None else (None, None)
    if err:
        return None, err
    if num is None:
        return None, None
    limit = 90.0 if is_lat else 180.0
    if num < -limit or num > limit:
        return None, "coordinate_out_of_range"
    return num, None


class FoodResourcesAnalyzer:
    def __init__(
        self,
        stale_hours: Optional[int] = None,
        expiry_warning_days: Optional[int] = None,
        now_dt: Optional[datetime] = None,
        settings: Optional[Settings] = None,
        bedrock_client: Any = None,
    ):
        self.settings = settings or Settings.from_env()
        self.stale_hours = self.settings.stale_inventory_hours if stale_hours is None else int(stale_hours)
        self.expiry_warning_days = (
            self.settings.expiry_warning_days if expiry_warning_days is None else int(expiry_warning_days)
        )
        self.now_dt = now_dt
        self.bedrock_client = bedrock_client

    # ------------------------------------------------------------------ utils
    def _now(self) -> datetime:
        value = self.now_dt or datetime.now(timezone.utc)
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _issue(self, issues: List[Dict[str, Any]], dataset: str, index: Optional[int], field: Optional[str], issue: str) -> None:
        entry: Dict[str, Any] = {"dataset": dataset, "issue": issue}
        if index is not None:
            entry["index"] = index
        if field:
            entry["field"] = field
        issues.append(entry)

    # ------------------------------------------------------------- validation
    def _validate_payload(self, payload: Any) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any], List[str]]:
        if not isinstance(payload, dict):
            raise ValidationError(
                "Request body must be a JSON object",
                details=[{"field": "$", "issue": "must be an object"}],
            )
        datasets: Dict[str, List[Dict[str, Any]]] = {}
        issues: List[Dict[str, Any]] = []
        ignored = sorted(k for k in payload.keys() if k not in IGNORED_AND_VALID_KEYS)
        for key in ALLOWED_DATASETS:
            raw = payload.get(key)
            if raw is None:
                datasets[key] = []
                continue
            if not isinstance(raw, list):
                raise ValidationError(
                    f"Field '{key}' must be an array",
                    details=[{"field": key, "issue": "expected array"}],
                )
            datasets[key] = raw
        metadata_raw = payload.get("metadata")
        if metadata_raw is not None and not isinstance(metadata_raw, dict):
            raise ValidationError(
                "Field 'metadata' must be an object",
                details=[{"field": "metadata", "issue": "expected object"}],
            )
        return datasets, metadata_raw or {}, ignored

    # ---------------------------------------------------------- request input
    def _normalize_resource_requests(
        self,
        raws: List[Any],
        issues: List[Dict[str, Any]],
        duplicate_requests: List[Dict[str, Any]],
        suspected_duplicates: List[Dict[str, Any]],
        now: datetime,
    ) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        seen_ids: Dict[str, Dict[str, Any]] = {}
        for idx, raw in enumerate(raws):
            if not isinstance(raw, dict):
                self._issue(issues, "resource_requests", idx, None, "record_not_object")
                continue
            category_raw = raw.get("category")
            category, recognised = normalize_category(category_raw)
            if category is None:
                self._issue(issues, "resource_requests", idx, "category", "invalid_or_rescue_category")
                continue
            if not recognised:
                self._issue(issues, "resource_requests", idx, "category", "unknown_category_mapped_to_other")
            req_id = _clean_str(raw.get("request_id")) or _clean_str(raw.get("id"))
            qty_raw = raw.get("quantity_requested", raw.get("quantity"))
            qty, qty_err = _to_number(qty_raw, allow_zero=False)
            if qty_err:
                self._issue(issues, "resource_requests", idx, "quantity_requested", qty_err)
            quantity_known = qty is not None
            location = (
                _clean_str(raw.get("location_name"))
                or _clean_str(raw.get("address"))
                or _clean_str(raw.get("location"))
            )
            location_missing = location is None
            if location_missing:
                self._issue(issues, "resource_requests", idx, "location_name", "missing_location")
                location = "Unspecified Location"
            urgency, urgency_defaulted = normalize_urgency(raw.get("urgency") if "urgency" in raw else raw.get("severity"))
            if urgency_defaulted:
                self._issue(issues, "resource_requests", idx, "urgency", "missing_or_unknown_urgency_defaulted_medium")
            lat, lat_err = _parse_coord(raw.get("latitude"), is_lat=True)
            lon, lon_err = _parse_coord(raw.get("longitude"), is_lat=False)
            if lat_err:
                self._issue(issues, "resource_requests", idx, "latitude", lat_err)
            if lon_err:
                self._issue(issues, "resource_requests", idx, "longitude", lon_err)
            created_at, ts_err = _parse_iso(raw.get("created_at") or raw.get("reported_at") or raw.get("timestamp"))
            if ts_err:
                self._issue(issues, "resource_requests", idx, "created_at", ts_err)
            status = _clean_str(raw.get("status"))
            status_key = (status or "").strip().lower()
            entry = {
                "request_id": req_id,
                "row_index": idx,
                "row_ref": f"REQ-ROW-{idx}",
                "category": category,
                "quantity_requested": qty,
                "quantity_known": quantity_known,
                "location_name": location,
                "location_missing": location_missing,
                "latitude": lat,
                "longitude": lon,
                "urgency": urgency,
                "urgency_defaulted": urgency_defaulted,
                "status": status or "pending",
                "status_key": status_key,
                "created_at": created_at,
                "created_at_raw": raw.get("created_at") or raw.get("reported_at") or raw.get("timestamp"),
                "incident_id": _clean_str(raw.get("incident_id")),
                "basis": "reported",
                "source": "resource_request",
            }
            if req_id:
                if req_id in seen_ids:
                    first = seen_ids[req_id]
                    conflicts = []
                    if first["category"] != category:
                        conflicts.append("category")
                    if first["quantity_requested"] != qty:
                        conflicts.append("quantity_requested")
                    if first["location_name"] != location:
                        conflicts.append("location_name")
                    if first["urgency"] != urgency:
                        conflicts.append("urgency")
                    duplicate_requests.append({
                        "type": "duplicate_request_id",
                        "request_id": req_id,
                        "first_index": first["row_index"],
                        "duplicate_index": idx,
                        "conflict": bool(conflicts),
                        "conflicting_fields": conflicts,
                        "action": "duplicate excluded from demand totals",
                    })
                    continue
                seen_ids[req_id] = entry
            normalized.append(entry)

        # Content-based suspected duplicate detection (distinct/missing ids)
        kept: List[Dict[str, Any]] = []
        fuzzy_groups: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
        window_minutes = self.settings.duplicate_fuzzy_window_minutes
        for entry in normalized:
            if not entry["quantity_known"]:
                # Unquantified requests cannot be judged identical by content alone.
                kept.append(entry)
                continue
            key = (
                entry["category"],
                entry["quantity_requested"],
                entry["location_name"].strip().lower(),
                entry["urgency"],
            )
            ts = entry["created_at"]
            match = None
            for existing in fuzzy_groups[key]:
                existing_ts = existing["created_at"]
                if ts is not None and existing_ts is not None:
                    delta_minutes = abs((ts - existing_ts).total_seconds()) / 60.0
                    if delta_minutes <= window_minutes:
                        match = existing
                        break
                elif ts is None and existing_ts is None:
                    match = existing
                    break
            if match is not None:
                suspected_duplicates.append({
                    "type": "same_content_possible_duplicate",
                    "category": entry["category"],
                    "quantity_requested": entry["quantity_requested"],
                    "location_name": entry["location_name"],
                    "urgency": entry["urgency"],
                    "kept_request_id": match["request_id"] or match["row_ref"],
                    "dropped_request_id": entry["request_id"] or entry["row_ref"],
                    "first_index": match["row_index"],
                    "duplicate_index": entry["row_index"],
                    "basis": "same category, quantity, location and urgency with no distinguishing timestamp",
                    "action": "suspected duplicate excluded from demand totals; officer review recommended",
                })
                continue
            fuzzy_groups[key].append(entry)
            kept.append(entry)
        return kept

    # ------------------------------------------------------------ victim input
    def _process_victim_reports(
        self,
        raws: List[Any],
        issues: List[Dict[str, Any]],
        duplicate_victim_reports: List[Dict[str, Any]],
        negated_mentions: List[Dict[str, Any]],
        water_rescue_indicators: List[Dict[str, Any]],
        requirement_extractions: List[Dict[str, Any]],
        unquantified: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        reports: List[Dict[str, Any]] = []
        seen_report_ids: Dict[str, int] = {}
        seen_signatures: Dict[Tuple[Any, ...], int] = {}
        for idx, raw in enumerate(raws):
            if not isinstance(raw, dict):
                self._issue(issues, "victim_reports", idx, None, "record_not_object")
                continue
            report_id = (
                _clean_str(raw.get("report_id"))
                or _clean_str(raw.get("request_id"))
                or _clean_str(raw.get("id"))
            )
            if report_id and report_id in seen_report_ids:
                duplicate_victim_reports.append({
                    "type": "duplicate_report_id",
                    "report_id": report_id,
                    "first_index": seen_report_ids[report_id],
                    "duplicate_index": idx,
                    "action": "duplicate victim report excluded",
                })
                continue
            if report_id:
                seen_report_ids[report_id] = idx

            desc_raw = raw.get("description")
            if desc_raw is not None and not isinstance(desc_raw, str):
                self._issue(issues, "victim_reports", idx, "description", "invalid_description_type")
                desc_raw = ""
            report_text = raw.get("report_text") if isinstance(raw.get("report_text"), str) else ""
            description = (desc_raw or "").strip() or report_text.strip()
            normalized_description = normalize_text(description)
            incident_id = _clean_str(raw.get("incident_id")) or _clean_str(raw.get("incident"))
            location = (
                _clean_str(raw.get("address"))
                or _clean_str(raw.get("location_name"))
                or _clean_str(raw.get("location"))
            )
            location_missing = location is None
            if location_missing:
                self._issue(issues, "victim_reports", idx, "address", "missing_location")
                location = "Unspecified Location"
            lat, lat_err = _parse_coord(raw.get("latitude"), is_lat=True)
            lon, lon_err = _parse_coord(raw.get("longitude"), is_lat=False)
            if lat_err:
                self._issue(issues, "victim_reports", idx, "latitude", lat_err)
            if lon_err:
                self._issue(issues, "victim_reports", idx, "longitude", lon_err)
            severity, severity_defaulted = normalize_urgency(
                raw.get("severity") if "severity" in raw else raw.get("urgency")
            )
            text_extract_peek = extract_requirements_from_text(description)
            if severity_defaulted and text_extract_peek.get("urgency_hint"):
                severity = text_extract_peek["urgency_hint"]
                severity_defaulted = False
            elif severity_defaulted:
                self._issue(
                    issues,
                    "victim_reports",
                    idx,
                    "severity",
                    "missing_or_unknown_severity_defaulted_medium"
                    if ("severity" in raw or "urgency" in raw)
                    else "missing_severity_defaulted_medium",
                )
            reported_at, ts_err = _parse_iso(raw.get("reported_at") or raw.get("created_at") or raw.get("timestamp"))
            if ts_err:
                self._issue(issues, "victim_reports", idx, "reported_at", ts_err)

            signature = (incident_id, normalized_description, location.strip().lower()) if normalized_description else None
            if signature is not None and signature in seen_signatures:
                duplicate_victim_reports.append({
                    "type": "identical_report_content",
                    "incident_id": incident_id,
                    "first_index": seen_signatures[signature],
                    "duplicate_index": idx,
                    "action": "identical victim report excluded from demand totals",
                })
                continue
            if signature is not None:
                seen_signatures[signature] = idx

            extracted = text_extract_peek
            field_population, field_households = extract_affected_population_from_fields(raw)
            population = field_population if field_population is not None else extracted["affected_population"]
            households = field_households if field_households is not None else extracted["affected_households"]
            population_source = "reported_field" if field_population is not None else extracted["population_source"]
            source_ref = report_id or f"REPORT-ROW-{idx}"

            report = {
                "report_ref": source_ref,
                "row_index": idx,
                "incident_id": incident_id,
                "location": location,
                "location_missing": location_missing,
                "latitude": lat,
                "longitude": lon,
                "severity": severity,
                "severity_defaulted": severity_defaulted,
                "urgency_hint": extracted["urgency_hint"],
                "affected_population": population,
                "affected_households": households,
                "population_source": population_source,
                "reported_at": reported_at,
                "items": [],
                "negated_count": 0,
                "rescue_indicator_count": 0,
            }
            for neg in extracted["negated_mentions"]:
                report["negated_count"] += 1
                negated_mentions.append({
                    "source_ref": source_ref,
                    "incident_id": incident_id,
                    "location": location,
                    "category": neg["category"],
                    "item_text": neg["item_text"],
                    "evidence": neg["evidence"],
                    "reason": neg["reason"],
                })
            for indicator in extracted["water_rescue_indicators"]:
                report["rescue_indicator_count"] += 1
                water_rescue_indicators.append({
                    "source_ref": source_ref,
                    "incident_id": incident_id,
                    "location": location,
                    "severity": severity,
                    "affected_population": population,
                    "phrase": indicator["phrase"],
                    "evidence": indicator["evidence"],
                    "note": "Indicates a water-rescue need; referred to Rescue. Not counted as drinking water demand.",
                })

            # Collapse unquantified duplicates of a category already quantified in this report
            quantified_categories = {i["category"] for i in extracted["items"] if i["quantity_known"]}
            for item in extracted["items"]:
                if not item["quantity_known"] and item["category"] in quantified_categories:
                    continue
                record = {
                    "source_ref": source_ref,
                    "source": "victim_report",
                    "incident_id": incident_id,
                    "location": location,
                    "latitude": lat,
                    "longitude": lon,
                    "urgency": severity,
                    "affected_population": population,
                    "category": item["category"],
                    "quantity": item["quantity"],
                    "unit": item["unit"],
                    "quantity_known": item["quantity_known"],
                    "quantity_estimated": item["quantity_estimated"],
                    "quantity_ambiguous_text": item["quantity_ambiguous_text"],
                    "category_basis": item["category_basis"],
                    "ambiguous_category": item["ambiguous_category"],
                    "quantity_issue": item["quantity_issue"],
                    "evidence": item["evidence"],
                    "basis": item["basis"],
                }
                report["items"].append(record)
                requirement_extractions.append({
                    "source_ref": source_ref,
                    "source": "victim_report",
                    "incident_id": incident_id,
                    "location": location,
                    "urgency": severity,
                    "affected_population": population,
                    "category": item["category"],
                    "quantity": item["quantity"],
                    "unit": item["unit"],
                    "quantity_known": item["quantity_known"],
                    "quantity_estimated": item["quantity_estimated"],
                    "quantity_ambiguous_text": item["quantity_ambiguous_text"],
                    "ambiguous_category": item["ambiguous_category"],
                    "quantity_issue": item["quantity_issue"],
                    "evidence": item["evidence"],
                    "basis": item["basis"],
                    "category_basis": item["category_basis"],
                })
                if not item["quantity_known"]:
                    unquantified.append({
                        "source_ref": source_ref,
                        "source": "victim_report",
                        "incident_id": incident_id,
                        "location": location,
                        "category": item["category"],
                        "urgency": severity,
                        "ambiguous_text": item["quantity_ambiguous_text"],
                        "issue": item["quantity_issue"] or "quantity_not_stated",
                        "evidence": item["evidence"],
                    })
            reports.append(report)
        return reports

    # ---------------------------------------------------------- inventory input
    def _process_inventory(
        self,
        raws: List[Any],
        issues: List[Dict[str, Any]],
        now: datetime,
    ) -> Dict[str, Any]:
        usable_items: List[Dict[str, Any]] = []
        unavailable_items: List[Dict[str, Any]] = []
        expiry_warnings: List[Dict[str, Any]] = []
        stale_warnings: List[Dict[str, Any]] = []
        seen_ids: Dict[str, int] = {}
        usable_by_cat: Dict[str, float] = defaultdict(float)
        fresh_by_cat: Dict[str, float] = defaultdict(float)
        verified_by_cat: Dict[str, float] = defaultdict(float)
        unverified_by_cat: Dict[str, float] = defaultdict(float)
        remaining_stock: Dict[str, float] = {}
        counters = {
            "records": 0,
            "usable": 0,
            "verified_usable": 0,
            "reported_unverified_usable": 0,
            "stale_usable": 0,
            "expired": 0,
            "out_of_stock": 0,
            "invalid_skipped": 0,
        }
        for idx, raw in enumerate(raws):
            if not isinstance(raw, dict):
                self._issue(issues, "inventory", idx, None, "record_not_object")
                counters["invalid_skipped"] += 1
                continue
            counters["records"] += 1
            item_id_raw = _clean_str(raw.get("item_id"))
            if item_id_raw and item_id_raw in seen_ids:
                self._issue(issues, "inventory", idx, "item_id", "duplicate_item_id_skipped")
                continue
            if not item_id_raw:
                item_id = f"ITEM-ROW-{idx}"
                self._issue(issues, "inventory", idx, "item_id", "missing_item_id_synthetic_assigned")
            else:
                item_id = item_id_raw
            seen_ids[item_id] = idx

            category, recognised = normalize_category(raw.get("category"))
            if category is None:
                self._issue(issues, "inventory", idx, "category", "invalid_or_rescue_category")
                counters["invalid_skipped"] += 1
                continue
            if not recognised:
                self._issue(issues, "inventory", idx, "category", "unknown_category_mapped_to_other")

            qty_raw = raw.get("quantity_available", raw.get("quantity", raw.get("stock")))
            qty, qty_err = _to_number(qty_raw, minimum=0.0, allow_zero=True)
            if qty_err or qty is None:
                self._issue(issues, "inventory", idx, "quantity_available", qty_err or "missing_quantity")
                counters["invalid_skipped"] += 1
                continue

            warehouse = _clean_str(raw.get("warehouse_name")) or _clean_str(raw.get("warehouse"))
            organisation = (
                _clean_str(raw.get("organisation"))
                or _clean_str(raw.get("organization"))
                or _clean_str(raw.get("resource_centre"))
                or _clean_str(raw.get("resource_center"))
                or _clean_str(raw.get("centre_name"))
                or warehouse
            )
            resource_centre = organisation
            lat, lat_err = _parse_coord(raw.get("latitude"), is_lat=True)
            lon, lon_err = _parse_coord(raw.get("longitude"), is_lat=False)
            if lat_err:
                self._issue(issues, "inventory", idx, "latitude", lat_err)
            if lon_err:
                self._issue(issues, "inventory", idx, "longitude", lon_err)

            expiry_raw = raw.get("expiry_date")
            expiry_dt, expiry_err = _parse_iso(expiry_raw)
            expiry_status = "not_applicable"
            is_expired = False
            days_left: Optional[float] = None
            if expiry_err:
                self._issue(issues, "inventory", idx, "expiry_date", expiry_err)
                expiry_status = "invalid_expiry_timestamp"
            elif expiry_dt is not None:
                days_left = (expiry_dt - now).total_seconds() / 86400.0
                if days_left <= 0:
                    is_expired = True
                    expiry_status = "expired"
                elif days_left <= self.expiry_warning_days:
                    expiry_status = "expiring_soon"
                else:
                    expiry_status = "ok"

            last_raw = raw.get("last_updated")
            upd_dt, upd_err = _parse_iso(last_raw)
            stale = False
            stale_reason: Optional[str] = None
            age_hours: Optional[float] = None
            if upd_err:
                self._issue(issues, "inventory", idx, "last_updated", upd_err)
                stale = True
                stale_reason = "invalid_last_updated_timestamp"
            elif upd_dt is None:
                stale = True
                stale_reason = "missing_last_updated_timestamp"
            else:
                age_hours = (now - upd_dt).total_seconds() / 3600.0
                if age_hours < -0.01:
                    self._issue(issues, "inventory", idx, "last_updated", "future_timestamp")
                    stale = True
                    stale_reason = "last_updated_in_the_future"
                elif age_hours > self.stale_hours:
                    stale = True
                    stale_reason = "exceeds_freshness_threshold"
                else:
                    stale = False

            verified_raw = raw.get("verified")
            verification_text = _clean_str(raw.get("verification_status")) or _clean_str(raw.get("verification_level"))
            verified = False
            if isinstance(verified_raw, bool):
                verified = verified_raw
            elif isinstance(verified_raw, str):
                verified = verified_raw.strip().lower() in _POSITIVE_VERIFICATION
            elif verification_text:
                verified = verification_text.strip().lower() in _POSITIVE_VERIFICATION
            availability_status = "verified" if verified else "reported_unverified"

            base_record = {
                "item_id": item_id,
                "category": category,
                "quantity_available": round(qty, 2),
                "unit": _clean_str(raw.get("unit")) or "units",
                "warehouse_name": warehouse,
                "organisation": organisation,
                "resource_centre": resource_centre,
                "latitude": lat,
                "longitude": lon,
                "expiry_date": expiry_raw if isinstance(expiry_raw, str) else None,
                "expiry_status": expiry_status,
                "last_updated": last_raw if isinstance(last_raw, str) else None,
                "age_hours": round(age_hours, 2) if age_hours is not None else None,
                "stale": stale,
                "stale_reason": stale_reason,
                "availability_status": availability_status,
                "verification_basis": "verified" if verified else "reported",
                "basis": "reported",
            }

            if stale:
                stale_warnings.append({
                    "item_id": item_id,
                    "category": category,
                    "warehouse": warehouse,
                    "organisation": organisation,
                    "last_updated": last_raw if isinstance(last_raw, str) else None,
                    "age_hours": round(age_hours, 2) if age_hours is not None else None,
                    "stale": True,
                    "reason": stale_reason or "stale_inventory_record",
                    "note": "Stock record requires re-confirmation before allocation; reported quantity not assumed physically available.",
                })

            if expiry_status == "expiring_soon":
                expiry_warnings.append({
                    "item_id": item_id,
                    "category": category,
                    "warehouse": warehouse,
                    "quantity": round(qty, 2),
                    "expiry_date": expiry_raw,
                    "days_remaining": round(days_left, 1) if days_left is not None else None,
                    "status": "EXPIRING_SOON",
                })
            if is_expired:
                expiry_warnings.append({
                    "item_id": item_id,
                    "category": category,
                    "warehouse": warehouse,
                    "quantity": round(qty, 2),
                    "expiry_date": expiry_raw,
                    "status": "EXPIRED_DO_NOT_ALLOCATE",
                })
                counters["expired"] += 1
                unavailable_items.append({
                    "item_id": item_id,
                    "category": category,
                    "quantity_available": round(qty, 2),
                    "warehouse_name": warehouse,
                    "organisation": organisation,
                    "reason": "expired",
                    "expiry_date": expiry_raw,
                    "availability_status": availability_status,
                })
                continue
            if qty <= 0:
                counters["out_of_stock"] += 1
                unavailable_items.append({
                    "item_id": item_id,
                    "category": category,
                    "quantity_available": round(qty, 2),
                    "warehouse_name": warehouse,
                    "organisation": organisation,
                    "reason": "zero_or_no_stock_reported",
                    "availability_status": availability_status,
                })
                continue

            if stale:
                counters["stale_usable"] += 1

            usable_items.append(base_record)
            counters["usable"] += 1
            if verified:
                counters["verified_usable"] += 1
                verified_by_cat[category] += qty
            else:
                counters["reported_unverified_usable"] += 1
                unverified_by_cat[category] += qty
            usable_by_cat[category] += qty
            if not stale:
                fresh_by_cat[category] += qty
            remaining_stock[item_id] = round(qty, 2)

        # Organisation summary
        org_map: Dict[str, Dict[str, Any]] = {}
        for item in usable_items:
            org = item.get("organisation") or "Unspecified organisation"
            entry = org_map.setdefault(
                org,
                {
                    "organisation": org,
                    "items_count": 0,
                    "categories": defaultdict(float),
                    "usable_quantity": 0.0,
                    "verified_quantity": 0.0,
                    "reported_unverified_quantity": 0.0,
                    "stale_items_count": 0,
                    "last_updated_latest": None,
                },
            )
            entry["items_count"] += 1
            entry["categories"][item["category"]] += item["quantity_available"]
            entry["usable_quantity"] += item["quantity_available"]
            if item["availability_status"] == "verified":
                entry["verified_quantity"] += item["quantity_available"]
            else:
                entry["reported_unverified_quantity"] += item["quantity_available"]
            if item["stale"]:
                entry["stale_items_count"] += 1
            if item["last_updated"] and (
                entry["last_updated_latest"] is None or item["last_updated"] > entry["last_updated_latest"]
            ):
                entry["last_updated_latest"] = item["last_updated"]
        organisation_summary = []
        for org in sorted(org_map):
            entry = org_map[org]
            organisation_summary.append({
                "organisation": org,
                "items_count": entry["items_count"],
                "categories": {k: round(v, 2) for k, v in sorted(entry["categories"].items())},
                "usable_quantity": round(entry["usable_quantity"], 2),
                "verified_quantity": round(entry["verified_quantity"], 2),
                "reported_unverified_quantity": round(entry["reported_unverified_quantity"], 2),
                "stale_items_count": entry["stale_items_count"],
                "last_updated_latest": entry["last_updated_latest"],
                "stock_basis": "reported by organisation; not physically confirmed unless verified",
            })

        verification_summary = {
            "inventory_records": counters["records"],
            "usable_items": counters["usable"],
            "verified_usable_items": counters["verified_usable"],
            "reported_unverified_usable_items": counters["reported_unverified_usable"],
            "stale_usable_items": counters["stale_usable"],
            "expired_items_excluded": counters["expired"],
            "zero_stock_items": counters["out_of_stock"],
            "invalid_records_skipped": counters["invalid_skipped"],
            "usable_quantity_total": round(sum(usable_by_cat.values()), 2),
            "fresh_usable_quantity_total": round(sum(fresh_by_cat.values()), 2),
            "verified_usable_quantity_total": round(sum(verified_by_cat.values()), 2),
            "reported_unverified_usable_quantity_total": round(sum(unverified_by_cat.values()), 2),
            "availability_basis": "reported stock; not physically confirmed unless availability_status=verified",
        }
        return {
            "usable_items": usable_items,
            "unavailable_items": unavailable_items,
            "expiry_warnings": expiry_warnings,
            "stale_warnings": stale_warnings,
            "usable_by_cat": usable_by_cat,
            "fresh_by_cat": fresh_by_cat,
            "verified_by_cat": verified_by_cat,
            "unverified_by_cat": unverified_by_cat,
            "remaining_stock": remaining_stock,
            "organisation_summary": organisation_summary,
            "verification_summary": verification_summary,
        }

    # ------------------------------------------------------ distribution input
    def _normalize_distributions(
        self,
        raws: List[Any],
        issues: List[Dict[str, Any]],
        duplicate_requests: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        allocated: Dict[str, float] = defaultdict(float)
        dispatched: Dict[str, float] = defaultdict(float)
        delivered: Dict[str, float] = defaultdict(float)
        delivered_by_location: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        seen_ids: Dict[str, int] = {}
        records: List[Dict[str, Any]] = []
        for idx, raw in enumerate(raws):
            if not isinstance(raw, dict):
                self._issue(issues, "distributions", idx, None, "record_not_object")
                continue
            dist_id = _clean_str(raw.get("distribution_id")) or _clean_str(raw.get("id"))
            if dist_id and dist_id in seen_ids:
                duplicate_requests.append({
                    "type": "duplicate_distribution_id",
                    "distribution_id": dist_id,
                    "first_index": seen_ids[dist_id],
                    "duplicate_index": idx,
                    "conflict": False,
                    "conflicting_fields": [],
                    "action": "duplicate distribution excluded from totals",
                })
                continue
            if dist_id:
                seen_ids[dist_id] = idx
            category, recognised = normalize_category(raw.get("category"))
            if category is None:
                self._issue(issues, "distributions", idx, "category", "invalid_or_rescue_category")
                continue
            if not recognised:
                self._issue(issues, "distributions", idx, "category", "unknown_category_mapped_to_other")
            values: Dict[str, float] = {}
            invalid_any = False
            for field, aliases in (
                ("allocated", ("quantity_allocated", "allocated_quantity", "allocated")),
                ("dispatched", ("quantity_dispatched", "dispatched_quantity", "dispatched")),
                ("delivered", ("quantity_delivered", "delivered_quantity", "delivered")),
            ):
                raw_val = None
                for alias in aliases:
                    if alias in raw and raw[alias] is not None:
                        raw_val = raw[alias]
                        break
                if raw_val is None:
                    values[field] = 0.0
                    continue
                num, err = _to_number(raw_val, minimum=0.0, allow_zero=True)
                if err or num is None:
                    self._issue(issues, "distributions", idx, field, err or "invalid_quantity")
                    invalid_any = True
                    values[field] = 0.0
                else:
                    values[field] = num
            if invalid_any:
                # Keep any valid fields but flag the record; skip fully if all zero & invalid? Record still counted with valid values.
                pass
            if values["delivered"] > values["dispatched"]:
                self._issue(issues, "distributions", idx, "quantity_delivered", "delivered_exceeds_dispatched_reported")
            if values["dispatched"] > values["allocated"]:
                self._issue(issues, "distributions", idx, "quantity_dispatched", "dispatched_exceeds_allocated_reported")
            location = (
                _clean_str(raw.get("location_name"))
                or _clean_str(raw.get("destination"))
                or _clean_str(raw.get("location"))
            )
            allocated[category] += values["allocated"]
            dispatched[category] += values["dispatched"]
            delivered[category] += values["delivered"]
            if location:
                delivered_by_location[location.strip().lower()][category] += values["delivered"]
            records.append({
                "distribution_id": dist_id,
                "category": category,
                "location": location,
                "allocated": round(values["allocated"], 2),
                "dispatched": round(values["dispatched"], 2),
                "delivered": round(values["delivered"], 2),
                "status_basis": "reported quantities",
            })
        return {
            "allocated": allocated,
            "dispatched": dispatched,
            "delivered": delivered,
            "delivered_by_location": delivered_by_location,
            "records": records,
        }

    # ------------------------------------------------------------ deliveries
    def _normalize_deliveries(
        self,
        deliveries_raw: List[Any],
        assignments_raw: List[Any],
        issues: List[Dict[str, Any]],
        now: datetime,
    ) -> Dict[str, Any]:
        delayed_list: List[Dict[str, Any]] = []
        cancelled_list: List[Dict[str, Any]] = []
        unacknowledged: List[Dict[str, Any]] = []
        status_counts: Dict[str, int] = defaultdict(int)
        summary = {
            "total_deliveries": 0,
            "total_assignments": 0,
            "delayed": 0,
            "blocked": 0,
            "incomplete": 0,
            "cancelled": 0,
            "overdue": 0,
            "unacknowledged_assignments": 0,
            "records_missing_status": 0,
            "deliveries_missing_quantity": 0,
            "by_stage": {stage: 0 for stage in DELIVERY_STAGES},
            "condition_flags_are_not_pipeline_stages": list(("delayed", "blocked", "incomplete", "cancelled")),
        }
        ack_overdue_hours = self.settings.assignment_ack_overdue_hours
        grace_seconds = self.settings.delivery_overdue_grace_minutes * 60.0

        def _normalize_status(raw_value: Any) -> Tuple[Optional[str], Optional[str], bool]:
            text = _clean_str(raw_value)
            if not text:
                return None, None, False
            key = text.strip().lower().replace("_", " ").replace("-", " ")
            key = re.sub(r"\s+", " ", key)
            if key in DELIVERY_STATUS_ALIASES:
                return DELIVERY_STATUS_ALIASES[key], text, True
            return None, text, False

        def _bool_flag(raw: Dict[str, Any], names: Tuple[str, ...]) -> bool:
            for name in names:
                value = raw.get(name)
                if isinstance(value, bool) and value:
                    return True
                if isinstance(value, str) and value.strip().lower() in ("true", "yes", "1"):
                    return True
            return False

        # Deliveries
        seen_delivery_ids: Dict[str, int] = {}
        for idx, raw in enumerate(deliveries_raw):
            if not isinstance(raw, dict):
                self._issue(issues, "deliveries", idx, None, "record_not_object")
                continue
            summary["total_deliveries"] += 1
            delivery_id = _clean_str(raw.get("delivery_id")) or _clean_str(raw.get("id"))
            if not delivery_id:
                delivery_id = f"DELIVERY-ROW-{idx}"
                self._issue(issues, "deliveries", idx, "delivery_id", "missing_delivery_id_synthetic_assigned")
            elif delivery_id in seen_delivery_ids:
                self._issue(issues, "deliveries", idx, "delivery_id", "duplicate_delivery_id_skipped")
                continue
            seen_delivery_ids[delivery_id] = idx

            status_raw = raw.get("status", raw.get("delivery_status", raw.get("stage")))
            stage, reported_status, recognised = _normalize_status(status_raw)
            if status_raw is None or _clean_str(status_raw) is None:
                self._issue(issues, "deliveries", idx, "status", "missing_delivery_status")
                summary["records_missing_status"] += 1
            elif not recognised:
                self._issue(issues, "deliveries", idx, "status", "unrecognised_delivery_status")
            status_key = reported_status.strip().lower() if reported_status else ""
            is_cancelled = status_key in ("cancelled", "canceled") or _bool_flag(raw, ("cancelled", "canceled", "is_cancelled"))
            is_blocked = (
                status_key in ("blocked", "on hold", "hold")
                or _bool_flag(raw, ("blocked", "is_blocked"))
                or bool(_clean_str(raw.get("blocked_reason")))
            )
            is_delayed = (
                status_key in ("delayed", "late")
                or _bool_flag(raw, ("delayed", "is_delayed"))
                or bool(_clean_str(raw.get("delay_reason")))
            )
            is_incomplete = (
                _bool_flag(raw, ("incomplete", "is_incomplete", "partial"))
                or stage == "partially_delivered"
                or status_key == "incomplete"
            )
            expected_raw = raw.get("expected_delivery_at") or raw.get("expected_at") or raw.get("due_at")
            expected_dt, exp_err = _parse_iso(expected_raw)
            if exp_err:
                self._issue(issues, "deliveries", idx, "expected_delivery_at", exp_err)
            overdue = False
            if expected_dt is not None and stage not in ("delivered", "partially_delivered") and not is_cancelled:
                if now.timestamp() > expected_dt.timestamp() + grace_seconds:
                    overdue = True
                    is_delayed = True
            assigned_at_raw = raw.get("assigned_at")
            assigned_dt, asg_err = _parse_iso(assigned_at_raw)
            if asg_err:
                self._issue(issues, "deliveries", idx, "assigned_at", asg_err)
            delivered_dt, del_err = _parse_iso(raw.get("delivered_at"))
            if del_err:
                self._issue(issues, "deliveries", idx, "delivered_at", del_err)

            qty_fields: Dict[str, Optional[float]] = {}
            for field, aliases in (
                ("quantity", ("quantity", "quantity_requested", "quantity_expected")),
                ("quantity_dispatched", ("quantity_dispatched",)),
                ("quantity_delivered", ("quantity_delivered",)),
            ):
                raw_val = None
                for alias in aliases:
                    if alias in raw and raw[alias] is not None:
                        raw_val = raw[alias]
                        break
                if raw_val is None:
                    qty_fields[field] = None
                    continue
                num, err = _to_number(raw_val, minimum=0.0, allow_zero=True)
                if err or num is None:
                    self._issue(issues, "deliveries", idx, field, err or "invalid_quantity")
                    qty_fields[field] = None
                else:
                    qty_fields[field] = round(num, 2)
            if raw.get("quantity") is None and raw.get("quantity_requested") is None and raw.get("quantity_expected") is None:
                summary["deliveries_missing_quantity"] += 1

            category_raw = raw.get("category")
            category, _ = normalize_category(category_raw) if category_raw is not None else (None, False)

            assigned_to = (
                _clean_str(raw.get("assigned_to"))
                or _clean_str(raw.get("assigned_organisation"))
                or _clean_str(raw.get("assigned_organization"))
                or _clean_str(raw.get("organisation"))
                or _clean_str(raw.get("organization"))
            )
            destination = (
                _clean_str(raw.get("destination"))
                or _clean_str(raw.get("location_name"))
                or _clean_str(raw.get("location"))
            )
            acknowledged_at_dt, ack_ts_err = _parse_iso(raw.get("acknowledged_at"))
            if ack_ts_err:
                self._issue(issues, "deliveries", idx, "acknowledged_at", ack_ts_err)
            ack_raw = raw.get("acknowledged")
            if isinstance(ack_raw, bool):
                acknowledged = ack_raw
            elif isinstance(ack_raw, str) and ack_raw.strip().lower() in ("true", "yes", "1", "acknowledged", "accepted"):
                acknowledged = True
            elif isinstance(ack_raw, str) and ack_raw.strip().lower() in ("false", "no", "0", "pending"):
                acknowledged = False
            else:
                acknowledged = acknowledged_at_dt is not None
            if acknowledged_at_dt is not None:
                acknowledged = True

            normalized = {
                "delivery_id": delivery_id,
                "category": category,
                "status": stage,
                "reported_status": reported_status,
                "status_recognised": recognised if reported_status else False,
                "is_delayed": is_delayed,
                "is_blocked": is_blocked,
                "is_incomplete": is_incomplete,
                "is_cancelled": is_cancelled,
                "is_overdue": overdue,
                "destination": destination,
                "assigned_to": assigned_to,
                "acknowledged": acknowledged,
                "acknowledged_at": raw.get("acknowledged_at") if acknowledged_at_dt is not None else None,
                "assigned_at": assigned_at_raw if assigned_dt is not None else None,
                "expected_delivery_at": expected_raw if expected_dt is not None else None,
                "delivered_at": raw.get("delivered_at") if delivered_dt is not None else None,
                "quantity": qty_fields["quantity"],
                "quantity_dispatched": qty_fields["quantity_dispatched"],
                "quantity_delivered": qty_fields["quantity_delivered"],
                "basis": "reported delivery record",
            }

            if is_cancelled:
                summary["cancelled"] += 1
                status_counts["cancelled"] += 1
                cancelled_list.append(normalized)
                continue

            status_key_out = stage if stage else "unknown"
            status_counts[status_key_out] += 1
            if stage:
                summary["by_stage"][stage] += 1
            if is_delayed:
                summary["delayed"] += 1
            if is_blocked:
                summary["blocked"] += 1
            if is_incomplete:
                summary["incomplete"] += 1
            if overdue:
                summary["overdue"] += 1

            if is_delayed or is_blocked or is_incomplete or overdue:
                flagged = dict(normalized)
                flagged["flags"] = {
                    "delayed": is_delayed,
                    "blocked": is_blocked,
                    "incomplete": is_incomplete,
                    "overdue": overdue,
                }
                delayed_list.append(flagged)

            if stage == "assigned" and not acknowledged:
                age_hours: Optional[float] = None
                overdue_ack = False
                if assigned_dt is not None:
                    age_hours = (now - assigned_dt).total_seconds() / 3600.0
                    if age_hours > ack_overdue_hours:
                        overdue_ack = True
                else:
                    self._issue(issues, "deliveries", idx, "assigned_at", "missing_assigned_at")
                if not assigned_to:
                    self._issue(issues, "deliveries", idx, "assigned_to", "missing_assignee")
                unacknowledged.append({
                    "record_type": "delivery",
                    "record_id": delivery_id,
                    "status": stage,
                    "destination": destination,
                    "assigned_to": assigned_to,
                    "assigned_at": normalized["assigned_at"],
                    "age_hours": round(age_hours, 2) if age_hours is not None else None,
                    "acknowledgement_overdue": overdue_ack,
                    "acknowledged": False,
                    "note": "Assignment not acknowledged; officer follow-up recommended.",
                })

        # Standalone assignment records
        seen_assignment_ids: Dict[str, int] = {}
        for idx, raw in enumerate(assignments_raw):
            if not isinstance(raw, dict):
                self._issue(issues, "assignments", idx, None, "record_not_object")
                continue
            summary["total_assignments"] += 1
            assignment_id = _clean_str(raw.get("assignment_id")) or _clean_str(raw.get("id"))
            if not assignment_id:
                assignment_id = f"ASSIGNMENT-ROW-{idx}"
                self._issue(issues, "assignments", idx, "assignment_id", "missing_assignment_id_synthetic_assigned")
            elif assignment_id in seen_assignment_ids:
                self._issue(issues, "assignments", idx, "assignment_id", "duplicate_assignment_id_skipped")
                continue
            seen_assignment_ids[assignment_id] = idx
            status_text = _clean_str(raw.get("status")) or ""
            status_key = status_text.strip().lower().replace("_", " ")
            ack_at_dt, ack_err = _parse_iso(raw.get("acknowledged_at"))
            if ack_err:
                self._issue(issues, "assignments", idx, "acknowledged_at", ack_err)
            ack_raw = raw.get("acknowledged")
            if isinstance(ack_raw, bool):
                acknowledged = ack_raw
            elif isinstance(ack_raw, str) and ack_raw.strip().lower() in ("true", "yes", "1", "acknowledged", "accepted"):
                acknowledged = True
            elif isinstance(ack_raw, str) and ack_raw.strip().lower() in ("false", "no", "0", "pending"):
                acknowledged = False
            else:
                acknowledged = ack_at_dt is not None or status_key in ("acknowledged", "accepted", "in progress", "dispatched", "delivered", "completed")
            if ack_at_dt is not None:
                acknowledged = True
            if status_key in ("cancelled", "canceled"):
                summary["cancelled"] += 1
                continue
            assigned_dt, asg_err = _parse_iso(raw.get("assigned_at") or raw.get("created_at"))
            if asg_err:
                self._issue(issues, "assignments", idx, "assigned_at", asg_err)
            assigned_to = (
                _clean_str(raw.get("assigned_to"))
                or _clean_str(raw.get("organisation"))
                or _clean_str(raw.get("organization"))
                or _clean_str(raw.get("resource_centre"))
            )
            destination = _clean_str(raw.get("destination")) or _clean_str(raw.get("location_name"))
            is_assigned_stage = status_key in ("assigned", "pending acceptance", "pending_acceptance", "assigned pending acknowledgement")
            if is_assigned_stage and not acknowledged:
                age_hours = None
                overdue_ack = False
                if assigned_dt is not None:
                    age_hours = (now - assigned_dt).total_seconds() / 3600.0
                    overdue_ack = age_hours > ack_overdue_hours
                else:
                    self._issue(issues, "assignments", idx, "assigned_at", "missing_assigned_at")
                if not assigned_to:
                    self._issue(issues, "assignments", idx, "assigned_to", "missing_assignee")
                unacknowledged.append({
                    "record_type": "assignment",
                    "record_id": assignment_id,
                    "status": "assigned",
                    "destination": destination,
                    "assigned_to": assigned_to,
                    "assigned_at": raw.get("assigned_at") if assigned_dt is not None else None,
                    "age_hours": round(age_hours, 2) if age_hours is not None else None,
                    "acknowledgement_overdue": overdue_ack,
                    "acknowledged": False,
                    "note": "Assignment not acknowledged; officer follow-up recommended.",
                })

        summary["unacknowledged_assignments"] = len(unacknowledged)
        summary["status_counts"] = dict(status_counts)
        return {
            "delayed_or_incomplete": delayed_list,
            "cancelled": cancelled_list,
            "unacknowledged": unacknowledged,
            "status_counts": dict(status_counts),
            "summary": summary,
        }

    # -------------------------------------------------------- cross department
    def _normalize_cross_department(self, raws: List[Any], issues: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for idx, raw in enumerate(raws):
            if not isinstance(raw, dict):
                self._issue(issues, "cross_department_requests", idx, None, "record_not_object")
                continue
            category, recognised = normalize_category(raw.get("category"))
            if category is None:
                self._issue(issues, "cross_department_requests", idx, "category", "invalid_or_rescue_category")
                continue
            if not recognised:
                self._issue(issues, "cross_department_requests", idx, "category", "unknown_category_mapped_to_other")
            qty, qty_err = _to_number(raw.get("quantity", raw.get("quantity_requested")), allow_zero=False)
            if qty_err:
                self._issue(issues, "cross_department_requests", idx, "quantity", qty_err)
            result.append({
                "request_id": _clean_str(raw.get("request_id")),
                "from_department": _clean_str(raw.get("from_department")) or _clean_str(raw.get("department")),
                "category": category,
                "quantity": round(qty, 2) if qty is not None else None,
                "quantity_known": qty is not None,
                "reason": (_clean_str(raw.get("reason")) or "")[:200] or None,
                "urgency": normalize_urgency(raw.get("urgency"))[0] if "urgency" in raw else None,
                "status": "reported_cross_department_requirement",
                "note": "Reported by another department; shown separately and NOT included in Food & Resources demand totals.",
            })
        return result

    # ------------------------------------------------------------ allocations
    def _build_allocations(
        self,
        loc_list: List[Dict[str, Any]],
        usable_items: List[Dict[str, Any]],
        remaining_stock: Dict[str, float],
        needs_escalation_note: str,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, float], Dict[str, float]]:
        suggested: List[Dict[str, Any]] = []
        suggested_by_org: Dict[str, float] = defaultdict(float)
        suggested_by_item: Dict[str, float] = defaultdict(float)
        ordered_locations = sorted(
            loc_list,
            key=lambda x: (-URGENCY_SCORE.get(x["max_urgency"], 1), -x["total_requested"], x["location"]),
        )
        for loc in ordered_locations:
            for category in sorted(loc["categories"].keys()):
                requested_qty = round(float(loc["categories"][category]), 2)
                if requested_qty <= 0:
                    continue
                candidates = [
                    item
                    for item in usable_items
                    if item["category"] == category and remaining_stock.get(item["item_id"], 0.0) > 0
                ]
                if not candidates:
                    suggested.append({
                        "destination": loc["location"],
                        "category": category,
                        "requested_quantity": requested_qty,
                        "suggested_quantity": 0.0,
                        "unmet_quantity": requested_qty,
                        "source_warehouse": None,
                        "source_organisation": None,
                        "source_item_id": None,
                        "distance_km": None,
                        "priority": loc["max_urgency"],
                        "requires_officer_approval": True,
                        "autonomous_action": False,
                        "allocation_status": "no_usable_stock_reported",
                        "reasoning": (
                            f"Urgency={loc['max_urgency']}; demand={requested_qty} {category}. No non-expired usable stock is "
                            f"reported for '{category}' (or remaining stock is exhausted by higher-priority suggestions). "
                            f"{needs_escalation_note} Suggestion only — requires authorised officer approval."
                        ),
                        "evidence": [
                            f"location_demand[{category}]={requested_qty}",
                            "usable_reported_stock=0 remaining",
                            "expired/zero stock excluded",
                        ],
                    })
                    continue

                def _cand_key(item: Dict[str, Any]) -> Tuple[int, float, float, str]:
                    has_distance = (
                        loc.get("latitude") is not None
                        and loc.get("longitude") is not None
                        and item.get("latitude") is not None
                        and item.get("longitude") is not None
                    )
                    if has_distance:
                        dist = _haversine_km(
                            float(loc["latitude"]),
                            float(loc["longitude"]),
                            float(item["latitude"]),
                            float(item["longitude"]),
                        )
                        return (0, dist, -remaining_stock.get(item["item_id"], 0.0), item["item_id"])
                    return (1, 0.0, -remaining_stock.get(item["item_id"], 0.0), item["item_id"])

                remaining_need = requested_qty
                for cand in sorted(candidates, key=_cand_key):
                    if remaining_need <= 0:
                        break
                    avail = round(remaining_stock.get(cand["item_id"], 0.0), 2)
                    if avail <= 0:
                        continue
                    take = round(min(remaining_need, avail), 2)
                    remaining_stock[cand["item_id"]] = round(avail - take, 2)
                    remaining_need = round(remaining_need - take, 2)
                    suggested_by_org[cand.get("organisation") or "Unspecified organisation"] += take
                    suggested_by_item[cand["item_id"]] += take
                    dist_km: Optional[float] = None
                    if (
                        loc.get("latitude") is not None
                        and loc.get("longitude") is not None
                        and cand.get("latitude") is not None
                        and cand.get("longitude") is not None
                    ):
                        dist_km = round(
                            _haversine_km(
                                float(loc["latitude"]),
                                float(loc["longitude"]),
                                float(cand["latitude"]),
                                float(cand["longitude"]),
                            ),
                            1,
                        )
                    evidence = [
                        f"location_urgency={loc['max_urgency']}",
                        f"location_demand[{category}]={requested_qty}",
                        f"source_reported_usable_stock={avail}",
                        f"source_availability_status={cand['availability_status']}",
                        f"source_stale={str(cand['stale']).lower()}",
                    ]
                    if dist_km is not None:
                        evidence.append(f"distance_km={dist_km}")
                    else:
                        evidence.append("distance_km=unknown (missing coordinates)")
                    evidence.append(f"remaining_stock_after_suggestion={remaining_need}")
                    reasoning_bits = [
                        f"Urgency={loc['max_urgency']}; demand={requested_qty} {category}.",
                        f"Source reports {avail} usable units (availability: {cand['availability_status']}; "
                        f"{'stale record — re-confirm before use' if cand['stale'] else 'fresh record'}).",
                    ]
                    if dist_km is not None:
                        reasoning_bits.append(f"Distance ~{dist_km} km.")
                    else:
                        reasoning_bits.append("Distance unknown (missing coordinates).")
                    if remaining_need > 0:
                        reasoning_bits.append(f"{remaining_need} units still unmet from reported stock after this source.")
                    reasoning_bits.append("Suggestion only — requires authorised officer approval; nothing has been approved, allocated or dispatched.")
                    suggested.append({
                        "destination": loc["location"],
                        "category": category,
                        "requested_quantity": requested_qty,
                        "suggested_quantity": take,
                        "unmet_quantity": remaining_need,
                        "source_warehouse": cand.get("warehouse_name"),
                        "source_organisation": cand.get("organisation"),
                        "source_item_id": cand["item_id"],
                        "source_availability_status": cand["availability_status"],
                        "source_record_stale": cand["stale"],
                        "distance_km": dist_km,
                        "priority": loc["max_urgency"],
                        "requires_officer_approval": True,
                        "autonomous_action": False,
                        "allocation_status": "suggested" if remaining_need == 0 else "partial_unmet_remaining",
                        "reasoning": " ".join(reasoning_bits),
                        "evidence": evidence,
                    })
                if remaining_need > 0:
                    suggested.append({
                        "destination": loc["location"],
                        "category": category,
                        "requested_quantity": requested_qty,
                        "suggested_quantity": 0.0,
                        "unmet_quantity": remaining_need,
                        "source_warehouse": None,
                        "source_organisation": None,
                        "source_item_id": None,
                        "distance_km": None,
                        "priority": loc["max_urgency"],
                        "requires_officer_approval": True,
                        "autonomous_action": False,
                        "allocation_status": "unmet_after_available_stock",
                        "reasoning": (
                            f"Urgency={loc['max_urgency']}; demand={requested_qty} {category}; reported usable stock across all "
                            f"sources is insufficient by {remaining_need} units. {needs_escalation_note} Suggestion only — "
                            f"requires authorised officer approval."
                        ),
                        "evidence": [
                            f"location_demand[{category}]={requested_qty}",
                            f"unmet_after_all_reported_sources={remaining_need}",
                        ],
                    })
        return suggested, dict(suggested_by_org), dict(suggested_by_item)

    # ------------------------------------------------------------ bedrock
    def _call_bedrock_sitrep(self, facts: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        if not self.settings.use_bedrock:
            return None, None
        client = self.bedrock_client
        try:
            if client is None:
                import boto3
                from botocore.config import Config as BotoConfig

                client = boto3.client(
                    "bedrock-runtime",
                    region_name=self.settings.aws_region,
                    config=BotoConfig(
                        connect_timeout=self.settings.bedrock_timeout_seconds,
                        read_timeout=self.settings.bedrock_timeout_seconds,
                    ),
                )
            prompt = (
                "You are the AEGIS Food & Resources AI decision-support narrator. Write a concise, "
                "factual operational situation report (max 120 words) for authorised department officers "
                "based ONLY on the JSON facts below. Use only numbers that appear in the JSON. Never invent "
                "quantities, deliveries or locations. State that reported stock is unverified unless marked "
                "verified, and that all suggested allocations require officer approval. Never claim that "
                "anything was approved, dispatched, allocated or completed by the AI.\n"
                + json.dumps(facts, ensure_ascii=False, sort_keys=True)
            )
            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": self.settings.bedrock_max_tokens,
                "temperature": self.settings.bedrock_temperature,
                "messages": [{"role": "user", "content": prompt}],
            }
            response = client.invoke_model(
                modelId=self.settings.bedrock_model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json",
            )
            raw_body = response.get("body") if isinstance(response, dict) else None
            if raw_body is None:
                return None, "empty_bedrock_response"
            if hasattr(raw_body, "read"):
                raw_body = raw_body.read()
            if isinstance(raw_body, (bytes, bytearray)):
                raw_body = raw_body.decode("utf-8")
            parsed = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
            text = None
            if isinstance(parsed, dict):
                content = parsed.get("content")
                if isinstance(content, list) and content and isinstance(content[0], dict):
                    text = content[0].get("text")
                if not text and isinstance(parsed.get("results"), list) and parsed["results"]:
                    first = parsed["results"][0]
                    if isinstance(first, dict):
                        text = first.get("outputText")
            if not isinstance(text, str) or not text.strip():
                return None, "empty_bedrock_text"
            text = " ".join(text.split()).strip()
            if len(text) > 3000:
                text = text[:3000].rsplit(" ", 1)[0] + "…"
            if _PROHIBITED_BEDROCK_RE.search(text):
                return None, "prohibited_autonomous_action_claim"
            facts_numbers = {
                float(n) for n in re.findall(r"\d+(?:\.\d+)?", json.dumps(facts, ensure_ascii=False))
            }
            output_numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
            unsupported = {n for n in output_numbers if n not in facts_numbers}
            if unsupported:
                return None, "ungrounded_number_in_bedrock_output"
            return text, None
        except Exception as exc:  # noqa: BLE001 - Bedrock is optional; fallback always exists
            logger.warning("Bedrock situation report failed: %s", type(exc).__name__)
            return None, f"bedrock_error:{type(exc).__name__}"

    # ---------------------------------------------------------------- analyze
    def analyze(self, payload: Any, *, redact_sensitive: bool = False) -> AnalysisOutput:
        now = self._now()
        datasets, metadata, ignored_fields = self._validate_payload(payload)
        raw_counts = {k: len(v) for k, v in datasets.items()}
        total_raw_records = sum(raw_counts.values())
        issues: List[Dict[str, Any]] = []

        if payload.get("metadata") is None and "metadata" in payload:
            self._issue(issues, "metadata", None, "metadata", "null_metadata_treated_as_empty")
        for key in ALLOWED_DATASETS:
            if key in payload and payload[key] is None:
                self._issue(issues, key, None, None, "null_dataset_treated_as_empty")

        duplicate_requests: List[Dict[str, Any]] = []
        suspected_duplicates: List[Dict[str, Any]] = []
        duplicate_victim_reports: List[Dict[str, Any]] = []
        negated_mentions: List[Dict[str, Any]] = []
        water_rescue_indicators: List[Dict[str, Any]] = []
        requirement_extractions: List[Dict[str, Any]] = []
        unquantified_requirements: List[Dict[str, Any]] = []

        is_mock = metadata.get("is_mock") is True
        data_source = _clean_str(metadata.get("source")) or "supplied_payload"
        mock_warning = (
            "Input metadata marks this payload as mock/sample data; it must not be presented as live AEGIS information."
            if is_mock
            else ""
        )

        # 1. Requests
        requests = self._normalize_resource_requests(
            datasets["resource_requests"], issues, duplicate_requests, suspected_duplicates, now
        )
        # 2. Victim reports
        victim_reports = self._process_victim_reports(
            datasets["victim_reports"],
            issues,
            duplicate_victim_reports,
            negated_mentions,
            water_rescue_indicators,
            requirement_extractions,
            unquantified_requirements,
        )
        for req in requests:
            requirement_extractions.append({
                "source_ref": req["request_id"] or req["row_ref"],
                "source": "resource_request",
                "incident_id": req["incident_id"],
                "location": req["location_name"],
                "urgency": req["urgency"],
                "affected_population": None,
                "category": req["category"],
                "quantity": req["quantity_requested"],
                "unit": "units",
                "quantity_known": req["quantity_known"],
                "quantity_estimated": False,
                "quantity_ambiguous_text": None,
                "ambiguous_category": False,
                "quantity_issue": None if req["quantity_known"] else "quantity_not_stated_or_invalid",
                "evidence": f"resource_request:{req['request_id'] or req['row_ref']}",
                "basis": "reported",
                "category_basis": "structured_category",
            })
            if not req["quantity_known"]:
                unquantified_requirements.append({
                    "source_ref": req["request_id"] or req["row_ref"],
                    "source": "resource_request",
                    "incident_id": req["incident_id"],
                    "location": req["location_name"],
                    "category": req["category"],
                    "urgency": req["urgency"],
                    "ambiguous_text": None,
                    "issue": "quantity_missing_or_invalid",
                    "evidence": f"resource_request:{req['request_id'] or req['row_ref']}",
                })
        # 3. Inventory
        inventory = self._process_inventory(datasets["inventory"], issues, now)
        # 4. Distributions
        distributions = self._normalize_distributions(datasets["distributions"], issues, duplicate_requests)
        # 5. Deliveries & assignments
        delivery_data = self._normalize_deliveries(datasets["deliveries"], datasets["assignments"], issues, now)
        # 6. Cross-department
        cross_department = self._normalize_cross_department(datasets["cross_department_requests"], issues)

        # 7. Demand aggregation
        demand_by_cat: Dict[str, float] = defaultdict(float)
        demand_basis: Dict[str, Dict[str, float]] = defaultdict(lambda: {"reported": 0.0, "estimated": 0.0})
        locations: Dict[str, Dict[str, Any]] = {}
        incident_map: Dict[str, Dict[str, Any]] = {}
        pending_requests: List[Dict[str, Any]] = []

        def _location_entry(name: str, lat: Optional[float], lon: Optional[float]) -> Dict[str, Any]:
            key = " ".join(name.split()).strip().lower() or "unspecified location"
            entry = locations.get(key)
            if entry is None:
                entry = {
                    "location": " ".join(name.split()).strip() or "Unspecified Location",
                    "latitude": lat,
                    "longitude": lon,
                    "max_urgency": "Low",
                    "categories": defaultdict(float),
                    "categories_by_basis": defaultdict(lambda: {"reported": 0.0, "estimated": 0.0}),
                    "request_ids": [],
                    "incident_ids": [],
                    "affected_population_max": None,
                    "unquantified_count": 0,
                }
                locations[key] = entry
            if entry["latitude"] is None and lat is not None:
                entry["latitude"] = lat
            if entry["longitude"] is None and lon is not None:
                entry["longitude"] = lon
            return entry

        def _add_known_demand(
            location: str,
            lat: Optional[float],
            lon: Optional[float],
            category: str,
            qty: float,
            urgency: str,
            source_ref: str,
            basis: str,
            incident_id: Optional[str],
            population: Optional[int],
        ) -> None:
            demand_by_cat[category] += qty
            demand_basis[category][basis if basis in ("reported", "estimated") else "reported"] += qty
            entry = _location_entry(location, lat, lon)
            entry["categories"][category] += qty
            entry["categories_by_basis"][category][basis if basis in ("reported", "estimated") else "reported"] += qty
            if URGENCY_SCORE.get(urgency, 2) > URGENCY_SCORE.get(entry["max_urgency"], 1):
                entry["max_urgency"] = urgency
            if source_ref and source_ref not in entry["request_ids"]:
                entry["request_ids"].append(source_ref)
            if incident_id and incident_id not in entry["incident_ids"]:
                entry["incident_ids"].append(incident_id)
            if population is not None:
                if entry["affected_population_max"] is None or population > entry["affected_population_max"]:
                    entry["affected_population_max"] = population
            if incident_id:
                inc = incident_map.setdefault(
                    incident_id,
                    {
                        "incident_id": incident_id,
                        "locations": [],
                        "max_urgency": "Low",
                        "categories": defaultdict(float),
                        "source_refs": [],
                        "affected_population_max": None,
                        "rescue_indicator_count": 0,
                    },
                )
                if location not in inc["locations"]:
                    inc["locations"].append(location)
                if URGENCY_SCORE.get(urgency, 2) > URGENCY_SCORE.get(inc["max_urgency"], 1):
                    inc["max_urgency"] = urgency
                inc["categories"][category] += qty
                if source_ref and source_ref not in inc["source_refs"]:
                    inc["source_refs"].append(source_ref)
                if population is not None and (
                    inc["affected_population_max"] is None or population > inc["affected_population_max"]
                ):
                    inc["affected_population_max"] = population

        for req in requests:
            status_key = req["status_key"]
            if status_key in _PENDING_REQUEST_STATUSES:
                pending_requests.append({
                    "request_id": req["request_id"],
                    "category": req["category"],
                    "quantity_requested": req["quantity_requested"],
                    "quantity_known": req["quantity_known"],
                    "urgency": req["urgency"],
                    "location_name": req["location_name"],
                    "status": req["status"],
                    "basis": "reported",
                })
            if req["quantity_known"]:
                _add_known_demand(
                    req["location_name"],
                    req["latitude"],
                    req["longitude"],
                    req["category"],
                    float(req["quantity_requested"]),
                    req["urgency"],
                    req["request_id"] or req["row_ref"],
                    "reported",
                    req["incident_id"],
                    None,
                )
            else:
                entry = _location_entry(req["location_name"], req["latitude"], req["longitude"])
                entry["unquantified_count"] += 1
                if URGENCY_SCORE.get(req["urgency"], 2) > URGENCY_SCORE.get(entry["max_urgency"], 1):
                    entry["max_urgency"] = req["urgency"]
                if req["incident_id"]:
                    inc = incident_map.setdefault(
                        req["incident_id"],
                        {
                            "incident_id": req["incident_id"],
                            "locations": [],
                            "max_urgency": "Low",
                            "categories": defaultdict(float),
                            "source_refs": [],
                            "affected_population_max": None,
                            "rescue_indicator_count": 0,
                        },
                    )
                    if req["location_name"] not in inc["locations"]:
                        inc["locations"].append(req["location_name"])
                    if req["urgency"] and URGENCY_SCORE.get(req["urgency"], 2) > URGENCY_SCORE.get(inc["max_urgency"], 1):
                        inc["max_urgency"] = req["urgency"]

        for report in victim_reports:
            source_ref = report["report_ref"]
            report_items = report["items"]
            for item in report_items:
                category = item["category"]
                if item["quantity_known"]:
                    _add_known_demand(
                        report["location"],
                        report["latitude"],
                        report["longitude"],
                        category,
                        float(item["quantity"]),
                        report["severity"],
                        source_ref,
                        item["basis"],
                        report["incident_id"],
                        report["affected_population"],
                    )
                else:
                    entry = _location_entry(report["location"], report["latitude"], report["longitude"])
                    entry["unquantified_count"] += 1
                    if URGENCY_SCORE.get(report["severity"], 2) > URGENCY_SCORE.get(entry["max_urgency"], 1):
                        entry["max_urgency"] = report["severity"]
                    if source_ref not in entry["request_ids"]:
                        entry["request_ids"].append(source_ref)
                    if report["incident_id"] and report["incident_id"] not in entry["incident_ids"]:
                        entry["incident_ids"].append(report["incident_id"])
                    if report["affected_population"] is not None and (
                        entry["affected_population_max"] is None
                        or report["affected_population"] > entry["affected_population_max"]
                    ):
                        entry["affected_population_max"] = report["affected_population"]
                    if report["incident_id"]:
                        inc = incident_map.setdefault(
                            report["incident_id"],
                            {
                                "incident_id": report["incident_id"],
                                "locations": [],
                                "max_urgency": "Low",
                                "categories": defaultdict(float),
                                "source_refs": [],
                                "affected_population_max": None,
                                "rescue_indicator_count": 0,
                            },
                        )
                        if report["location"] not in inc["locations"]:
                            inc["locations"].append(report["location"])
                        if URGENCY_SCORE.get(report["severity"], 2) > URGENCY_SCORE.get(inc["max_urgency"], 1):
                            inc["max_urgency"] = report["severity"]
                        if source_ref not in inc["source_refs"]:
                            inc["source_refs"].append(source_ref)
                        if report["affected_population"] is not None and (
                            inc["affected_population_max"] is None
                            or report["affected_population"] > inc["affected_population_max"]
                        ):
                            inc["affected_population_max"] = report["affected_population"]
            if report["incident_id"] and report["rescue_indicator_count"]:
                inc = incident_map.get(report["incident_id"])
                if inc is not None:
                    inc["rescue_indicator_count"] += report["rescue_indicator_count"]

        # 8. Location summaries + high-demand flags
        loc_list: List[Dict[str, Any]] = []
        for entry in locations.values():
            cats = {k: round(v, 2) for k, v in sorted(entry["categories"].items())}
            basis_cats = {
                k: {b: round(v, 2) for b, v in vals.items()}
                for k, vals in sorted(entry["categories_by_basis"].items())
            }
            total_q = round(sum(cats.values()), 2)
            delivered_for_loc = distributions["delivered_by_location"].get(
                " ".join(entry["location"].split()).strip().lower(), {}
            )
            delivered_cats = {k: round(v, 2) for k, v in sorted(delivered_for_loc.items())}
            total_delivered = round(sum(delivered_cats.values()), 2)
            outstanding_total = max(round(total_q - total_delivered, 2), 0.0)
            loc_obj = {
                "location": entry["location"],
                "latitude": entry["latitude"],
                "longitude": entry["longitude"],
                "max_urgency": entry["max_urgency"],
                "total_requested": total_q,
                "categories": cats,
                "categories_by_basis": basis_cats,
                "request_ids": entry["request_ids"],
                "incident_ids": entry["incident_ids"],
                "affected_population_max": entry["affected_population_max"],
                "unquantified_requirement_count": entry["unquantified_count"],
                "delivered_reported": delivered_cats,
                "outstanding_after_reported_deliveries": outstanding_total,
                "delivery_data_basis": "delivered quantities linked by location from distributions"
                if distributions["records"]
                else "no distribution records supplied; outstanding equals reported demand",
                "high_demand": False,
                "high_demand_reasons": [],
            }
            loc_list.append(loc_obj)
        loc_list.sort(key=lambda x: (-URGENCY_SCORE.get(x["max_urgency"], 1), -x["total_requested"], x["location"]))

        demanding_locs = [loc for loc in loc_list if loc["total_requested"] > 0]
        high_demand_flags: List[Dict[str, Any]] = []
        absolute_threshold = self.settings.high_demand_absolute_threshold
        if demanding_locs:
            totals = [loc["total_requested"] for loc in demanding_locs]
            median_total = statistics.median(totals)
            for loc in demanding_locs:
                reasons = []
                if absolute_threshold > 0 and loc["total_requested"] >= absolute_threshold:
                    reasons.append(
                        f"total_requested {loc['total_requested']} >= absolute threshold {absolute_threshold}"
                    )
                if (
                    len(demanding_locs) >= self.settings.high_demand_min_locations
                    and median_total > 0
                    and loc["total_requested"] >= self.settings.high_demand_multiplier * median_total
                ):
                    reasons.append(
                        f"total_requested {loc['total_requested']} >= {self.settings.high_demand_multiplier}x median "
                        f"location demand {median_total}"
                    )
                if reasons:
                    loc["high_demand"] = True
                    loc["high_demand_reasons"] = reasons
                    high_demand_flags.append({
                        "location": loc["location"],
                        "total_requested": loc["total_requested"],
                        "max_urgency": loc["max_urgency"],
                        "reasons": reasons,
                        "median_location_demand": median_total,
                        "demanding_locations_count": len(demanding_locs),
                    })

        # 9. Resource vs stock summary
        usable_by_cat = inventory["usable_by_cat"]
        fresh_by_cat = inventory["fresh_by_cat"]
        verified_by_cat = inventory["verified_by_cat"]
        unverified_by_cat = inventory["unverified_by_cat"]
        allocated_by_cat = distributions["allocated"]
        dispatched_by_cat = distributions["dispatched"]
        delivered_by_cat = distributions["delivered"]
        inventory_records_present = bool(inventory["usable_items"]) or bool(inventory["unavailable_items"])
        unquant_by_cat: Dict[str, int] = defaultdict(int)
        for item in unquantified_requirements:
            unquant_by_cat[item["category"]] += 1

        all_cats = sorted(set(demand_by_cat.keys()) | set(usable_by_cat.keys()) | set(distributed_cats_headroom(distributions)))
        resource_summary: List[Dict[str, Any]] = []
        shortages_and_surplus: List[Dict[str, Any]] = []
        for cat in all_cats:
            requested_q = round(demand_by_cat.get(cat, 0.0), 2)
            avail_q = round(usable_by_cat.get(cat, 0.0), 2)
            fresh_q = round(fresh_by_cat.get(cat, 0.0), 2)
            verified_q = round(verified_by_cat.get(cat, 0.0), 2)
            unverified_q = round(unverified_by_cat.get(cat, 0.0), 2)
            alloc_q = round(allocated_by_cat.get(cat, 0.0), 2)
            disp_q = round(dispatched_by_cat.get(cat, 0.0), 2)
            deliv_q = round(delivered_by_cat.get(cat, 0.0), 2)
            gap = round(avail_q - requested_q, 2)
            if gap < 0:
                status = "SHORTAGE"
            elif gap == 0:
                status = "BALANCED"
            else:
                status = "SURPLUS"
            basis_breakdown = demand_basis.get(cat, {"reported": 0.0, "estimated": 0.0})
            resource_summary.append({
                "category": cat,
                "requested": requested_q,
                "reported_requested": round(basis_breakdown.get("reported", 0.0), 2),
                "estimated_requested": round(basis_breakdown.get("estimated", 0.0), 2),
                "unquantified_requirement_count": unquant_by_cat.get(cat, 0),
                "available_usable": avail_q,
                "available_fresh": fresh_q,
                "available_verified": verified_q,
                "available_reported_unverified": unverified_q,
                "allocated": alloc_q,
                "dispatched": disp_q,
                "delivered": deliv_q,
                "net_gap": gap,
                "status": status,
                "shortage_quantity": round(abs(gap), 2) if gap < 0 else 0.0,
                "surplus_quantity": gap if gap > 0 else 0.0,
                "inventory_data_available": inventory_records_present,
                "availability_basis": "reported stock; not physically confirmed unless availability_status=verified",
            })
            shortages_and_surplus.append({
                "category": cat,
                "gap": gap,
                "status": status,
                "requested": requested_q,
                "available_usable": avail_q,
                "shortage_quantity": round(abs(gap), 2) if gap < 0 else 0.0,
                "surplus_quantity": gap if gap > 0 else 0.0,
                "availability_basis": "reported stock; not physically confirmed unless verified",
            })

        # 10. High priority unmet locations
        high_priority_unmet = [
            loc
            for loc in loc_list
            if loc["max_urgency"] in ("Critical", "High")
            and (loc["outstanding_after_reported_deliveries"] > 0 or loc["unquantified_requirement_count"] > 0)
        ]

        # 11. Suggested allocations (shared stock ledger)
        escalation_note = "Escalate to procurement / NGO coordination as an officer decision."
        remaining_ledger = dict(inventory["remaining_stock"])
        suggested_allocations, suggested_by_org, suggested_by_item = self._build_allocations(
            loc_list, inventory["usable_items"], remaining_ledger, escalation_note
        )

        # Annotate organisation summary with suggestion exposure/remaining stock
        for org_entry in inventory["organisation_summary"]:
            org = org_entry["organisation"]
            org_items = [i for i in inventory["usable_items"] if (i.get("organisation") or "Unspecified organisation") == org]
            org_entry["suggested_units_from_org"] = round(suggested_by_org.get(org, 0.0), 2)
            org_entry["remaining_reported_stock_after_suggestions"] = round(
                sum(remaining_ledger.get(i["item_id"], 0.0) for i in org_items), 2
            )

        # 12. Outstanding requirements summary
        outstanding_by_cat: List[Dict[str, Any]] = []
        for cat in sorted(set(demand_by_cat.keys()) | set(delivered_by_cat.keys())):
            requested_q = round(demand_by_cat.get(cat, 0.0), 2)
            delivered_q = round(delivered_by_cat.get(cat, 0.0), 2)
            outstanding_q = max(round(requested_q - delivered_q, 2), 0.0)
            outstanding_by_cat.append({
                "category": cat,
                "requested": requested_q,
                "unquantified_requirement_count": unquant_by_cat.get(cat, 0),
                "delivered_reported": delivered_q,
                "outstanding": outstanding_q,
                "basis": "reported demand minus reported delivered quantities from distributions",
            })
        outstanding_requirements = {
            "by_category": outstanding_by_cat,
            "high_priority_unmet_locations": [loc["location"] for loc in high_priority_unmet],
            "unacknowledged_assignments_count": len(delivery_data["unacknowledged"]),
            "incomplete_deliveries_count": delivery_data["summary"]["incomplete"],
            "delayed_or_blocked_deliveries_count": delivery_data["summary"]["delayed"] + delivery_data["summary"]["blocked"],
            "note": (
                "Outstanding = quantified reported demand minus quantities reported as delivered in distribution records. "
                "Delivery records without quantities/categories cannot be subtracted and are flagged."
            ),
        }

        # 13. Supply gaps and dependencies
        shortage_entries = [s for s in shortages_and_surplus if s["status"] == "SHORTAGE"]
        supply_gaps = [
            {
                "category": s["category"],
                "requested": s["requested"],
                "available_usable_reported": s["available_usable"],
                "gap": s["shortage_quantity"],
                "affected_locations": [
                    loc["location"] for loc in loc_list if loc["categories"].get(s["category"], 0) > 0
                ],
                "suggested_next_step": "Officer review: escalate to procurement / NGO coordination or re-confirm stale/unverified stock.",
                "autonomous_action_taken": False,
            }
            for s in shortage_entries
        ]
        single_source = []
        for cat in sorted(usable_by_cat.keys()):
            cat_items = [i for i in inventory["usable_items"] if i["category"] == cat]
            orgs = {i.get("organisation") or "Unspecified organisation" for i in cat_items}
            if len(cat_items) > 0 and len(orgs) == 1:
                org = next(iter(orgs))
                single_source.append({
                    "category": cat,
                    "organisation": org,
                    "usable_quantity": round(usable_by_cat[cat], 2),
                    "note": f"All reported usable stock for '{cat}' comes from a single organisation; supply dependency risk.",
                })
        dependencies = {
            "cross_department_requirements_count": len(cross_department),
            "cross_department_requirements": cross_department,
            "single_source_categories": single_source,
            "shared_stock_categories": [
                s["category"] for s in shortage_entries
            ],
            "water_rescue_referral_count": len(water_rescue_indicators),
            "note": "Dependencies are informational for officer coordination; the module performs no referrals or allocations.",
        }
        supply_gaps_and_dependencies = {"supply_gaps": supply_gaps, "dependencies": dependencies}

        # 14. Data gaps
        data_gaps: List[Dict[str, Any]] = []
        if not victim_reports and not requests:
            data_gaps.append({
                "code": "demand_data_missing",
                "severity": "warning",
                "message": "No resource requests or victim reports were supplied; demand is unknown (not zero).",
            })
        if not inventory_records_present:
            data_gaps.append({
                "code": "inventory_missing",
                "severity": "warning",
                "message": "No inventory records were supplied; stock availability is unknown (not confirmed zero).",
            })
        elif inventory["verification_summary"]["verified_usable_items"] == 0 and inventory["usable_items"]:
            data_gaps.append({
                "code": "inventory_unverified",
                "severity": "info",
                "message": "No inventory record is marked verified; all reported stock is unverified and requires confirmation.",
            })
        if inventory["stale_warnings"]:
            data_gaps.append({
                "code": "stale_inventory_records",
                "severity": "warning",
                "message": f"{len(inventory['stale_warnings'])} inventory record(s) are stale or missing last_updated and need re-confirmation.",
            })
        if not datasets["deliveries"] and not datasets["assignments"] and not datasets["distributions"]:
            data_gaps.append({
                "code": "delivery_data_missing",
                "severity": "warning",
                "message": "No delivery, assignment or distribution records were supplied; delivery progress is unknown (not zero).",
            })
        elif delivery_data["summary"]["deliveries_missing_quantity"]:
            data_gaps.append({
                "code": "deliveries_missing_quantity",
                "severity": "info",
                "message": f"{delivery_data['summary']['deliveries_missing_quantity']} delivery record(s) have no quantity; they cannot be subtracted from outstanding demand.",
            })
        if unquantified_requirements:
            data_gaps.append({
                "code": "unquantified_requirements",
                "severity": "info",
                "message": f"{len(unquantified_requirements)} requirement(s) had no usable quantity and are excluded from demand totals.",
            })
        if water_rescue_indicators:
            data_gaps.append({
                "code": "water_rescue_referral",
                "severity": "info",
                "message": f"{len(water_rescue_indicators)} water-rescue indicator(s) detected and reported separately; they are not drinking water demand.",
            })
        if cross_department:
            data_gaps.append({
                "code": "cross_department_requirements_separate",
                "severity": "info",
                "message": f"{len(cross_department)} cross-department requirement(s) listed separately and not included in Food & Resources demand totals.",
            })
        if is_mock:
            data_gaps.append({"code": "mock_data", "severity": "warning", "message": mock_warning})
        # 15. Data status
        usable_records = (
            len(requests)
            + len(victim_reports)
            + len(inventory["usable_items"])
            + len(inventory["unavailable_items"])
            + len(distributions["records"])
            + delivery_data["summary"]["total_deliveries"]
            + delivery_data["summary"]["total_assignments"]
            + len(cross_department)
        )
        if usable_records == 0:
            data_status = "no_data"
        elif issues:
            data_status = "partial"
        else:
            data_status = "ok"

        # 16. Situation report
        shortage_cat_names = [s["category"] for s in shortages_and_surplus if s["status"] == "SHORTAGE"]
        surplus_cat_names = [s["category"] for s in shortages_and_surplus if s["status"] == "SURPLUS"]
        facts = {
            "data_status": data_status,
            "is_mock": is_mock,
            "demand_by_category_reported": {k: round(v, 2) for k, v in sorted(demand_by_cat.items())},
            "unquantified_requirements": len(unquantified_requirements),
            "shortage_categories": shortage_cat_names,
            "surplus_categories": surplus_cat_names,
            "shortage_quantities": {s["category"]: s["shortage_quantity"] for s in shortages_and_surplus if s["status"] == "SHORTAGE"},
            "high_demand_locations": [f["location"] for f in high_demand_flags],
            "high_priority_unmet_locations": [loc["location"] for loc in high_priority_unmet],
            "deliveries": {
                "total": delivery_data["summary"]["total_deliveries"],
                "by_stage": delivery_data["summary"]["by_stage"],
                "delayed": delivery_data["summary"]["delayed"],
                "blocked": delivery_data["summary"]["blocked"],
                "incomplete": delivery_data["summary"]["incomplete"],
                "cancelled": delivery_data["summary"]["cancelled"],
                "unacknowledged_assignments": len(delivery_data["unacknowledged"]),
            },
            "inventory": {
                "usable_reported_units_total": inventory["verification_summary"]["usable_quantity_total"],
                "verified_units_total": inventory["verification_summary"]["verified_usable_quantity_total"],
                "reported_unverified_units_total": inventory["verification_summary"]["reported_unverified_usable_quantity_total"],
                "stale_records": len(inventory["stale_warnings"]),
                "expired_items_excluded": inventory["verification_summary"]["expired_items_excluded"],
            },
            "water_rescue_indicators": len(water_rescue_indicators),
            "cross_department_requirements": len(cross_department),
            "locations_with_recorded_data": len(loc_list),
            "locations_with_quantified_demand": len(demanding_locs),
        }
        if data_status == "no_data":
            deterministic_sitrep = (
                "No usable AEGIS Food & Resources data was supplied, so no demand, stock, shortage or delivery "
                "figures have been inferred. Supply unknown data to the AEGIS backend or include it in the request. "
                "All decisions require authorised Food & Resources officer review."
            )
            sitrep_source = "deterministic_no_data"
        else:
            demand_text = (
                ", ".join(f"{k}={v}" for k, v in sorted((k, round(v, 2)) for k, v in demand_by_cat.items()))
                or "none quantified"
            )
            parts = [
                f"Food & Resources situation ({data_status}): quantified reported demand by category: {demand_text}.",
            ]
            if unquantified_requirements:
                parts.append(f"{len(unquantified_requirements)} requirement(s) have no stated quantity.")
            parts.append(
                f"Shortages: {', '.join(shortage_cat_names) if shortage_cat_names else 'none identified'}; "
                f"surplus: {', '.join(surplus_cat_names) if surplus_cat_names else 'none'}."
            )
            if high_demand_flags:
                parts.append(f"High-demand locations: {', '.join(f['location'] for f in high_demand_flags)}.")
            parts.append(
                f"Deliveries reported: {delivery_data['summary']['by_stage']['delivered']} delivered, "
                f"{delivery_data['summary']['by_stage']['partially_delivered']} partially delivered, "
                f"{delivery_data['summary']['delayed']} delayed, {delivery_data['summary']['blocked']} blocked, "
                f"{delivery_data['summary']['incomplete']} incomplete, {len(delivery_data['unacknowledged'])} unacknowledged assignment(s)."
            )
            parts.append(
                f"Inventory: {inventory['verification_summary']['usable_quantity_total']} reported usable units "
                f"({inventory['verification_summary']['verified_usable_quantity_total']} verified; "
                f"{inventory['verification_summary']['reported_unverified_usable_quantity_total']} unverified), "
                f"{len(inventory['stale_warnings'])} stale record(s), "
                f"{inventory['verification_summary']['expired_items_excluded']} expired item(s) excluded."
            )
            if water_rescue_indicators:
                parts.append(
                    f"{len(water_rescue_indicators)} water-rescue indicator(s) referred to Rescue (not counted as drinking water demand)."
                )
            parts.append(
                "Reported figures are unverified unless marked verified; suggested allocations require authorised "
                "Food & Resources officer approval. Nothing has been approved, dispatched or allocated by AI."
            )
            deterministic_sitrep = " ".join(parts)
            sitrep_source = "deterministic"

        sitrep = deterministic_sitrep
        sitrep_fallback_reason = ""
        if self.settings.use_bedrock and data_status != "no_data" and not is_mock:
            llm_sitrep, fallback_reason = self._call_bedrock_sitrep(facts)
            if llm_sitrep:
                sitrep = llm_sitrep
                sitrep_source = "bedrock"
            elif fallback_reason:
                sitrep_fallback_reason = fallback_reason
                sitrep_source = "deterministic_fallback"

        # 17. Build output
        output = AnalysisOutput(
            generated_at=now.isoformat(),
            stale_inventory_hours_threshold=self.stale_hours,
            expiry_warning_days=self.expiry_warning_days,
            total_reported_demand={k: round(v, 2) for k, v in sorted(demand_by_cat.items())},
            resource_demand_summary=resource_summary,
            location_demand_summary=loc_list,
            available_inventory=inventory["usable_items"],
            shortages_and_surplus=shortages_and_surplus,
            high_priority_unmet=high_priority_unmet,
            suggested_allocations=suggested_allocations,
            pending_distribution_requests=pending_requests,
            dispatch_vs_delivery_status=delivery_data["status_counts"],
            delayed_or_incomplete_deliveries=delivery_data["delayed_or_incomplete"],
            expiry_warnings=inventory["expiry_warnings"],
            stale_inventory_warnings=inventory["stale_warnings"],
            cross_department_requirements=cross_department,
            situation_report=sitrep,
            is_mock_ai=is_mock,
            disclaimer=DISCLAIMER,
            schema_version=SCHEMA_VERSION,
            data_status=data_status,
            data_source=data_source,
            sitrep_source=sitrep_source,
            total_reported_demand_by_basis={
                k: {b: round(v, 2) for b, v in vals.items()} for k, vals in sorted(demand_basis.items())
            },
            incident_demand_summary=[
                {
                    "incident_id": inc["incident_id"],
                    "locations": inc["locations"],
                    "max_urgency": inc["max_urgency"],
                    "categories": {k: round(v, 2) for k, v in sorted(inc["categories"].items())},
                    "source_refs": inc["source_refs"],
                    "affected_population_max": inc["affected_population_max"],
                    "water_rescue_indicator_count": inc["rescue_indicator_count"],
                }
                for inc in sorted(incident_map.values(), key=lambda x: x["incident_id"])
            ],
            requirement_extractions=requirement_extractions,
            unquantified_requirements=unquantified_requirements,
            negated_mentions=negated_mentions,
            water_rescue_indicators=water_rescue_indicators,
            duplicate_requests=duplicate_requests,
            suspected_duplicate_requests=suspected_duplicates,
            duplicate_victim_reports=duplicate_victim_reports,
            input_issues=issues,
            data_gaps=data_gaps,
            ignored_input_fields=ignored_fields,
            high_demand_location_flags=high_demand_flags,
            unavailable_inventory_items=inventory["unavailable_items"],
            inventory_verification_summary=inventory["verification_summary"],
            organisation_summary=inventory["organisation_summary"],
            supply_gaps_and_dependencies=supply_gaps_and_dependencies,
            outstanding_requirements=outstanding_requirements,
            unacknowledged_assignments=delivery_data["unacknowledged"],
            delivery_status_summary=delivery_data["summary"],
            cancelled_deliveries=delivery_data["cancelled"],
            processing_summary={
                "raw_counts": raw_counts,
                "raw_records_total": total_raw_records,
                "usable_records": usable_records,
                "valid_resource_requests": len(requests),
                "valid_victim_reports": len(victim_reports),
                "inventory_usable_items": len(inventory["usable_items"]),
                "inventory_unavailable_items": len(inventory["unavailable_items"]),
                "distributions_valid": len(distributions["records"]),
                "deliveries_total": delivery_data["summary"]["total_deliveries"],
                "assignments_total": delivery_data["summary"]["total_assignments"],
                "duplicate_requests_excluded": len(duplicate_requests) + len(suspected_duplicates),
                "duplicate_victim_reports_excluded": len(duplicate_victim_reports),
                "input_issues_count": len(issues),
            },
            mock_data_warning=mock_warning,
            sitrep_fallback_reason=sitrep_fallback_reason,
            situation_report_facts=facts,
        )
        if not redact_sensitive:
            return output
        redacted = self._apply_sensitivity_redaction(output.to_dict())
        return AnalysisOutput(**redacted)

    def analyze_output(self, payload: Any, *, redact_sensitive: bool = False) -> Dict[str, Any]:
        return self.analyze(payload, redact_sensitive=redact_sensitive).to_dict()

    def _apply_sensitivity_redaction(self, result: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(result)
        result["sensitivity_redacted"] = True
        redacted_inventory = []
        for item in result.get("available_inventory", []):
            item = dict(item)
            item["item_id"] = "REDACTED"
            item["warehouse_name"] = None
            item["organisation"] = None
            item["resource_centre"] = None
            item["latitude"] = None
            item["longitude"] = None
            redacted_inventory.append(item)
        result["available_inventory"] = redacted_inventory
        for item in result.get("unavailable_inventory_items", []):
            item["item_id"] = "REDACTED"
            item["warehouse_name"] = None
            item["organisation"] = None
        for warning in result.get("expiry_warnings", []):
            warning["item_id"] = "REDACTED"
            warning["warehouse"] = None
        for warning in result.get("stale_inventory_warnings", []):
            warning["item_id"] = "REDACTED"
            warning["warehouse"] = None
            warning["organisation"] = None
        for alloc in result.get("suggested_allocations", []):
            alloc["source_warehouse"] = None
            alloc["source_organisation"] = None
            alloc["source_item_id"] = None
        for entry in result.get("unacknowledged_assignments", []):
            entry["assigned_to"] = None
        for entry in result.get("delayed_or_incomplete_deliveries", []):
            entry["assigned_to"] = None
        for entry in result.get("cancelled_deliveries", []):
            entry["assigned_to"] = None
        result["organisation_summary"] = []
        result["supply_gaps_and_dependencies"]["dependencies"]["single_source_categories"] = []
        # Remove organisation names from cross-department / facts if any captured? Those are department names, not org.
        return result


def distributed_cats_headroom(distributions: Dict[str, Any]) -> set:
    """Return categories present in any distribution quantity map."""
    cats = set()
    for key in ("allocated", "dispatched", "delivered"):
        cats |= set(distributions[key].keys())
    return cats
