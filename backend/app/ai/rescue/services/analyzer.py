"""Core AI decision-support analyzer for AEGIS Rescue Department."""
import json
import math
import os
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ai.rescue.models.contracts import (
    RescueIntelligenceOutput,
    URGENCY_RANK,
    ValidationError,
    parse_non_negative_int,
    parse_optional_coord,
    validate_payload,
)
from app.ai.rescue.services.classifier import classify_sos


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(1 - a, 0.0)))


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class RescueAIAnalyzer:
    _alloc_lock = threading.Lock()

    def __init__(self, now_dt: Optional[datetime] = None, delay_threshold_minutes: int = 30, stale_hours: int = 6):
        self.now_dt = now_dt or datetime.now(timezone.utc)
        self.delay_threshold_minutes = int(os.getenv("RESCUE_DELAY_THRESHOLD_MINUTES", str(delay_threshold_minutes)))
        self.stale_hours = int(os.getenv("RESCUE_STALE_HOURS", str(stale_hours)))
        self.use_bedrock = os.getenv("AEGIS_USE_BEDROCK", "false").strip().lower() == "true"
        self.bedrock_model_id = os.getenv("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")

    def _call_bedrock_briefing(self, summary: Dict[str, Any]) -> Optional[str]:
        if not self.use_bedrock:
            return None
        import boto3
        client = boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "ap-south-1"))
        prompt = (
            "You are AEGIS Rescue AI. Write a concise operational briefing (max 120 words) "
            "based ONLY on the JSON below. Distinguish reported info, satellite estimates, "
            "and verified facts. Never claim autonomous dispatch.\n"
            + json.dumps(summary, ensure_ascii=False)
        )
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 240,
            "temperature": 0.1,
            "messages": [{"role": "user", "content": prompt}],
        }
        resp = client.invoke_model(modelId=self.bedrock_model_id, body=json.dumps(body))
        return json.loads(resp["body"].read())["content"][0]["text"]

    def _determine_verification_state(self, r: Dict[str, Any]) -> str:
        raw = str(r.get("verification_status") or "").strip().lower()
        if raw in ("verified", "rejected", "pending_verification", "conflicting", "unverified"):
            return raw
        if r.get("field_verified") is True:
            return "verified"
        if r.get("status", "").lower() in ("under_review", "pending_verification"):
            return "pending_verification"
        return "unverified"

    def analyze(
        self,
        raw_payload: Dict[str, Any],
        data_source: str = "validated_request_payload",
        integration_warnings: Optional[List[str]] = None,
    ) -> RescueIntelligenceOutput:
        payload = validate_payload(raw_payload)
        reports = payload["victim_reports"]
        sat_outputs = payload["satellite_intelligence"]
        teams = payload["rescue_teams"]
        updates = payload["operational_updates"]
        cross_dept = payload["cross_department_requests"]
        warnings = list(integration_warnings or [])

        sat_summary = sat_outputs[0] if sat_outputs else None
        sat_bbox = (sat_summary or {}).get("bbox_wgs84")
        sat_warning = (sat_summary or {}).get("warning")

        priority_queue: List[Dict[str, Any]] = []
        category_counts: Dict[str, int] = defaultdict(int)
        resource_requests: List[Dict[str, Any]] = []
        data_quality: List[Dict[str, Any]] = []
        clusters: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"zone": "", "count": 0, "critical": 0})
        reports_by_key: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        seen_ids = set()
        for idx, r in enumerate(reports):
            if not isinstance(r, dict):
                raise ValidationError(f"Report at index {idx} must be an object.", field=f"victim_reports[{idx}]")

            rid = str(r.get("incident_id") or r.get("request_id") or f"INC-{idx+1}").strip()
            if rid in seen_ids:
                # Duplicate ID in same batch: compare for conflicts instead of silently ignoring
                reports_by_key[rid].append(r)
                continue
            seen_ids.add(rid)
            reports_by_key[rid].append(r)

            desc = str(r.get("description") or "")
            hazard = str(r.get("hazard_type") or "")
            cls = classify_sos(desc, hazard)
            cat = cls["category"]
            category_counts[cat] += 1

            # Robust numeric parsing
            trapped_explicit, t_warn = parse_non_negative_int(r.get("trapped_persons"), "trapped_persons", default=0)
            missing_explicit, m_warn = parse_non_negative_int(r.get("missing_persons"), "missing_persons", default=0)
            if t_warn:
                data_quality.append({"incident_id": rid, "type": "parse_notice", "source": "input_validation", "reason": t_warn})
            if m_warn:
                data_quality.append({"incident_id": rid, "type": "parse_notice", "source": "input_validation", "reason": m_warn})

            trapped_count = 0 if cls["trapped_negated"] else max(trapped_explicit, cls["trapped_count_extracted"])
            injured = False if cls["injury_negated"] else (bool(r.get("injuries_reported")) or cls["injury_detected"])
            missing_count = missing_explicit if missing_explicit > 0 else (1 if cls["missing_person_detected"] else 0)

            lat = parse_optional_coord(r.get("latitude"), "latitude", -90.0, 90.0)
            lon = parse_optional_coord(r.get("longitude"), "longitude", -180.0, 180.0)
            zone = str(r.get("address") or r.get("zone") or "").strip() or "Unspecified Location"

            sev_raw = str(r.get("severity") or "").strip().capitalize()
            sev = sev_raw if sev_raw in URGENCY_RANK else "Unknown"
            base_score = URGENCY_RANK.get(sev, 1) * 15
            # Life-threatening injury always gets top priority boost
            score = (
                base_score
                + (40 if cls["life_threatening_injury"] else 0)
                + (30 if trapped_count > 0 else 0)
                + (20 if injured else 0)
                + (15 if missing_count > 0 else 0)
                + (5 if cls["water_rescue_recommended"] else 0)
            )

            sat_overlap = False
            if sat_bbox and len(sat_bbox) == 4 and lat is not None and lon is not None:
                w, s, e, n = sat_bbox
                sat_overlap = (float(w) <= lon <= float(e)) and (float(s) <= lat <= float(n))

            ver_state = self._determine_verification_state(r)
            if lat is None or lon is None:
                data_quality.append({
                    "incident_id": rid, "type": "missing_info", "source": "victim_report",
                    "reason": "Missing GPS coordinates.",
                })
            if not desc:
                data_quality.append({
                    "incident_id": rid, "type": "missing_info", "source": "victim_report",
                    "reason": "Empty incident description.",
                })

            created_dt = _parse_iso(r.get("created_at") or r.get("timestamp"))
            if created_dt is not None:
                age_min = (self.now_dt - created_dt).total_seconds() / 60.0
                status_l = str(r.get("status") or "").lower()
                if age_min > self.delay_threshold_minutes and status_l in ("new", "pending", "received", ""):
                    data_quality.append({
                        "incident_id": rid, "type": "delayed_incident", "source": "timestamp_monitor",
                        "reason": f"Incident age ({int(age_min)} min) exceeds delay threshold ({self.delay_threshold_minutes} min) with status '{r.get('status') or 'New'}'.",
                    })
                if age_min > self.stale_hours * 60:
                    data_quality.append({
                        "incident_id": rid, "type": "stale_information", "source": "timestamp_monitor",
                        "reason": f"Report older than {self.stale_hours} hour(s) without update.",
                    })

            if cls["resource_requirements"]:
                resource_requests.append({
                    "incident_id": rid, "location": zone,
                    "resources": cls["resource_requirements"],
                })

            reasons = [f"Category={cat} (conf={cls['confidence']})"]
            if sev != "Unknown":
                reasons.append(f"severity={sev}")
            if cls["life_threatening_injury"]:
                reasons.append("life-threatening injury reported")
            elif injured:
                reasons.append("injury reported")
            if trapped_count > 0:
                reasons.append(f"{trapped_count} trapped person(s) reported")
            if cls["trapped_negated"]:
                reasons.append("trapped persons explicitly denied")
            if cls["injury_negated"]:
                reasons.append("injuries explicitly denied")
            if sat_overlap:
                reasons.append("overlaps Sentinel AOI (estimate only)")

            clusters[zone]["zone"] = zone
            clusters[zone]["count"] += 1
            if sev == "Critical" or cls["life_threatening_injury"]:
                clusters[zone]["critical"] += 1

            priority_queue.append({
                "incident_id": rid,
                "category": cat,
                "classification_confidence": cls["confidence"],
                "severity": sev,
                "priority_score": score,
                "latitude": lat,
                "longitude": lon,
                "zone": zone,
                "trapped_persons": trapped_count,
                "missing_persons": missing_count,
                "injuries_reported": injured,
                "resource_requirements": cls["resource_requirements"],
                "water_rescue_recommended": cls["water_rescue_recommended"],
                "satellite_aoi_overlap": sat_overlap,
                "satellite_disclaimer": sat_warning if sat_overlap else None,
                "verification_state": ver_state,
                "reasoning": "; ".join(reasons),
            })

        # Conflict detection: contradictory reports for same incident_id
        for rid, recs in reports_by_key.items():
            if len(recs) < 2:
                continue
            trapped_vals = {parse_non_negative_int(x.get("trapped_persons"), "trapped_persons", 0)[0] for x in recs}
            inj_vals = {bool(x.get("injuries_reported")) for x in recs}
            statuses = {str(x.get("status") or "").lower() for x in recs if x.get("status")}
            if len(trapped_vals) > 1 or len(inj_vals) > 1 or len(statuses) > 1:
                data_quality.append({
                    "incident_id": rid,
                    "type": "conflict",
                    "source": "multi_report_comparison",
                    "reason": f"Contradictory reports for {rid}: trapped={sorted(trapped_vals)}, injuries={sorted(inj_vals)}, statuses={sorted(statuses)}.",
                })
                for item in priority_queue:
                    if item["incident_id"] == rid:
                        item["verification_state"] = "conflicting"

        priority_queue.sort(key=lambda x: (-x["priority_score"], x["incident_id"]))

        # Thread-safe, non-double-allocating team recommendations
        with self._alloc_lock:
            available_pool: List[Dict[str, Any]] = []
            for t in teams:
                if not isinstance(t, dict):
                    continue
                st = str(t.get("status") or "unavailable").strip().lower()
                if st in ("available", "standby"):
                    available_pool.append(dict(t))

            suggested_team_ids = set()
            suggestions: List[Dict[str, Any]] = []
            for item in priority_queue:
                if item["category"] == "relief_resource_request":
                    suggestions.append({
                        "incident_id": item["incident_id"],
                        "recommended_capability": "food_and_resources_relief",
                        "recommendation_state": "routed_to_relief",
                        "suggested_team_id": None,
                        "suggested_team_name": None,
                        "assignment_state": "unassigned",
                        "autonomous_dispatch": False,
                        "requires_officer_approval": True,
                        "reasoning": "Relief resource request (e.g., drinking water/food); Rescue team not automatically recommended.",
                    })
                    continue

                best_team = None
                best_dist = None
                for t in available_pool:
                    tid = t.get("team_id")
                    if tid in suggested_team_ids:
                        continue
                    caps = [str(c).lower() for c in t.get("capabilities", [])]
                    if item["category"] not in caps and "general_rescue" not in caps:
                        continue
                    tlat = parse_optional_coord(t.get("latitude"), "team.latitude", -90.0, 90.0)
                    tlon = parse_optional_coord(t.get("longitude"), "team.longitude", -180.0, 180.0)
                    if item["latitude"] is not None and item["longitude"] is not None and tlat is not None and tlon is not None:
                        d = _haversine_km(item["latitude"], item["longitude"], tlat, tlon)
                        if best_dist is None or d < best_dist:
                            best_dist = d
                            best_team = t
                    elif best_team is None:
                        best_team = t

                if best_team is not None:
                    suggested_team_ids.add(best_team.get("team_id"))
                    suggestions.append({
                        "incident_id": item["incident_id"],
                        "recommended_capability": item["category"],
                        "recommendation_state": "suggested",
                        "assignment_state": "unassigned",
                        "suggested_team_id": best_team.get("team_id"),
                        "suggested_team_name": best_team.get("name"),
                        "approx_distance_km": round(best_dist, 1) if best_dist is not None else None,
                        "autonomous_dispatch": False,
                        "requires_officer_approval": True,
                        "reasoning": f"Matches '{item['category']}' with available team {best_team.get('name')}. Suggestion only; team is NOT reserved or dispatched.",
                    })
                else:
                    suggestions.append({
                        "incident_id": item["incident_id"],
                        "recommended_capability": item["category"],
                        "recommendation_state": "no_availability",
                        "assignment_state": "unassigned",
                        "suggested_team_id": None,
                        "suggested_team_name": None,
                        "approx_distance_km": None,
                        "autonomous_dispatch": False,
                        "requires_officer_approval": True,
                        "reasoning": f"No unallocated available team matches '{item['category']}'. Escalate to Administration.",
                    })

        # Team progress & blocked/unacknowledged tasks
        progress_counts: Dict[str, int] = defaultdict(int)
        pending_blocked: List[Dict[str, Any]] = []
        for u in updates:
            if not isinstance(u, dict):
                continue
            st = str(u.get("status") or "pending").lower()
            progress_counts[st] += 1
            if st in ("blocked", "delayed", "pending_ack", "unacknowledged"):
                pending_blocked.append(u)

        cluster_list = sorted(clusters.values(), key=lambda x: (-x["critical"], -x["count"]))
        summary_for_llm = {
            "incidents": len(priority_queue),
            "critical_zones": [c["zone"] for c in cluster_list if c["critical"] > 0][:5],
            "blocked_or_unacknowledged": len(pending_blocked),
            "conflicts": sum(1 for d in data_quality if d["type"] == "conflict"),
        }
        briefing = self._call_bedrock_briefing(summary_for_llm)
        is_mock = False
        if not briefing:
            is_mock = True
            briefing = (
                f"Analyzed {len(priority_queue)} incident(s) across {len(cluster_list)} zone(s) "
                f"(source: {data_source}). Pending/blocked updates: {len(pending_blocked)}. "
                f"Quality/conflict alerts: {len(data_quality)}. "
                "All team recommendations require authorized officer approval."
            )

        return RescueIntelligenceOutput(
            generated_at=self.now_dt.isoformat(),
            data_source=data_source,
            total_incidents_analyzed=len(priority_queue),
            priority_queue=priority_queue,
            incident_clusters=cluster_list,
            category_counts=dict(category_counts),
            resource_requests_summary=resource_requests,
            suggested_team_matches=suggestions,
            data_quality_and_conflicts=data_quality,
            team_progress_summary=dict(progress_counts),
            pending_or_blocked_tasks=pending_blocked,
            cross_department_requests=cross_dept,
            integration_warnings=warnings,
            operational_briefing=briefing,
            is_mock_ai=is_mock,
        )
