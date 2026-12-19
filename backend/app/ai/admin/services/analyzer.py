"""Consolidation, monitoring and decision-support engine for AEGIS Administration AI.

This module preserves the original response fields while fixing the audit
findings: negation-aware classification, duplicate/conflict detection,
validation errors, stale/missing data handling, configurable evidence-based
priority scoring, verification provenance, satellite estimate labelling and
PII redaction.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.ai.admin.config import Settings
from app.ai.admin.exceptions import ValidationError
from app.ai.admin.models.contracts import (
    DEPARTMENTS,
    DISCLAIMER,
    SCHEMA_VERSION,
    VERIFICATION_LEVELS,
    AdminIntelligenceOutput,
)
from app.ai.admin.services.privacy import redact_value, scrub_text
from app.ai.admin.services.text_analysis import (
    HIGH_RISK_HAZARDS,
    SEVERITY_ORDER,
    description_tokens,
    extract_priority_evidence,
    normalize_department,
    normalize_hazard,
    normalize_location,
    normalize_severity,
    suggest_departments_with_reasons,
    text_similarity,
    title_severity,
)

logger = logging.getLogger("aegis.admin_ai.analyzer")

LIST_KEYS = ("incidents", "sos_reports", "satellite_intelligence", "tasks")
DICT_KEYS = ("department_ai_outputs", "admin_records")
ADMIN_RECORD_LIST_FIELDS = (
    "pending_acknowledgements",
    "overdue_tasks",
    "unresolved_cross_department_requests",
    "conflicts",
)
KNOWN_TOP_LEVEL_KEYS = set(LIST_KEYS) | set(DICT_KEYS) | {"metadata"}

VERIFICATION_ALIASES = {
    "reported": "reported",
    "reported_information": "reported",
    "citizen_report": "reported",
    "reported_by_citizen": "reported",
    "ai_detected": "ai_detected",
    "ai_generated": "ai_detected",
    "ai_generated_observation": "ai_detected",
    "satellite_estimated": "satellite_estimated",
    "satellite_estimate": "satellite_estimated",
    "satellite": "satellite_estimated",
    "officially_confirmed": "officially_confirmed",
    "officially_verified": "officially_confirmed",
    "confirmed": "officially_confirmed",
    "verified": "officially_confirmed",
    "field_verified": "field_verified",
    "field_verification": "field_verified",
    "ground_verified": "field_verified",
}

VERIFICATION_RANK = {
    "satellite_estimated": 0,
    "ai_detected": 1,
    "reported": 2,
    "officially_confirmed": 3,
    "field_verified": 4,
}

COORDINATION_PAIRS = (
    (frozenset(("rescue", "medical")), "Extraction or evacuation and medical handoff coordination"),
    (frozenset(("rescue", "security")), "Evacuation route and crowd or traffic control coordination"),
    (frozenset(("food_resources", "security")), "Secure relief distribution coordination"),
    (frozenset(("food_resources", "medical")), "Shelter and medical supply coordination"),
    (frozenset(("medical", "security")), "Safe patient movement and access control coordination"),
)

TASK_STATUS_MAP = {
    "assigned": "assigned",
    "pending": "assigned",
    "acknowledged": "acknowledged",
    "ack": "acknowledged",
    "in_progress": "in_progress",
    "in-progress": "in_progress",
    "inprogress": "in_progress",
    "blocked": "blocked",
    "completed": "completed",
    "complete": "completed",
    "done": "completed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}

REQUIRED_INCIDENT_FIELDS = (
    "incident_id",
    "description",
    "hazard_type",
    "severity",
    "address",
    "timestamp",
)

RESOLVED_STATUSES = {"resolved", "closed", "cancelled", "canceled", "completed"}


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def validate_snapshot_payload(payload: Any) -> None:
    """Validate the administrative snapshot schema; raise ValidationError (422)."""
    if not isinstance(payload, dict):
        raise ValidationError(
            "Request payload must be a JSON object",
            details=[{"field": "$", "issue": "must be an object"}],
        )

    errors: List[Dict[str, Any]] = []

    for key in LIST_KEYS:
        if key not in payload or payload[key] is None:
            continue
        value = payload[key]
        if not isinstance(value, list):
            errors.append({"field": key, "issue": "must be an array of objects"})
            continue
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                errors.append({"field": f"{key}[{index}]", "issue": "must be an object"})
                if len(errors) >= 50:
                    break

    for key in DICT_KEYS:
        if key not in payload or payload[key] is None:
            continue
        value = payload[key]
        if not isinstance(value, dict):
            errors.append({"field": key, "issue": "must be an object"})
            continue
        if key == "department_ai_outputs":
            for dept, module in value.items():
                if module is not None and not isinstance(module, dict):
                    errors.append(
                        {"field": f"department_ai_outputs.{dept}", "issue": "must be an object or null"}
                    )
        if key == "admin_records":
            for field in ADMIN_RECORD_LIST_FIELDS:
                if field not in value or value[field] is None:
                    continue
                entries = value[field]
                if not isinstance(entries, list):
                    errors.append({"field": f"admin_records.{field}", "issue": "must be an array of objects"})
                    continue
                for index, entry in enumerate(entries):
                    if not isinstance(entry, dict):
                        errors.append(
                            {"field": f"admin_records.{field}[{index}]", "issue": "must be an object"}
                        )

    if "metadata" in payload and payload["metadata"] is not None and not isinstance(payload["metadata"], dict):
        errors.append({"field": "metadata", "issue": "must be an object or null"})

    if errors:
        raise ValidationError("Invalid snapshot payload schema", details=errors)


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z") or raw.endswith("z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        return parsed.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        return None


def _safe_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalize_sources(value: Any) -> Tuple[List[str], bool]:
    """Return (sources, was_invalid_type)."""
    if value is None:
        return [], False
    if isinstance(value, str):
        stripped = value.strip()
        return ([stripped], False) if stripped else ([], False)
    if isinstance(value, (list, tuple)):
        out = sorted({item.strip() for item in value if isinstance(item, str) and item.strip()})
        invalid = any(not isinstance(item, str) for item in value)
        return out, invalid
    return [], True


def _incident_verification(record: Dict[str, Any]) -> Tuple[str, bool]:
    raw = (
        record.get("verification_status")
        or record.get("verification_level")
        or record.get("verification")
    )
    if isinstance(raw, str):
        mapped = VERIFICATION_ALIASES.get(raw.strip().lower().replace(" ", "_"))
        if mapped:
            return mapped, True
        if raw.strip():
            return "reported", False
    verified = record.get("verified")
    if isinstance(verified, bool):
        return ("officially_confirmed" if verified else "reported"), True
    if isinstance(verified, str):
        lowered = verified.strip().lower()
        if lowered in ("true", "yes", "1"):
            return "officially_confirmed", True
        if lowered in ("false", "no", "0"):
            return "reported", True
        return "reported", False
    if verified is None:
        return "reported", True
    return "reported", False


class AdministrationAIAnalyzer:
    def __init__(
        self,
        now_dt: Optional[datetime] = None,
        settings: Optional[Settings] = None,
        bedrock_client: Any = None,
    ):
        self.now_dt = now_dt or datetime.now(timezone.utc)
        if self.now_dt.tzinfo is None:
            self.now_dt = self.now_dt.replace(tzinfo=timezone.utc)
        self.settings = settings or Settings.from_env()
        self._bedrock_client = bedrock_client

    # -- timestamp helpers -------------------------------------------------
    def _now(self) -> datetime:
        return self.now_dt.astimezone(timezone.utc)

    def _age_minutes(self, when: datetime) -> float:
        return round((self._now() - when).total_seconds() / 60.0, 1)

    # -- incident processing ----------------------------------------------
    def _process_incidents(
        self,
        raw_incidents: List[Dict[str, Any]],
        gaps: List[Dict[str, Any]],
        incomplete: List[Dict[str, Any]],
        conflicts: List[Dict[str, Any]],
        duplicates: List[Dict[str, Any]],
        redact_pii: bool,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        grouped: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
        synthetic_flags: Dict[str, bool] = {}

        for index, record in enumerate(raw_incidents):
            raw_id = _safe_str(record.get("incident_id"))
            if raw_id:
                incident_id = raw_id
                synthetic_flags[incident_id] = False
            else:
                fingerprint = json.dumps(
                    {
                        "description": _safe_str(record.get("description")),
                        "hazard_type": _safe_str(record.get("hazard_type")),
                        "address": _safe_str(record.get("address")),
                        "timestamp": _safe_str(record.get("timestamp")),
                    },
                    sort_keys=True,
                )
                incident_id = "INC-AUTO-" + hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:8].upper()
                synthetic_flags.setdefault(incident_id, True)
            grouped.setdefault(incident_id, []).append((index, record))

        canonical_incidents: List[Dict[str, Any]] = []
        for incident_id, entries in grouped.items():
            reports = [record for _index, record in entries]
            missing_fields: List[str] = []
            invalid_fields: List[str] = []

            if synthetic_flags.get(incident_id, False):
                missing_fields.append("incident_id")

            descriptions = [_safe_str(r.get("description")) for r in reports]
            non_empty_descriptions = [d for d in descriptions if d]
            description = non_empty_descriptions[0] if non_empty_descriptions else ""
            if not description:
                missing_fields.append("description")

            hazards_raw = [_safe_str(r.get("hazard_type")) for r in reports]
            hazards_norm = [normalize_hazard(h) for h in hazards_raw]
            known_hazards = [h for h in hazards_norm if h]
            hazard_type = next((h for h in hazards_raw if h), "")
            if not known_hazards:
                missing_fields.append("hazard_type")
            if len(set(known_hazards)) > 1:
                conflicts.append(
                    {
                        "type": "hazard_conflict",
                        "incident_id": incident_id,
                        "field": "hazard_type",
                        "values": sorted(set(known_hazards)),
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "note": "Reports with the same incident_id disagree on hazard type; first value kept, review required.",
                    }
                )

            severity_levels: List[str] = []
            for report in reports:
                raw_severity = report.get("severity")
                level = normalize_severity(raw_severity)
                if raw_severity is None or (isinstance(raw_severity, str) and not raw_severity.strip()):
                    if "severity" not in missing_fields:
                        missing_fields.append("severity")
                elif level == "unknown":
                    if "severity" not in invalid_fields:
                        invalid_fields.append("severity")
                severity_levels.append(level)
            severity_level = max(severity_levels, key=lambda lv: SEVERITY_ORDER.get(lv, 0)) if severity_levels else "unknown"
            known_severities = {lv for lv in severity_levels if lv != "unknown"}
            if len(known_severities) > 1:
                conflicts.append(
                    {
                        "type": "severity_conflict",
                        "incident_id": incident_id,
                        "field": "severity",
                        "values": sorted(known_severities, key=lambda lv: SEVERITY_ORDER.get(lv, 0)),
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "note": "Reports with the same incident_id disagree on severity; highest reported severity used for prioritisation pending officer review.",
                    }
                )

            addresses_raw = [_safe_str(r.get("address")) for r in reports]
            addresses_norm = [normalize_location(a) for a in addresses_raw]
            address = next((a for a in addresses_raw if a), "")
            known_locations = [loc for loc in addresses_norm if loc]
            if not known_locations:
                missing_fields.append("address")
            if len(set(known_locations)) > 1:
                conflicts.append(
                    {
                        "type": "location_conflict",
                        "incident_id": incident_id,
                        "field": "address",
                        "values": sorted(set(addresses_norm)),
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "note": "Reports with the same incident_id disagree on location; first value kept, review required.",
                    }
                )

            timestamps_raw = [_safe_str(r.get("timestamp")) for r in reports]
            parsed_timestamps = [p for p in (_parse_timestamp(t) for t in timestamps_raw) if p is not None]
            timestamp_raw = next((t for t in timestamps_raw if t), None)
            timestamp_dt = parsed_timestamps[0] if parsed_timestamps else None
            if timestamp_raw is None:
                missing_fields.append("timestamp")
            elif not parsed_timestamps:
                invalid_fields.append("timestamp")
                timestamp_dt = None
            if len(parsed_timestamps) > 1:
                span = (max(parsed_timestamps) - min(parsed_timestamps)).total_seconds() / 60.0
                if span > self.settings.grouping_window_minutes:
                    conflicts.append(
                        {
                            "type": "timestamp_conflict",
                            "incident_id": incident_id,
                            "field": "timestamp",
                            "values": sorted({t for t in timestamps_raw if t}),
                            "basis": "ai_detected",
                            "requires_admin_review": True,
                            "note": "Reports with the same incident_id have widely differing timestamps.",
                        }
                    )

            assigned_values = [normalize_department(r.get("assigned_department")) for r in reports]
            assigned_known = [d for d in assigned_values if d]
            assigned_department = assigned_known[0] if assigned_known else None
            if len(set(assigned_known)) > 1:
                conflicts.append(
                    {
                        "type": "assignment_conflict",
                        "incident_id": incident_id,
                        "field": "assigned_department",
                        "values": sorted(set(assigned_known)),
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "note": "Reports disagree on the assigned department.",
                    }
                )
            if assigned_department and assigned_department not in DEPARTMENTS:
                gaps.append(
                    {
                        "module": "incidents",
                        "issue": f"Incident {incident_id} is assigned to unknown department '{assigned_department}'",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )

            # Description conflicts across duplicate reports
            non_empty_for_similarity = [d for d in non_empty_descriptions]
            if len(non_empty_for_similarity) > 1:
                base = non_empty_for_similarity[0]
                for other in non_empty_for_similarity[1:]:
                    similarity = text_similarity(base, other)
                    if similarity < self.settings.duplicate_similarity_threshold:
                        conflicts.append(
                            {
                                "type": "description_conflict",
                                "incident_id": incident_id,
                                "field": "description",
                                "values": [
                                    scrub_text(base)[:140] if redact_pii else base[:140],
                                    scrub_text(other)[:140] if redact_pii else other[:140],
                                ],
                                "similarity": similarity,
                                "basis": "ai_detected",
                                "requires_admin_review": True,
                                "note": "Duplicate incident_id reports describe substantially different situations; review required.",
                            }
                        )
                        break

            sources: set[str] = set()
            invalid_sources_reported = False
            for report in reports:
                parsed_sources, invalid = _normalize_sources(report.get("sources"))
                sources.update(parsed_sources)
                if invalid and not invalid_sources_reported:
                    invalid_sources_reported = True
                    invalid_fields.append("sources")

            verifications: List[str] = []
            for report in reports:
                level, valid = _incident_verification(report)
                verifications.append(level)
                if not valid and "verified" not in invalid_fields:
                    invalid_fields.append("verified")
            verification = max(verifications, key=lambda lv: VERIFICATION_RANK.get(lv, 0)) if verifications else "reported"

            status_values = []
            status_raw_found = False
            for report in reports:
                raw_status = report.get("status")
                if raw_status is None:
                    continue
                status_raw_found = True
                if isinstance(raw_status, str) and raw_status.strip():
                    status_values.append(raw_status.strip().lower())
                else:
                    if "status" not in invalid_fields:
                        invalid_fields.append("status")
            status = status_values[0] if status_values else (None if not status_raw_found else "unknown")
            unresolved = status is None or status not in RESOLVED_STATUSES

            if len(entries) > 1:
                duplicates.append(
                    {
                        "type": "duplicate_incident_id",
                        "incident_id": incident_id,
                        "report_count": len(entries),
                        "merged_sources": sorted(sources),
                        "basis": "ai_detected",
                        "note": "Reports sharing incident_id were consolidated; source list merged without double counting.",
                    }
                )

            # Incomplete reports
            if missing_fields or invalid_fields:
                incomplete.append(
                    {
                        "record_type": "incident",
                        "record_id": incident_id,
                        "missing_fields": sorted(set(missing_fields)),
                        "invalid_fields": sorted(set(invalid_fields)),
                        "basis": "ai_detected",
                    }
                )

            canonical_incidents.append(
                {
                    "incident_id": incident_id,
                    "descriptions": non_empty_descriptions,
                    "description": description,
                    "hazards_raw": hazards_raw,
                    "hazards": known_hazards,
                    "hazard_type": hazard_type,
                    "hazard_norm": normalize_hazard(hazard_type),
                    "severity_level": severity_level,
                    "addresses_raw": addresses_raw,
                    "address": address,
                    "location_key": normalize_location(address),
                    "timestamp": timestamp_raw,
                    "timestamp_dt": timestamp_dt,
                    "assigned_department": assigned_department,
                    "sources": sorted(sources),
                    "report_count": len(entries),
                    "verification": verification,
                    "status": status,
                    "unresolved": unresolved,
                    "incomplete": bool(missing_fields or invalid_fields),
                    "missing_fields": sorted(set(missing_fields)),
                    "invalid_fields": sorted(set(invalid_fields)),
                    "report_indices": [index for index, _ in entries],
                }
            )

        # Grouping / duplicates / conflicts across distinct incident_ids
        clusters: List[Dict[str, Any]] = []
        for incident in sorted(
            canonical_incidents,
            key=lambda item: (item["timestamp_dt"] is None, item["timestamp_dt"] or self._now()),
        ):
            location_key = incident["location_key"]
            hazard = incident["hazard_norm"]
            target = None
            if location_key:
                for cluster in clusters:
                    if cluster["location_key"] != location_key:
                        continue
                    cluster_hazard = cluster["hazard_norm"]
                    if cluster_hazard and hazard and cluster_hazard != hazard:
                        # Same place, different hazard -> check for a conflict separately
                        if cluster["timestamps"] and incident["timestamp_dt"]:
                            gap_minutes = abs(
                                (incident["timestamp_dt"] - cluster["timestamps"][-1]).total_seconds()
                            ) / 60.0
                            if gap_minutes <= self.settings.grouping_window_minutes:
                                conflicts.append(
                                    {
                                        "type": "hazard_mismatch_at_location",
                                        "location": incident["address"] or cluster["location_display"],
                                        "hazards": sorted({cluster_hazard, hazard}),
                                        "incident_ids": sorted(set(cluster["incident_ids"] + [incident["incident_id"]])),
                                        "basis": "ai_detected",
                                        "requires_admin_review": True,
                                        "note": "Reports at the same location within the time window name different hazards; review before merging.",
                                    }
                                )
                        continue
                    if not cluster_hazard or not hazard:
                        compatible = True
                    else:
                        compatible = cluster_hazard == hazard
                    if not compatible:
                        continue
                    if cluster["timestamps"] and incident["timestamp_dt"]:
                        gap_minutes = abs(
                            (incident["timestamp_dt"] - cluster["timestamps"][-1]).total_seconds()
                        ) / 60.0
                        if gap_minutes <= self.settings.grouping_window_minutes:
                            target = cluster
                            break
                    elif not cluster["timestamps"] or not incident["timestamp_dt"]:
                        # Missing timestamps: group by location + hazard but flag review
                        target = cluster
                        break
            if target is None:
                clusters.append(
                    {
                        "location_key": location_key or f"__unspecified_{incident['incident_id']}",
                        "location_display": incident["address"] or "Unspecified",
                        "hazard_norm": hazard,
                        "incident_ids": [incident["incident_id"]],
                        "timestamps": [incident["timestamp_dt"]] if incident["timestamp_dt"] else [],
                        "incidents": [incident],
                        "review_recommended": False,
                    }
                )
            else:
                target["incident_ids"].append(incident["incident_id"])
                target["incidents"].append(incident)
                if incident["timestamp_dt"]:
                    target["timestamps"].append(incident["timestamp_dt"])
                if not target["hazard_norm"] and hazard:
                    target["hazard_norm"] = hazard
                if not target["timestamps"]:
                    target["review_recommended"] = True
                if location_key and any(i["timestamp_dt"] is None for i in target["incidents"]):
                    target["review_recommended"] = True

        incident_groups: List[Dict[str, Any]] = []
        for index, cluster in enumerate(clusters):
            group_id = f"GRP-{index + 1:03d}"
            group_incidents = cluster["incidents"]
            incident_ids = cluster["incident_ids"]
            group_sources = sorted({source for inc in group_incidents for source in inc["sources"]})
            verification_levels = sorted({inc["verification"] for inc in group_incidents})
            report_count = sum(inc["report_count"] for inc in group_incidents)
            hazards = sorted({inc["hazard_norm"] for inc in group_incidents if inc["hazard_norm"]})

            if len(group_incidents) > 1 and cluster["location_key"]:
                for i in range(len(group_incidents)):
                    for j in range(i + 1, len(group_incidents)):
                        left = group_incidents[i]
                        right = group_incidents[j]
                        similarity = text_similarity(left["description"], right["description"])
                        if similarity >= self.settings.duplicate_similarity_threshold:
                            duplicates.append(
                                {
                                    "type": "possible_duplicate",
                                    "incident_ids": [left["incident_id"], right["incident_id"]],
                                    "location": left["address"] or right["address"],
                                    "hazard_type": left["hazard_type"] or right["hazard_type"],
                                    "similarity": similarity,
                                    "basis": "ai_detected",
                                    "requires_admin_review": True,
                                    "note": "Separate incident IDs at the same location with similar descriptions; likely duplicate report to verify.",
                                }
                            )
                conflicts.append(
                    {
                        "type": "multi_report_location",
                        "location": cluster["location_display"],
                        "incident_ids": incident_ids,
                        "report_count": report_count,
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "severity": "advisory",
                        "note": "Multiple incident reports at the same location; confirm whether one incident or several.",
                    }
                )

            incident_groups.append(
                {
                    "group_id": group_id,
                    "location": cluster["location_display"],
                    "location_key": cluster["location_key"] if not cluster["location_key"].startswith("__") else "",
                    "hazard_types": hazards,
                    "incident_ids": incident_ids,
                    "report_count": report_count,
                    "sources": group_sources,
                    "verification_levels": verification_levels,
                    "earliest_timestamp": min(
                        (inc["timestamp"] for inc in group_incidents if inc["timestamp"]),
                        default=None,
                    ),
                    "basis": "ai_detected",
                    "review_recommended": bool(
                        cluster["review_recommended"] or len(group_incidents) > 1 or cluster["hazard_norm"] == ""
                    ),
                }
            )

        for incident in canonical_incidents:
            incident["group_id"] = next(
                group["group_id"]
                for group in incident_groups
                if incident["incident_id"] in group["incident_ids"]
            )

        return canonical_incidents, incident_groups

    # -- SOS processing ----------------------------------------------------
    def _process_sos(
        self,
        raw_sos: List[Dict[str, Any]],
        incomplete: List[Dict[str, Any]],
        conflicts: List[Dict[str, Any]],
        duplicates: List[Dict[str, Any]],
    ) -> Tuple[int, bool]:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for index, record in enumerate(raw_sos):
            raw_id = _safe_str(record.get("request_id")) or _safe_str(record.get("incident_id"))
            if raw_id:
                request_id = raw_id
            else:
                fingerprint = json.dumps(record, sort_keys=True, default=str)
                request_id = "SOS-AUTO-" + hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:8].upper()
            grouped.setdefault(request_id, []).append(record)

        for request_id, records in grouped.items():
            statuses: List[str] = []
            missing: List[str] = []
            invalid: List[str] = []
            if request_id.startswith("SOS-AUTO-"):
                missing.append("request_id")
            for record in records:
                raw_status = record.get("status")
                if raw_status is None or (isinstance(raw_status, str) and not raw_status.strip()):
                    if "status" not in missing:
                        missing.append("status")
                elif isinstance(raw_status, str):
                    statuses.append(raw_status.strip().lower())
                else:
                    if "status" not in invalid:
                        invalid.append("status")
            if len(set(statuses)) > 1:
                conflicts.append(
                    {
                        "type": "sos_status_conflict",
                        "request_id": request_id,
                        "statuses": sorted(set(statuses)),
                        "basis": "ai_detected",
                        "requires_admin_review": True,
                        "note": "Duplicate SOS request entries disagree on status.",
                    }
                )
            if len(records) > 1:
                duplicates.append(
                    {
                        "type": "duplicate_sos_request_id",
                        "request_id": request_id,
                        "report_count": len(records),
                        "basis": "ai_detected",
                        "note": "Duplicate SOS entries were counted once.",
                    }
                )
            if missing or invalid:
                incomplete.append(
                    {
                        "record_type": "sos_report",
                        "record_id": request_id,
                        "missing_fields": sorted(set(missing)),
                        "invalid_fields": sorted(set(invalid)),
                        "basis": "ai_detected",
                    }
                )
        return len(grouped), any(entry["record_type"] == "sos_report" for entry in incomplete)

    # -- Department outputs -------------------------------------------------
    def _process_departments(
        self,
        raw_dept_outputs: Dict[str, Any],
        gaps: List[Dict[str, Any]],
        redact_pii: bool,
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str], Dict[str, Any]]:
        normalized_modules: Dict[str, Optional[Dict[str, Any]]] = {}
        for key, module in raw_dept_outputs.items():
            normalized = normalize_department(key)
            if normalized not in DEPARTMENTS:
                gaps.append(
                    {
                        "module": "department_ai_outputs",
                        "issue": f"Unknown department module '{key}' ignored",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )
                continue
            if normalized in normalized_modules and normalized_modules[normalized] is not None:
                gaps.append(
                    {
                        "module": "department_ai_outputs",
                        "issue": f"Multiple entries for department '{normalized}'; first entry used",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )
                continue
            normalized_modules[normalized] = module

        summaries: Dict[str, Dict[str, Any]] = {}
        stale_departments: List[str] = []
        unavailable_modules: List[str] = []
        shortages_detail = {
            "food_resource_shortages": [],
            "medical_resource_shortages": [],
            "rescue_blocked_tasks": [],
        }

        for dept in DEPARTMENTS:
            module = normalized_modules.get(dept)
            if not module:
                summaries[dept] = {
                    "status": "unavailable",
                    "freshness": "unavailable",
                    "data_source": "not_provided",
                    "generated_at": None,
                    "age_minutes": None,
                    "stale": False,
                    "summary": None,
                    "basis": "ai_detected",
                }
                unavailable_modules.append(dept)
                gaps.append(
                    {
                        "module": dept,
                        "issue": "Department AI output not supplied; department status and shortages are unknown, not zero",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )
                continue

            generated_raw = module.get("generated_at")
            generated_dt = _parse_timestamp(generated_raw)
            freshness = "unknown"
            age_minutes = None
            stale = False
            if generated_dt is None:
                gaps.append(
                    {
                        "module": dept,
                        "issue": "Department output is missing a valid generated_at timestamp; update freshness unknown",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )
            else:
                age_minutes = self._age_minutes(generated_dt)
                if age_minutes < -5:
                    freshness = "unknown"
                    gaps.append(
                        {
                            "module": dept,
                            "issue": "Department output generated_at is in the future; timestamp rejected",
                            "basis": "ai_detected",
                            "severity": "warning",
                        }
                    )
                elif age_minutes > self.settings.stale_after_minutes:
                    freshness = "stale"
                    stale = True
                    stale_departments.append(dept)
                    gaps.append(
                        {
                            "module": dept,
                            "issue": (
                                f"Department update is stale ({age_minutes} min old; "
                                f"threshold {self.settings.stale_after_minutes} min)"
                            ),
                            "age_minutes": age_minutes,
                            "basis": "ai_detected",
                            "severity": "warning",
                        }
                    )
                else:
                    freshness = "fresh"

            raw_summary = module.get("situation_report")
            if not isinstance(raw_summary, str) or not raw_summary.strip():
                raw_summary = module.get("operational_briefing")
            summary_text: Optional[str] = None
            if isinstance(raw_summary, str) and raw_summary.strip():
                summary_text = raw_summary.strip()[:500]
                if redact_pii:
                    summary_text = scrub_text(summary_text)
            elif raw_summary is None:
                gaps.append(
                    {
                        "module": dept,
                        "issue": "Department output has no situation_report or operational_briefing text",
                        "basis": "ai_detected",
                        "severity": "info",
                    }
                )
            else:
                gaps.append(
                    {
                        "module": dept,
                        "issue": "Department summary field has an invalid type; ignored",
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )

            summaries[dept] = {
                "status": "connected",
                "freshness": freshness,
                "data_source": "department_ai_module",
                "generated_at": generated_raw if isinstance(generated_raw, str) else None,
                "age_minutes": age_minutes,
                "stale": stale,
                "summary": summary_text,
                "basis": "ai_detected",
            }

            # Department-specific structured data
            if dept == "food_resources":
                entries = module.get("shortages_and_surplus")
                if entries is not None and not isinstance(entries, list):
                    gaps.append(
                        {
                            "module": dept,
                            "issue": "shortages_and_surplus must be an array; ignored",
                            "basis": "ai_detected",
                            "severity": "warning",
                        }
                    )
                elif isinstance(entries, list):
                    for entry in entries:
                        if not isinstance(entry, dict):
                            gaps.append(
                                {
                                    "module": dept,
                                    "issue": "Malformed item in shortages_and_surplus ignored",
                                    "basis": "ai_detected",
                                    "severity": "warning",
                                }
                            )
                            continue
                        status = entry.get("status")
                        if isinstance(status, str) and status.strip().lower() == "shortage":
                            shortages_detail["food_resource_shortages"].append(
                                redact_value(entry, redact_pii=redact_pii)
                            )
            elif dept == "medical":
                entries = module.get("medical_resource_shortages")
                if entries is not None and not isinstance(entries, list):
                    gaps.append(
                        {
                            "module": dept,
                            "issue": "medical_resource_shortages must be an array; ignored",
                            "basis": "ai_detected",
                            "severity": "warning",
                        }
                    )
                elif isinstance(entries, list):
                    for entry in entries:
                        if isinstance(entry, dict):
                            shortages_detail["medical_resource_shortages"].append(
                                redact_value(entry, redact_pii=redact_pii)
                            )
                        else:
                            gaps.append(
                                {
                                    "module": dept,
                                    "issue": "Malformed item in medical_resource_shortages ignored",
                                    "basis": "ai_detected",
                                    "severity": "warning",
                                }
                            )
            elif dept == "rescue":
                entries = module.get("pending_or_blocked_tasks")
                if entries is not None and not isinstance(entries, list):
                    gaps.append(
                        {
                            "module": dept,
                            "issue": "pending_or_blocked_tasks must be an array; ignored",
                            "basis": "ai_detected",
                            "severity": "warning",
                        }
                    )
                elif isinstance(entries, list):
                    for entry in entries:
                        if isinstance(entry, dict):
                            shortages_detail["rescue_blocked_tasks"].append(
                                redact_value(entry, redact_pii=redact_pii)
                            )
                        else:
                            gaps.append(
                                {
                                    "module": dept,
                                    "issue": "Malformed item in pending_or_blocked_tasks ignored",
                                    "basis": "ai_detected",
                                    "severity": "warning",
                                }
                            )

        shortages_overview = {
            "food_resource_shortages_count": len(shortages_detail["food_resource_shortages"]),
            "medical_resource_shortages_count": len(shortages_detail["medical_resource_shortages"]),
            "rescue_blocked_tasks_count": len(shortages_detail["rescue_blocked_tasks"]),
            "food_resource_shortages": shortages_detail["food_resource_shortages"][:50],
            "medical_resource_shortages": shortages_detail["medical_resource_shortages"][:50],
            "rescue_blocked_tasks": shortages_detail["rescue_blocked_tasks"][:50],
            "unavailable_modules": unavailable_modules,
            "coverage": {
                dept: ("unavailable" if summaries[dept]["status"] == "unavailable" else "connected")
                for dept in DEPARTMENTS
            },
            "basis": "ai_detected",
        }
        return summaries, stale_departments, shortages_overview

    # -- Satellite intelligence --------------------------------------------
    def _process_satellite(
        self,
        raw_items: List[Dict[str, Any]],
        incidents_by_id: Dict[str, Dict[str, Any]],
        gaps: List[Dict[str, Any]],
        conflicts: List[Dict[str, Any]],
        redact_pii: bool,
    ) -> Dict[str, Any]:
        valid_items: List[Dict[str, Any]] = []
        invalid_count = 0
        for index, item in enumerate(raw_items):
            normalized = redact_value(dict(item), redact_pii=redact_pii)
            sensor = item.get("sensor")
            if not isinstance(sensor, str) or not sensor.strip():
                gaps.append(
                    {
                        "module": "satellite_intelligence",
                        "issue": f"Satellite item {index} is missing sensor; ignored",
                        "basis": "satellite_estimated",
                        "severity": "warning",
                    }
                )
                invalid_count += 1
                continue
            bbox = item.get("bbox_wgs84")
            bbox_valid = True
            if bbox is not None:
                if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                    bbox_valid = False
                elif any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in bbox):
                    bbox_valid = False
                else:
                    min_lon, min_lat, max_lon, max_lat = bbox
                    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
                        bbox_valid = False
                    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
                        bbox_valid = False
                    if min_lon >= max_lon or min_lat >= max_lat:
                        bbox_valid = False
            if not bbox_valid:
                gaps.append(
                    {
                        "module": "satellite_intelligence",
                        "issue": f"Satellite item {index} has an invalid bbox_wgs84; item ignored",
                        "basis": "satellite_estimated",
                        "severity": "warning",
                    }
                )
                invalid_count += 1
                continue

            confidence = item.get("confidence")
            if not isinstance(confidence, str) or not confidence.strip():
                confidence = "unknown"

            claimed_truth = bool(item.get("ground_truth") is True or item.get("verified") is True)
            if claimed_truth:
                gaps.append(
                    {
                        "module": "satellite_intelligence",
                        "issue": f"Satellite item {index} claimed confirmed/ground truth; retained as satellite estimate pending field verification",
                        "basis": "satellite_estimated",
                        "severity": "warning",
                    }
                )

            normalized.update(
                {
                    "sensor": sensor.strip(),
                    "bbox_wgs84": list(bbox) if bbox is not None else None,
                    "confidence": confidence.strip(),
                    "basis": "satellite_estimated",
                    "verification_level": "satellite_estimated",
                    "ground_truth": False,
                    "requires_field_verification": True,
                }
            )
            valid_items.append(normalized)

            incident_id = _safe_str(item.get("incident_id"))
            if incident_id:
                incident = incidents_by_id.get(incident_id)
                if incident is None:
                    gaps.append(
                        {
                            "module": "satellite_intelligence",
                            "issue": f"Satellite item references unknown incident_id '{incident_id}'",
                            "basis": "satellite_estimated",
                            "severity": "warning",
                        }
                    )
                else:
                    sat_hazard = normalize_hazard(
                        item.get("hazard_type")
                        or item.get("detected_hazard")
                        or item.get("estimated_hazard")
                        or ""
                    )
                    inc_hazard = incident.get("hazard_norm") or ""
                    if sat_hazard and inc_hazard and sat_hazard != inc_hazard:
                        conflicts.append(
                            {
                                "type": "satellite_reported_hazard_discrepancy",
                                "incident_id": incident_id,
                                "reported_hazard": inc_hazard,
                                "satellite_estimated_hazard": sat_hazard,
                                "basis": "satellite_estimated",
                                "requires_admin_review": True,
                                "requires_field_verification": True,
                                "note": "Satellite estimate disagrees with reported hazard; satellite output is an estimate, not confirmed ground truth.",
                            }
                        )

        return {
            "available": bool(valid_items),
            "count": len(valid_items),
            "invalid_items_count": invalid_count,
            "basis": "satellite_estimated",
            "ground_truth": False,
            "disclaimer": "Satellite observations are estimates only, not confirmed ground truth and require field verification.",
            "limitations": [
                "Sentinel-2/1 outputs are estimates and never upgraded to officially confirmed or field verified by this module.",
                "No spatial join to reported addresses was performed (no geocoder configured); observations are linked only when an incident_id is explicit.",
            ],
            "items": valid_items[:10],
        }

    # -- Admin records & tasks ---------------------------------------------
    def _process_admin_records(
        self,
        admin_records: Dict[str, Any],
        tasks_raw: List[Dict[str, Any]],
        gaps: List[Dict[str, Any]],
        incomplete: List[Dict[str, Any]],
        conflicts: List[Dict[str, Any]],
        redact_pii: bool,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
        pending_acks: List[Dict[str, Any]] = []
        for entry in admin_records.get("pending_acknowledgements") or []:
            copy = redact_value(dict(entry), redact_pii=redact_pii)
            if "department" not in copy and isinstance(copy.get("dept"), str):
                copy["department"] = normalize_department(copy.get("dept"))
            elif isinstance(copy.get("department"), str):
                copy["department"] = normalize_department(copy.get("department"))
            timestamp_field = next(
                (name for name in ("requested_at", "created_at", "timestamp") if isinstance(entry.get(name), str)),
                None,
            )
            if timestamp_field:
                parsed = _parse_timestamp(entry.get(timestamp_field))
                if parsed is not None:
                    age = self._age_minutes(parsed)
                    copy["age_minutes"] = age
                    copy["is_stale"] = age > self.settings.stale_after_minutes
            copy["basis"] = "reported"
            missing = []
            if not copy.get("department") and not copy.get("dept"):
                missing.append("department")
            if not copy.get("incident_id"):
                missing.append("incident_id")
            if missing:
                incomplete.append(
                    {
                        "record_type": "pending_acknowledgement",
                        "record_id": str(copy.get("incident_id") or copy.get("dept") or "unknown"),
                        "missing_fields": missing,
                        "invalid_fields": [],
                        "basis": "reported",
                    }
                )
            pending_acks.append(copy)

        overdue_tasks: List[Dict[str, Any]] = []
        for entry in admin_records.get("overdue_tasks") or []:
            copy = redact_value(dict(entry), redact_pii=redact_pii)
            if isinstance(copy.get("department"), str):
                copy["department"] = normalize_department(copy.get("department"))
            copy["basis"] = "reported"
            copy["record_source"] = "admin_records"
            overdue_tasks.append(copy)

        unresolved_cross: List[Dict[str, Any]] = []
        cross_coordination: List[Dict[str, Any]] = []
        for entry in admin_records.get("unresolved_cross_department_requests") or []:
            copy = redact_value(dict(entry), redact_pii=redact_pii)
            from_dept = normalize_department(copy.get("from") or copy.get("from_department"))
            to_dept = normalize_department(copy.get("to") or copy.get("to_department"))
            if isinstance(copy.get("from"), str):
                copy["from"] = from_dept
            if isinstance(copy.get("to"), str):
                copy["to"] = to_dept
            for raw_dept, normalized_dept in ((copy.get("from"), from_dept), (copy.get("to"), to_dept)):
                if raw_dept and normalized_dept not in DEPARTMENTS:
                    gaps.append(
                        {
                            "module": "admin_records",
                            "issue": f"Unresolved cross-department request references unknown department '{raw_dept}'",
                            "basis": "reported",
                            "severity": "warning",
                        }
                    )
            copy["basis"] = "reported"
            unresolved_cross.append(copy)
            cross_coordination.append(
                {
                    "type": "unresolved_cross_department_request",
                    "from_department": from_dept or None,
                    "to_department": to_dept or None,
                    "note": copy.get("note"),
                    "status": "unresolved",
                    "basis": "reported",
                }
            )

        for entry in admin_records.get("conflicts") or []:
            copy = redact_value(dict(entry), redact_pii=redact_pii)
            copy.setdefault("type", "reported_conflict")
            copy.setdefault("basis", "reported")
            copy.setdefault("requires_admin_review", True)
            conflicts.append(copy)

        # Tasks tracking
        tasks: List[Dict[str, Any]] = []
        status_counts = {
            "assigned": 0,
            "acknowledged": 0,
            "in_progress": 0,
            "blocked": 0,
            "completed": 0,
            "cancelled": 0,
            "unknown": 0,
        }
        blocked_tasks: List[Dict[str, Any]] = []
        derived_delayed: List[Dict[str, Any]] = []

        for index, task in enumerate(tasks_raw):
            copy = redact_value(dict(task), redact_pii=redact_pii)
            task_id = _safe_str(task.get("task_id")) or _safe_str(task.get("id"))
            missing_fields: List[str] = []
            invalid_fields: List[str] = []
            if not task_id:
                task_id = f"TASK-AUTO-{index + 1:03d}"
                missing_fields.append("task_id")
            copy["task_id"] = task_id

            raw_status = task.get("status")
            normalized_status = "unknown"
            if isinstance(raw_status, str) and raw_status.strip():
                normalized_status = TASK_STATUS_MAP.get(
                    raw_status.strip().lower().replace(" ", "_"), "unknown"
                )
                if normalized_status == "unknown":
                    invalid_fields.append("status")
            else:
                missing_fields.append("status")
            copy["status"] = normalized_status if isinstance(raw_status, str) and raw_status.strip() else None
            copy["normalized_status"] = normalized_status

            if isinstance(copy.get("department"), str):
                copy["department"] = normalize_department(copy.get("department"))

            if normalized_status in status_counts:
                status_counts[normalized_status] += 1

            delayed = False
            delay_reason = None
            overdue_minutes = None
            due_raw = task.get("due_at") or task.get("due_date") or task.get("deadline")
            due_dt = _parse_timestamp(due_raw)
            if due_raw is not None and due_dt is None:
                invalid_fields.append("due_at")
            if due_dt is not None:
                overdue = (self._now() - due_dt).total_seconds() / 60.0
                if overdue > 0 and normalized_status not in ("completed", "cancelled"):
                    delayed = True
                    delay_reason = "past_due"
                    overdue_minutes = round(overdue, 1)
            if not delayed and normalized_status in ("assigned", "acknowledged"):
                ref_raw = (
                    task.get("created_at")
                    or task.get("assigned_at")
                    or task.get("acknowledged_at")
                    or task.get("timestamp")
                )
                ref_dt = _parse_timestamp(ref_raw)
                if ref_dt is not None:
                    age = self._age_minutes(ref_dt)
                    if age > self.settings.task_delay_after_minutes:
                        delayed = True
                        delay_reason = "pending_too_long"
                        overdue_minutes = round(age - self.settings.task_delay_after_minutes, 1)
            if not delayed and normalized_status == "in_progress":
                update_raw = task.get("updated_at") or task.get("last_update")
                update_dt = _parse_timestamp(update_raw)
                if update_dt is not None:
                    age = self._age_minutes(update_dt)
                    if age > self.settings.stale_after_minutes:
                        delayed = True
                        delay_reason = "stale_progress_update"
                        overdue_minutes = round(age - self.settings.stale_after_minutes, 1)

            copy["delayed"] = delayed
            copy["delay_reason"] = delay_reason
            copy["minutes_overdue"] = overdue_minutes
            copy["basis"] = "reported"
            tasks.append(copy)

            if delayed:
                delayed_entry = {
                    "task_id": task_id,
                    "department": copy.get("department"),
                    "status": normalized_status,
                    "delay_reason": delay_reason,
                    "minutes_overdue": overdue_minutes,
                    "basis": "reported",
                    "record_source": "tasks",
                }
                derived_delayed.append(delayed_entry)
            if normalized_status == "blocked":
                blocked_tasks.append(
                    {
                        "task_id": task_id,
                        "department": copy.get("department"),
                        "status": "blocked",
                        "basis": "reported",
                    }
                )
            if missing_fields or invalid_fields:
                incomplete.append(
                    {
                        "record_type": "task",
                        "record_id": task_id,
                        "missing_fields": sorted(set(missing_fields)),
                        "invalid_fields": sorted(set(invalid_fields)),
                        "basis": "reported",
                    }
                )

        existing_overdue_ids = {
            str(entry.get("task_id") or entry.get("id"))
            for entry in overdue_tasks
            if entry.get("task_id") or entry.get("id")
        }
        combined_delayed = list(overdue_tasks)
        for entry in derived_delayed:
            if entry["task_id"] not in existing_overdue_ids:
                combined_delayed.append(entry)

        tasks_overview = {
            "total": len(tasks),
            "counts": status_counts,
            "blocked_tasks": blocked_tasks,
            "delayed_tasks": derived_delayed,
            "basis": "ai_detected",
        }
        return pending_acks, combined_delayed, unresolved_cross, cross_coordination, tasks_overview, tasks

    # -- Priority scoring ---------------------------------------------------
    def _assess_priority(self, incident: Dict[str, Any]) -> Dict[str, Any]:
        settings = self.settings
        weights = settings.priority_weights
        text = " . ".join(incident["descriptions"])
        extracted = extract_priority_evidence(text)
        factors: List[Dict[str, Any]] = []
        score = 0
        missing_info: List[str] = list(incident["missing_fields"])

        for factor in ("trapped_persons", "immediate_danger", "injuries", "vulnerable_persons", "urgent_language"):
            entries = extracted["positives"].get(factor, [])
            if entries:
                weight = int(weights.get(factor, 0))
                if weight > 0:
                    score += weight
                factors.append(
                    {
                        "factor": factor,
                        "score": weight,
                        "evidence": [
                            {"term": entry["term"], "clause": entry["evidence"]}
                            for entry in entries[:5]
                        ],
                        "basis": "reported",
                        "source": "incident_description",
                    }
                )

        if incident["timestamp_dt"] is not None:
            age = self._age_minutes(incident["timestamp_dt"])
            if age <= settings.recent_report_minutes:
                weight = int(weights.get("recent_report", 0))
                score += weight
                factors.append(
                    {
                        "factor": "recent_report",
                        "score": weight,
                        "evidence": [{"age_minutes": age}],
                        "basis": "reported",
                        "source": "timestamp",
                    }
                )
        else:
            if "timestamp" not in missing_info:
                missing_info.append("timestamp")

        severity_level = incident["severity_level"]
        severity_key = f"reported_severity_{severity_level}"
        severity_weight = int(weights.get(severity_key, 0))
        if severity_level != "unknown":
            score += severity_weight
            factors.append(
                {
                    "factor": "reported_severity",
                    "score": severity_weight,
                    "evidence": [{"reported_severity": title_severity(severity_level)}],
                    "basis": "reported",
                    "source": "severity_field",
                }
            )
        else:
            if "severity" not in missing_info:
                missing_info.append("severity")

        hazard_norm = incident["hazard_norm"]
        if hazard_norm in HIGH_RISK_HAZARDS:
            weight = int(weights.get("high_risk_hazard", 0))
            score += weight
            factors.append(
                {
                    "factor": "high_risk_hazard",
                    "score": weight,
                    "evidence": [{"hazard_type": incident["hazard_type"]}],
                    "basis": "reported",
                    "source": "hazard_type",
                }
            )

        if len(incident["sources"]) >= 2:
            weight = int(weights.get("corroborating_sources", 0))
            score += weight
            factors.append(
                {
                    "factor": "corroborating_sources",
                    "score": weight,
                    "evidence": [{"sources": incident["sources"]}],
                    "basis": "reported",
                    "source": "sources",
                }
            )

        capped = max(0, min(100, int(round(score))))
        if capped >= settings.priority_critical_threshold:
            level = "critical"
        elif capped >= settings.priority_high_threshold:
            level = "high"
        elif capped >= settings.priority_medium_threshold:
            level = "medium"
        else:
            level = "low"

        negated = [
            {
                "factor": entry["factor"],
                "term": entry["term"],
                "clause": entry["evidence"],
                "excluded_reason": "negated_in_source_text",
            }
            for entry in extracted["negated"][:10]
        ]

        explanation_parts = [
            f"{item['factor']} (+{item['score']})" for item in factors if item["score"] > 0
        ]
        if explanation_parts:
            explanation = (
                f"Priority {level} (score {capped}/100) based on: "
                + ", ".join(explanation_parts)
                + ". AI assessment only; authorised officer makes the final priority decision."
            )
        else:
            explanation = (
                f"Priority {level} (score {capped}/100): no urgency signals found in available evidence. "
                "AI assessment only; review manually for missing information."
            )
        if negated:
            explanation += f" Excluded {len(negated)} negated claim(s) from scoring."
        if missing_info:
            explanation += " Missing/invalid fields: " + ", ".join(sorted(set(missing_info))) + "."

        return {
            "incident_id": incident["incident_id"],
            "location": incident["address"] or "Unspecified",
            "hazard_type": incident["hazard_type"] or None,
            "reported_severity": title_severity(severity_level),
            "priority_level": level,
            "priority_score": capped,
            "factors": factors,
            "negated_evidence_excluded": negated,
            "missing_information": sorted(set(missing_info)),
            "explanation": explanation,
            "verification_level": incident["verification"],
            "basis": "ai_detected",
        }

    # -- Bedrock summary ----------------------------------------------------
    def _get_bedrock_client(self) -> Any:
        if self._bedrock_client is not None:
            return self._bedrock_client
        import boto3  # imported lazily so offline deployments/tests do not need AWS

        try:
            from botocore.config import Config
        except Exception:  # pragma: no cover - botocore ships with boto3
            Config = None  # type: ignore
        kwargs: Dict[str, Any] = {"region_name": self.settings.aws_region}
        if Config is not None:
            kwargs["config"] = Config(
                connect_timeout=self.settings.bedrock_timeout_seconds,
                read_timeout=self.settings.bedrock_timeout_seconds,
                retries={"max_attempts": 1},
            )
        self._bedrock_client = boto3.client("bedrock-runtime", **kwargs)
        return self._bedrock_client

    def _call_bedrock_sitrep(self, summary: Dict[str, Any]) -> Optional[str]:
        if not self.settings.use_bedrock:
            return None
        try:
            client = self._get_bedrock_client()
            prompt = (
                "You are AEGIS Administration AI. Write a concise consolidated disaster situation "
                "report (max 140 words) for authorised administrators based ONLY on the JSON below. "
                "Clearly distinguish reported, AI-detected, satellite-estimated, officially confirmed "
                "and field-verified information. State missing data gaps honestly. "
                "Never invent incidents, resources, updates or decisions. "
                "Never claim that departments were assigned, teams dispatched or orders issued; "
                "AI provides decision support only and final decisions require officer approval.\n"
                + json.dumps(redact_value(summary, redact_pii=True), ensure_ascii=False)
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
            raw_body = response["body"]
            if hasattr(raw_body, "read"):
                raw_body = raw_body.read()
            parsed = json.loads(raw_body)
            text = parsed["content"][0]["text"].strip()
            if not text:
                return None
            lowered = text.lower()
            prohibited = (
                "i have dispatched",
                "has dispatched",
                "auto-assigned",
                "automatically assigned",
                "has ordered the",
            )
            if any(phrase in lowered for phrase in prohibited):
                logger.warning("Rejected Bedrock situation report containing autonomous-action claim")
                return None
            return scrub_text(text)[:2000]
        except Exception as exc:  # noqa: BLE001 - fallback is always available
            logger.warning("Bedrock situation report failed; deterministic fallback used (%s)", type(exc).__name__)
            return None

    # -- Deterministic situation report --------------------------------
    def _build_situation_sections(
        self,
        incidents: List[Dict[str, Any]],
        assessments: Dict[str, Dict[str, Any]],
        location_summaries: List[Dict[str, Any]],
        recommendations: List[Dict[str, Any]],
        satellite_summary: Dict[str, Any],
        department_summaries: Dict[str, Dict[str, Any]],
        stale_departments: List[str],
        shortages_overview: Dict[str, Any],
        pending_acks: List[Dict[str, Any]],
        delayed: List[Dict[str, Any]],
        verification_summary: Dict[str, Any],
        tasks_overview: Dict[str, Any],
        gaps: List[Dict[str, Any]],
        data_status: str,
        is_mock: bool,
        redact_pii: bool,
    ) -> Dict[str, Any]:
        hazards: Dict[str, int] = defaultdict(int)
        satellites: Dict[str, int] = defaultdict(int)
        reported_needs: List[Dict[str, Any]] = []
        for incident in incidents:
            if incident["hazard_norm"]:
                hazards[incident["hazard_type"] or incident["hazard_norm"]] += 1
        for incident in incidents:
            suggestion = suggest_departments_with_reasons(
                " . ".join(incident["descriptions"]), incident["hazard_type"]
            )
            for dept in suggestion["suggested_departments"]:
                reasons = suggestion["reasons_by_department"].get(dept, [])
                detail = reasons[0]["detail"] if reasons else f"{dept.replace('_', ' ')} may be needed"
                evidence = reasons[0]["evidence"] if reasons else ""
                if redact_pii:
                    evidence = scrub_text(evidence)
                reported_needs.append(
                    {
                        "incident_id": incident["incident_id"],
                        "department": dept,
                        "reason": detail,
                        "evidence": evidence,
                        "basis": "ai_detected",
                    }
                )
        for item in satellite_summary.get("items", []):
            sat_hazard = item.get("hazard_type") or item.get("detected_hazard") or item.get("estimated_hazard")
            if isinstance(sat_hazard, str) and sat_hazard.strip():
                satellites[sat_hazard.strip()] += 1

        sections = {
            "generated_at": self._now().isoformat(),
            "data_status": data_status,
            "affected_areas": [
                {
                    "location": loc["location"],
                    "incident_count": loc["count"],
                    "critical_count": loc["critical"],
                    "high_priority_count": loc["high_priority_count"],
                }
                for loc in location_summaries[:10]
            ],
            "reported_needs": reported_needs[:50],
            "possible_hazards": [
                {"hazard_type": name, "incident_count": count, "basis": "reported"}
                for name, count in sorted(hazards.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            "satellite_estimated_hazards": [
                {
                    "hazard_type": name,
                    "observation_count": count,
                    "basis": "satellite_estimated",
                    "note": "Satellite estimates only; field verification required.",
                }
                for name, count in sorted(satellites.items(), key=lambda kv: (-kv[1], kv[0]))
            ],
            "response_progress": {
                "departments_connected": sum(
                    1 for value in department_summaries.values() if value["status"] == "connected"
                ),
                "departments_unavailable": [
                    dept for dept, value in department_summaries.items() if value["status"] == "unavailable"
                ],
                "stale_departments": stale_departments,
                "pending_acknowledgements_count": len(pending_acks),
                "stale_pending_acknowledgements_count": sum(
                    1 for ack in pending_acks if ack.get("is_stale") is True
                ),
                "delayed_or_overdue_tasks_count": len(delayed),
                "blocked_tasks_count": len(tasks_overview.get("blocked_tasks", [])),
                "food_resource_shortages_count": shortages_overview["food_resource_shortages_count"],
                "medical_resource_shortages_count": shortages_overview["medical_resource_shortages_count"],
                "rescue_blocked_tasks_count": shortages_overview["rescue_blocked_tasks_count"],
                "shortage_coverage": shortages_overview.get("coverage", {}),
            },
            "verification_summary": verification_summary,
            "data_gaps": [
                {
                    "module": gap.get("module"),
                    "issue": scrub_text(gap.get("issue", "")) if redact_pii else gap.get("issue", ""),
                    "severity": gap.get("severity", "info"),
                }
                for gap in gaps
            ],
            "is_mock_data": is_mock,
        }
        return sections

    def _build_deterministic_sitrep(
        self,
        data_status: str,
        incidents: List[Dict[str, Any]],
        assessments: Dict[str, Dict[str, Any]],
        recommendations: List[Dict[str, Any]],
        location_summaries: List[Dict[str, Any]],
        sections: Dict[str, Any],
        gaps: List[Dict[str, Any]],
        is_mock: bool,
        redact_pii: bool,
    ) -> str:
        high_priority = [a for a in assessments.values() if a["priority_level"] in ("critical", "high")]
        unassigned = [i for i in incidents if not i["assigned_department"] and i["unresolved"]]
        if data_status == "no_data":
            gap_text = "; ".join(
                (scrub_text(g.get("issue", "")) if redact_pii else g.get("issue", ""))
                for g in gaps[:3]
            )
            report = (
                "No operational data was available for this briefing: no incidents, SOS reports, "
                "department updates, administration records, tasks or satellite estimates were supplied. "
                "This is not a confirmed zero-incident situation; check the AEGIS data source connection."
            )
            if gap_text:
                report += f" Data gaps: {gap_text}."
            if is_mock:
                report += " WARNING: input is marked as mock/demo data and must not be treated as live."
            return report

        parts: List[str] = []
        parts.append(
            f"Administration situation report ({self._now().isoformat()}; data coverage: {data_status}). "
            f"{len(incidents)} unique incident(s), {len(high_priority)} high/critical priority by AI assessment, "
            f"{len(unassigned)} unassigned."
        )
        if location_summaries:
            top = "; ".join(
                f"{loc['location']} ({loc['count']} incident(s), {loc['critical']} critical)"
                for loc in location_summaries[:3]
            )
            parts.append(f"Affected areas: {top}.")
        hazard_entries = sections.get("possible_hazards", [])
        if hazard_entries:
            parts.append(
                "Reported hazards: "
                + ", ".join(f"{h['hazard_type']} ({h['incident_count']})" for h in hazard_entries[:5])
                + "."
            )
        sat_entries = sections.get("satellite_estimated_hazards", [])
        if sat_entries:
            parts.append(
                "Satellite-estimated hazards (estimates only, not confirmed ground truth): "
                + ", ".join(f"{h['hazard_type']} ({h['observation_count']})" for h in sat_entries[:5])
                + "."
            )
        needs_depts = sorted(
            {
                need["department"]
                for need in sections.get("reported_needs", [])
                if need.get("department")
            }
        )
        if needs_depts:
            parts.append(
                "Possible department needs (AI suggestion, officer approval required, nothing assigned): "
                + ", ".join(d.replace("_", " ") for d in needs_depts)
                + "."
            )
        progress = sections["response_progress"]
        parts.append(
            f"Response progress: {progress['departments_connected']}/4 department updates connected"
            + (
                f" (unavailable: {', '.join(progress['departments_unavailable'])})"
                if progress["departments_unavailable"]
                else ""
            )
            + (
                f"; stale updates: {', '.join(progress['stale_departments'])}"
                if progress["stale_departments"]
                else ""
            )
            + f"; pending acknowledgements: {progress['pending_acknowledgements_count']}"
            + f"; delayed/overdue tasks: {progress['delayed_or_overdue_tasks_count']}"
            + f"; food shortages: {progress['food_resource_shortages_count']}"
            + f" (coverage: {progress['shortage_coverage'].get('food_resources', 'unknown')})"
            + f"; medical shortages: {progress['medical_resource_shortages_count']}"
            + f" (coverage: {progress['shortage_coverage'].get('medical', 'unknown')})"
            + "."
        )
        verification = sections["verification_summary"]
        parts.append(
            "Verification: reported incidents "
            f"{verification.get('incidents_by_basis', {}).get('reported', 0)}, "
            f"officially confirmed {verification.get('incidents_by_basis', {}).get('officially_confirmed', 0)}, "
            f"field verified {verification.get('incidents_by_basis', {}).get('field_verified', 0)}, "
            f"satellite estimates {verification.get('satellite_estimated_observations', 0)}; "
            "AI-detected assessments are decision support only and assignments require officer approval."
        )
        warning_gaps = [g for g in gaps if g.get("severity") in ("warning", "error")]
        if warning_gaps:
            gap_text = "; ".join(
                (scrub_text(g.get("issue", "")) if redact_pii else g.get("issue", ""))
                for g in warning_gaps[:4]
            )
            more = len(warning_gaps) - 4
            parts.append(f"Data gaps: {gap_text}" + (f" (+{more} more)." if more > 0 else "."))
        if is_mock:
            parts.append("WARNING: input is marked as mock/demo data and must not be treated as live.")
        return " ".join(parts)

    # -- Main analysis ------------------------------------------------------
    def analyze(self, payload: Any, *, redact_pii: bool = True) -> AdminIntelligenceOutput:
        validate_snapshot_payload(payload)
        assert isinstance(payload, dict)

        gaps: List[Dict[str, Any]] = []
        incomplete: List[Dict[str, Any]] = []
        conflicts: List[Dict[str, Any]] = []
        duplicates: List[Dict[str, Any]] = []

        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        is_mock = metadata.get("is_mock") is True
        if is_mock:
            gaps.append(
                {
                    "module": "input",
                    "issue": "Input payload is marked as mock/demo data; do not treat as live operational data",
                    "basis": "ai_detected",
                    "severity": "warning",
                }
            )

        ignored_fields = sorted(set(payload.keys()) - KNOWN_TOP_LEVEL_KEYS)

        # Missing / null dataset notices (distinguishes missing from true zero)
        for key, issue in (
            ("incidents", "No incident data supplied; incident totals and priorities may be incomplete"),
            ("sos_reports", "No SOS report data supplied; SOS totals may be incomplete"),
            ("admin_records", "No administration records supplied; acknowledgements, overdue tasks and cross-department requests may be incomplete"),
            ("satellite_intelligence", "No satellite intelligence supplied; satellite estimates unavailable"),
            ("tasks", "No task status data supplied; task progress tracking may be incomplete"),
        ):
            if key not in payload:
                gaps.append(
                    {
                        "module": key,
                        "issue": issue,
                        "basis": "ai_detected",
                        "severity": "info",
                    }
                )
            elif payload.get(key) is None:
                gaps.append(
                    {
                        "module": key,
                        "issue": f"Field '{key}' was null; treated as missing. " + issue,
                        "basis": "ai_detected",
                        "severity": "info",
                    }
                )

        if "department_ai_outputs" in payload and payload.get("department_ai_outputs") is None:
            gaps.append(
                {
                    "module": "department_ai_outputs",
                    "issue": "Field 'department_ai_outputs' was null; all department modules treated as missing",
                    "basis": "ai_detected",
                    "severity": "warning",
                }
            )

        # 1. Incidents
        raw_incidents = payload.get("incidents") or []
        incidents, incident_groups = self._process_incidents(
            raw_incidents, gaps, incomplete, conflicts, duplicates, redact_pii
        )
        incidents_by_id = {incident["incident_id"]: incident for incident in incidents}

        if incidents:
            missing_incidents = [i["incident_id"] for i in incidents if i["missing_fields"]]
            invalid_incidents = [i["incident_id"] for i in incidents if i["invalid_fields"]]
            if missing_incidents or invalid_incidents:
                gaps.append(
                    {
                        "module": "incidents",
                        "issue": (
                            f"{len(set(missing_incidents + invalid_incidents))} incident(s) have missing or invalid fields; "
                            "see incomplete_reports"
                        ),
                        "basis": "ai_detected",
                        "severity": "warning",
                    }
                )

        # 2. SOS
        raw_sos = payload.get("sos_reports") or []
        total_sos, _sos_incomplete = self._process_sos(raw_sos, incomplete, conflicts, duplicates)

        # 3. Department outputs
        raw_dept_outputs = payload.get("department_ai_outputs") or {}
        department_summaries, stale_departments, shortages_overview = self._process_departments(
            raw_dept_outputs, gaps, redact_pii
        )

        # 4. Satellite
        raw_satellite = payload.get("satellite_intelligence") or []
        satellite_summary = self._process_satellite(
            raw_satellite, incidents_by_id, gaps, conflicts, redact_pii
        )

        # 5. Admin records & tasks
        raw_admin_records = payload.get("admin_records") or {}
        raw_tasks = payload.get("tasks") or []
        (
            pending_acks,
            delayed_or_overdue_tasks,
            unresolved_cross,
            cross_coordination,
            tasks_overview,
            _tasks,
        ) = self._process_admin_records(
            raw_admin_records, raw_tasks, gaps, incomplete, conflicts, redact_pii
        )

        # 6. Priority assessments
        priority_assessments = [self._assess_priority(incident) for incident in incidents]
        assessments_by_id = {a["incident_id"]: a for a in priority_assessments}
        high_priority_incidents: List[Dict[str, Any]] = []
        for incident in incidents:
            assessment = assessments_by_id[incident["incident_id"]]
            if assessment["priority_level"] in ("critical", "high"):
                high_priority_incidents.append(
                    {
                        "incident_id": incident["incident_id"],
                        "severity": title_severity(incident["severity_level"]),
                        "priority_level": assessment["priority_level"],
                        "priority_score": assessment["priority_score"],
                        "location": incident["address"] or "Unspecified",
                        "timestamp": incident["timestamp"],
                        "assigned_department": incident["assigned_department"],
                        "verification_level": incident["verification"],
                        "basis": incident["verification"],
                        "factors": assessment["factors"],
                        "negated_evidence_excluded": assessment["negated_evidence_excluded"],
                        "explanation": assessment["explanation"],
                        "requires_admin_review": True,
                    }
                )

        # 6b. Location summaries
        loc_map: Dict[str, Dict[str, Any]] = {}
        for incident in incidents:
            key = incident["location_key"] or "unspecified"
            display = incident["address"] or "Unspecified"
            entry = loc_map.setdefault(
                key,
                {
                    "location": display,
                    "count": 0,
                    "critical": 0,
                    "high_priority_count": 0,
                    "unassigned_count": 0,
                    "incident_ids": [],
                    "hazards": set(),
                    "verification_levels": set(),
                    "latest_timestamp": None,
                    "basis": "ai_detected",
                },
            )
            entry["count"] += 1
            if incident["severity_level"] == "critical":
                entry["critical"] += 1
            assessment = assessments_by_id[incident["incident_id"]]
            if assessment["priority_level"] in ("critical", "high"):
                entry["high_priority_count"] += 1
            if not incident["assigned_department"] and incident["unresolved"]:
                entry["unassigned_count"] += 1
            entry["incident_ids"].append(incident["incident_id"])
            if incident["hazard_norm"]:
                entry["hazards"].add(incident["hazard_type"] or incident["hazard_norm"])
            entry["verification_levels"].add(incident["verification"])
            if incident["timestamp_dt"] is not None:
                if entry["latest_timestamp"] is None or incident["timestamp_dt"] > _parse_timestamp(entry["latest_timestamp"]):
                    entry["latest_timestamp"] = incident["timestamp"]
        location_summaries = []
        for entry in sorted(loc_map.values(), key=lambda x: (-x["critical"], -x["count"], x["location"])):
            location_summaries.append(
                {
                    "location": entry["location"],
                    "count": entry["count"],
                    "critical": entry["critical"],
                    "high_priority_count": entry["high_priority_count"],
                    "unassigned_count": entry["unassigned_count"],
                    "incident_ids": entry["incident_ids"],
                    "hazards": sorted(entry["hazards"]),
                    "verification_levels": sorted(entry["verification_levels"]),
                    "latest_timestamp": entry["latest_timestamp"],
                    "basis": "ai_detected",
                }
            )

        # 7. Recommendations + unassigned + cross-department coordination
        unassigned: List[Dict[str, Any]] = []
        recommendations: List[Dict[str, Any]] = []
        for incident in incidents:
            suggestion = suggest_departments_with_reasons(
                " . ".join(incident["descriptions"]), incident["hazard_type"]
            )
            suggested = suggestion["suggested_departments"]
            assigned = incident["assigned_department"]
            additional = [d for d in suggested if d != assigned] if assigned else suggested
            coordination_reqs = []
            for pair, reason_text in COORDINATION_PAIRS:
                if pair.issubset(set(suggested)):
                    left, right = sorted(pair)
                    coordination_reqs.append(
                        {
                            "departments": [left, right],
                            "reason": reason_text,
                            "basis": "ai_detected",
                            "requires_admin_approval": True,
                        }
                    )
                    cross_coordination.append(
                        {
                            "type": "recommended_coordination",
                            "incident_id": incident["incident_id"],
                            "departments": [left, right],
                            "reason": reason_text,
                            "status": "suggested",
                            "basis": "ai_detected",
                            "requires_admin_approval": True,
                        }
                    )
            reasons_by_dept = suggestion["reasons_by_department"]
            if suggested:
                reason_bits = []
                for dept in suggested:
                    reasons = reasons_by_dept.get(dept, [])
                    detail = reasons[0]["detail"] if reasons else "signal detected"
                    reason_bits.append(f"{dept.replace('_', ' ')}: {detail}")
                reasoning = (
                    "AI suggestion from reported evidence — "
                    + "; ".join(reason_bits)
                    + ". Suggestion only; no department has been assigned or notified by AI. Officer review required."
                )
            else:
                reasoning = (
                    "Insufficient information to recommend a department from this report; "
                    "manual officer review required. No department has been assigned."
                )
            reasons_scrubbed = redact_value(reasons_by_dept, redact_pii=redact_pii)
            negated_scrubbed = redact_value(suggestion["negated_evidence_excluded"], redact_pii=redact_pii)
            recommendation = {
                "incident_id": incident["incident_id"],
                "suggested_departments": suggested,
                "additional_suggested_departments": additional,
                "current_assignment": assigned,
                "autonomous_assignment": False,
                "requires_admin_approval": True,
                "source_refs": [incident["incident_id"]],
                "reasoning": reasoning,
                "reasons": [
                    {"department": dept, "reasons": reasons_scrubbed.get(dept, [])}
                    for dept in suggested
                ],
                "coordination_requirements": coordination_reqs,
                "negated_evidence_excluded": negated_scrubbed,
                "insufficient_information": suggestion["insufficient_information"],
                "priority_level": assessments_by_id[incident["incident_id"]]["priority_level"],
                "priority_score": assessments_by_id[incident["incident_id"]]["priority_score"],
                "basis": "ai_detected",
                "note": "Suggestion only — requires authorised officer review; never auto-assigned.",
            }
            recommendations.append(recommendation)

            if not assigned and incident["unresolved"]:
                unassigned.append(
                    {
                        "incident_id": incident["incident_id"],
                        "severity": title_severity(incident["severity_level"]),
                        "priority_level": assessments_by_id[incident["incident_id"]]["priority_level"],
                        "priority_score": assessments_by_id[incident["incident_id"]]["priority_score"],
                        "location": incident["address"] or "Unspecified",
                        "hazard_type": incident["hazard_type"] or None,
                        "timestamp": incident["timestamp"],
                        "status": incident["status"],
                        "suggested_departments": suggested,
                        "requires_admin_approval": True,
                        "verification_level": incident["verification"],
                        "basis": incident["verification"],
                        "incomplete": incident["incomplete"],
                    }
                )

        unresolved_incidents = [
            {
                "incident_id": incident["incident_id"],
                "status": incident["status"] or "unknown",
                "location": incident["address"] or "Unspecified",
                "severity": title_severity(incident["severity_level"]),
                "priority_level": assessments_by_id[incident["incident_id"]]["priority_level"],
                "verification_level": incident["verification"],
                "basis": incident["verification"],
            }
            for incident in incidents
            if incident["unresolved"]
        ]

        # 8. Verification summary
        incidents_by_basis = {level: 0 for level in VERIFICATION_LEVELS}
        for incident in incidents:
            incidents_by_basis[incident["verification"]] = incidents_by_basis.get(incident["verification"], 0) + 1
        verification_summary = {
            "reported_incidents": incidents_by_basis.get("reported", 0),
            "officially_confirmed_incidents": incidents_by_basis.get("officially_confirmed", 0),
            "field_verified_incidents": incidents_by_basis.get("field_verified", 0),
            "satellite_estimated_observations": satellite_summary["count"],
            "ai_detected_outputs": 1 if (incidents or raw_sos or raw_dept_outputs or raw_admin_records or raw_satellite or raw_tasks) else 0,
            "incidents_by_basis": incidents_by_basis,
            "department_updates_by_basis": {
                "ai_detected": sum(
                    1 for d in department_summaries.values() if d["status"] == "connected"
                )
            },
        }

        # 9. Data status
        substantive = bool(
            incidents
            or total_sos
            or raw_dept_outputs
            or pending_acks
            or delayed_or_overdue_tasks
            or unresolved_cross
            or any(raw_admin_records.get(field) for field in ADMIN_RECORD_LIST_FIELDS)
            or raw_satellite
            or raw_tasks
        )
        warning_gaps = [g for g in gaps if g.get("severity") in ("warning", "error")]
        if not substantive:
            data_status = "no_data"
        elif warning_gaps or stale_departments or any(
            v["status"] == "unavailable" for v in department_summaries.values()
        ):
            data_status = "partial"
        else:
            data_status = "ok"

        # 10. Response monitoring
        response_monitoring = {
            "pending_acknowledgements_count": len(pending_acks),
            "stale_pending_acknowledgements_count": sum(
                1 for ack in pending_acks if ack.get("is_stale") is True
            ),
            "delayed_or_overdue_tasks_count": len(delayed_or_overdue_tasks),
            "blocked_tasks_count": len(tasks_overview.get("blocked_tasks", [])),
            "stale_departments": stale_departments,
            "unavailable_departments": [
                dept for dept, value in department_summaries.items() if value["status"] == "unavailable"
            ],
            "unresolved_incidents_count": len(unresolved_incidents),
            "incomplete_reports_count": len(incomplete),
            "conflicts_count": len(conflicts),
            "duplicate_reports_count": len(duplicates),
            "tasks_status_counts": tasks_overview.get("counts", {}),
            "basis": "ai_detected",
        }

        # 11. Situation sections & report
        sections = self._build_situation_sections(
            incidents,
            assessments_by_id,
            location_summaries,
            recommendations,
            satellite_summary,
            department_summaries,
            stale_departments,
            shortages_overview,
            pending_acks,
            delayed_or_overdue_tasks,
            verification_summary,
            tasks_overview,
            gaps,
            data_status,
            is_mock,
            redact_pii,
        )
        deterministic_sitrep = self._build_deterministic_sitrep(
            data_status,
            incidents,
            assessments_by_id,
            recommendations,
            location_summaries,
            sections,
            gaps,
            is_mock,
            redact_pii,
        )
        sitrep = deterministic_sitrep
        sitrep_source = "deterministic_no_data" if data_status == "no_data" else "deterministic"
        if self.settings.use_bedrock and data_status != "no_data":
            llm_summary = self._call_bedrock_sitrep(
                {
                    "data_status": data_status,
                    "counts": {
                        "unique_incidents": len(incidents),
                        "sos_reports": total_sos,
                        "unassigned": len(unassigned),
                        "high_priority": len(high_priority_incidents),
                        "pending_acks": len(pending_acks),
                        "delayed_or_overdue": len(delayed_or_overdue_tasks),
                        "stale_departments": stale_departments,
                    },
                    "verification_summary": verification_summary,
                    "sections": {
                        "affected_areas": sections["affected_areas"],
                        "reported_needs": sections["reported_needs"][:10],
                        "possible_hazards": sections["possible_hazards"],
                        "satellite_estimated_hazards": sections["satellite_estimated_hazards"],
                        "response_progress": sections["response_progress"],
                    },
                    "data_gaps": sections["data_gaps"][:10],
                    "disclaimer": DISCLAIMER,
                }
            )
            if llm_summary:
                sitrep = llm_summary + " " + DISCLAIMER
                sitrep_source = "bedrock"
            else:
                sitrep_source = "deterministic_fallback"
                gaps.append(
                    {
                        "module": "bedrock",
                        "issue": "Bedrock situation report unavailable or rejected; deterministic summary used",
                        "basis": "ai_detected",
                        "severity": "info",
                    }
                )
                sections = self._build_situation_sections(
                    incidents,
                    assessments_by_id,
                    location_summaries,
                    recommendations,
                    satellite_summary,
                    department_summaries,
                    stale_departments,
                    shortages_overview,
                    pending_acks,
                    delayed_or_overdue_tasks,
                    verification_summary,
                    tasks_overview,
                    gaps,
                    data_status,
                    is_mock,
                    redact_pii,
                )

        priority_config = {
            "version": "1.0",
            "weights": dict(self.settings.priority_weights),
            "thresholds": {
                "critical": self.settings.priority_critical_threshold,
                "high": self.settings.priority_high_threshold,
                "medium": self.settings.priority_medium_threshold,
            },
            "basis": "configurable_criteria_with_evidence",
            "note": "Scores are AI decision support with explicit evidence; officers make final priority decisions.",
        }

        # Final redaction pass for all dictionaries that may echo input data
        def _privacy(value: Any) -> Any:
            return redact_value(value, redact_pii=redact_pii)

        redacted = {
            "high_priority_incidents": _privacy(high_priority_incidents),
            "unassigned": _privacy(unassigned),
            "location_summaries": _privacy(location_summaries),
            "department_summaries": _privacy(department_summaries),
            "pending_acks": _privacy(pending_acks),
            "delayed": _privacy(delayed_or_overdue_tasks),
            "shortages_overview": _privacy(shortages_overview),
            "unresolved_cross": _privacy(unresolved_cross),
            "conflicts": _privacy(conflicts),
            "satellite_summary": _privacy(satellite_summary),
            "gaps": _privacy(gaps),
            "recommendations": _privacy(recommendations),
            "incident_groups": _privacy(incident_groups),
            "duplicates": _privacy(duplicates),
            "incomplete": _privacy(incomplete),
            "priority_assessments": _privacy(priority_assessments),
            "tasks_overview": _privacy(tasks_overview),
            "response_monitoring": _privacy(response_monitoring),
            "cross_coordination": _privacy(cross_coordination),
            "unresolved_incidents": _privacy(unresolved_incidents),
            "sections": _privacy(sections),
            "verification_summary": _privacy(verification_summary),
        }
        result = AdminIntelligenceOutput(
            generated_at=self._now().isoformat(),
            total_unique_incidents=len(incidents),
            total_sos_reports=total_sos,
            unassigned_incidents=redacted["unassigned"],
            high_priority_incidents=redacted["high_priority_incidents"],
            location_summaries=redacted["location_summaries"],
            department_summaries=redacted["department_summaries"],
            pending_acknowledgements=redacted["pending_acks"],
            delayed_or_overdue_tasks=redacted["delayed"],
            shortages_overview=redacted["shortages_overview"],
            unresolved_cross_department_requests=redacted["unresolved_cross"],
            coordination_conflicts=redacted["conflicts"],
            satellite_summary=redacted["satellite_summary"],
            data_freshness_and_gaps=redacted["gaps"],
            suggested_department_recommendations=redacted["recommendations"],
            consolidated_situation_report=sitrep,
            is_mock_ai=is_mock,
            disclaimer=DISCLAIMER,
            schema_version=SCHEMA_VERSION,
            data_status=data_status,
            sitrep_source=sitrep_source,
            data_source=str(metadata.get("source") or "supplied_payload"),
            pii_redacted=redact_pii,
            incident_groups=redacted["incident_groups"],
            duplicate_reports=redacted["duplicates"],
            incomplete_reports=redacted["incomplete"],
            priority_assessments=redacted["priority_assessments"],
            priority_config=priority_config,
            tasks_overview=redacted["tasks_overview"],
            response_monitoring=redacted["response_monitoring"],
            stale_departments=stale_departments,
            cross_department_coordination=redacted["cross_coordination"],
            verification_summary=redacted["verification_summary"],
            unresolved_incidents=redacted["unresolved_incidents"],
            situation_report_sections=redacted["sections"],
            ignored_input_fields=ignored_fields,
        )
        return result
