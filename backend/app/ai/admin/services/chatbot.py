"""Grounded Administration chatbot.

Answers are built deterministically from the authorised Administration AI
assessment (which is itself derived from authorised AEGIS snapshot data).
The chatbot never invents incidents, updates, resources or decisions and
explicitly reports missing, stale or unverified information. It also
refuses victim PII requests.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.admin.exceptions import ValidationError
from app.ai.admin.services.privacy import scrub_text

MAX_QUESTION_LENGTH = 1000

DEPARTMENT_KEYWORDS = {
    "rescue": ("rescue",),
    "medical": ("medical", "health", "hospital", "ambulance"),
    "food_resources": ("food", "water", "shelter", "relief", "ration", "food_resources", "food resources"),
    "security": ("security", "police", "law and order"),
}

PRIVACY_KEYWORDS = (
    "phone number",
    "mobile number",
    "contact number",
    "whatsapp",
    "aadhaar",
    "aadhar",
    "victim name",
    "victim's name",
    "victim phone",
    "victim's phone",
    "victim address",
    "email address",
    "personal information",
)


def _validate_question(question: Any) -> str:
    if not isinstance(question, str) or not question.strip():
        raise ValidationError(
            "Question must be a non-empty string",
            details=[{"field": "question", "issue": "must be a non-empty string"}],
        )
    cleaned = question.strip()
    if len(cleaned) > MAX_QUESTION_LENGTH:
        raise ValidationError(
            f"Question exceeds maximum length of {MAX_QUESTION_LENGTH} characters",
            details=[{"field": "question", "issue": f"must be <= {MAX_QUESTION_LENGTH} characters"}],
        )
    return cleaned


def _as_dict(intelligence: Any) -> Dict[str, Any]:
    if isinstance(intelligence, dict):
        return intelligence
    if hasattr(intelligence, "to_dict"):
        return intelligence.to_dict()
    return {}


class AdministrationChatbot:
    def answer(self, question: Any, intelligence: Any) -> Dict[str, Any]:
        cleaned_question = _validate_question(question)
        data = _as_dict(intelligence)
        lowered = cleaned_question.lower()

        gaps = data.get("data_freshness_and_gaps") or []
        gap_issues = [
            str(gap.get("issue"))
            for gap in gaps
            if isinstance(gap, dict) and gap.get("issue")
        ]
        data_status = data.get("data_status") or "unknown"

        # Refuse PII requests outright.
        if any(keyword in lowered for keyword in PRIVACY_KEYWORDS):
            return self._response(
                "Victim personal information (names, phone numbers, Aadhaar or contact details) "
                "is protected and is not available through this assistant.",
                intent="privacy_refusal",
                data=data,
                sources=[],
                gaps=gap_issues,
                grounded=True,
            )

        # Incident lookup by ID.
        known_ids = self._known_incident_ids(data)
        lookup_ids = self._extract_query_ids(cleaned_question, known_ids)
        if lookup_ids:
            answer, sources, found = self._answer_incident_lookup(lookup_ids, data)
            return self._response(answer, "incident_lookup", data, sources, gap_issues, grounded=found)

        if any(word in lowered for word in ("hello", "hi ", "hey", "what can you", "help", "capabilities")):
            return self._response(self._help_answer(data), "help", data, ["data_status"], gap_issues)

        if self._is_shortage_question(lowered):
            answer, sources = self._answer_shortages(data)
            return self._response(answer, "shortages", data, sources, gap_issues)

        if self._is_priority_question(lowered):
            answer, sources = self._answer_priority(data)
            return self._response(answer, "priority", data, sources, gap_issues)

        if self._is_monitoring_question(lowered):
            answer, sources = self._answer_monitoring(data)
            return self._response(answer, "response_monitoring", data, sources, gap_issues)

        if self._is_recommendation_question(lowered):
            answer, sources = self._answer_recommendations(data)
            return self._response(answer, "recommendations", data, sources, gap_issues)

        if self._is_satellite_question(lowered):
            answer, sources = self._answer_satellite(data)
            return self._response(answer, "satellite", data, sources, gap_issues)

        if self._is_conflict_question(lowered):
            answer, sources = self._answer_conflicts(data)
            return self._response(answer, "conflicts", data, sources, gap_issues)

        if self._is_location_question(lowered):
            answer, sources = self._answer_locations(data)
            return self._response(answer, "locations", data, sources, gap_issues)

        if self._is_verification_question(lowered):
            answer, sources = self._answer_verification(data)
            return self._response(answer, "verification", data, sources, gap_issues)

        if self._is_department_question(lowered):
            answer, sources = self._answer_departments(lowered, data)
            return self._response(answer, "departments", data, sources, gap_issues)

        if self._is_gap_question(lowered):
            answer, sources = self._answer_gaps(data)
            return self._response(answer, "data_gaps", data, sources, gap_issues)

        if self._is_summary_question(lowered):
            answer, sources = self._answer_summary(data)
            return self._response(answer, "summary", data, sources, gap_issues)

        return self._response(
            "I don't have authorised data to answer that question. I can answer questions about "
            "the current situation report, priority incidents, unassigned incidents, department "
            "recommendations, department update freshness, shortages, pending acknowledgements, "
            "delayed tasks, conflicts and satellite estimates. "
            + self._gap_suffix(gap_issues),
            "unknown",
            data,
            [],
            gap_issues,
            grounded=False,
        )

    # -- helpers ------------------------------------------------------------
    def _response(
        self,
        answer: str,
        intent: str,
        data: Dict[str, Any],
        sources: List[str],
        gaps: List[str],
        *,
        grounded: bool = True,
    ) -> Dict[str, Any]:
        prefix = ""
        if data.get("is_mock_ai"):
            prefix += (
                "WARNING: The data supplied to this assistant is marked as mock/demo data, "
                "not live operational data. "
            )
        if data.get("data_status") == "no_data":
            prefix += "No operational data is currently available. "
        final_answer = scrub_text(prefix + answer).strip()
        return {
            "answer": final_answer,
            "intent": intent,
            "grounded": grounded,
            "data_status": data.get("data_status"),
            "generated_at": data.get("generated_at"),
            "data_gaps": gaps[:5],
            "sources": sources,
            "disclaimer": data.get("disclaimer")
            or "AI decision support only; requires authorised officer review.",
        }

    def _gap_suffix(self, gaps: List[str]) -> str:
        if not gaps:
            return ""
        return "Data gaps to note: " + "; ".join(gaps[:3]) + "."

    @staticmethod
    def _no_data(data: Dict[str, Any]) -> bool:
        return data.get("data_status") == "no_data"

    def _help_answer(self, data: Dict[str, Any]) -> str:
        return (
            "I answer only from the authorised AEGIS Administration AI assessment: situation summary, "
            "priority incidents with evidence, unassigned incidents, department suggestions (never "
            "auto-assignments), department update freshness, response monitoring, shortages, conflicts "
            f"and satellite estimates. Current data coverage status: {data.get('data_status', 'unknown')}."
        )

    @staticmethod
    def _known_incident_ids(data: Dict[str, Any]) -> List[str]:
        ids = set()
        for key in (
            "unassigned_incidents",
            "high_priority_incidents",
            "priority_assessments",
            "suggested_department_recommendations",
        ):
            for item in data.get(key) or []:
                if isinstance(item, dict) and isinstance(item.get("incident_id"), str):
                    ids.add(item["incident_id"])
        for group in data.get("incident_groups") or []:
            if isinstance(group, dict):
                for iid in group.get("incident_ids") or []:
                    if isinstance(iid, str):
                        ids.add(iid)
        return sorted(ids)

    def _extract_query_ids(self, question: str, known_ids: List[str]) -> List[str]:
        lowered = question.lower()
        found = []
        for iid in known_ids:
            if iid.lower() in lowered:
                found.append(iid)
        matches = re.findall(r"\b[A-Z]{2,10}-[A-Z0-9-]*\d[A-Z0-9-]*\b", question.upper())
        for match in matches:
            if match not in found:
                found.append(match)
        return found[:5]

    def _answer_incident_lookup(self, ids: List[str], data: Dict[str, Any]) -> Tuple[str, List[str], bool]:
        if self._no_data(data):
            return (
                "No operational data is available, so I cannot confirm any incident details. "
                "I will not guess.",
                [],
                False,
            )
        assessments = {
            a.get("incident_id"): a for a in data.get("priority_assessments") or [] if isinstance(a, dict)
        }
        unassigned = {
            i.get("incident_id"): i for i in data.get("unassigned_incidents") or [] if isinstance(i, dict)
        }
        recommendations = {
            r.get("incident_id"): r
            for r in data.get("suggested_department_recommendations") or []
            if isinstance(r, dict)
        }
        groups_by_incident: Dict[str, Dict[str, Any]] = {}
        for group in data.get("incident_groups") or []:
            if isinstance(group, dict):
                for iid in group.get("incident_ids") or []:
                    groups_by_incident[iid] = group
        conflicts = [
            c for c in data.get("coordination_conflicts") or []
            if isinstance(c, dict)
            and (c.get("incident_id") in ids or set(c.get("incident_ids") or []) & set(ids))
        ]

        lines: List[str] = []
        found_any = False
        for iid in ids:
            assessment = assessments.get(iid)
            recommendation = recommendations.get(iid)
            if not assessment and iid not in unassigned and not recommendation and iid not in groups_by_incident:
                lines.append(
                    f"No incident with ID {iid} exists in the current authorised data; I will not invent details for it."
                )
                continue
            found_any = True
            parts = [f"{iid}:"]
            if assessment:
                parts.append(
                    f"priority {assessment.get('priority_level')} (score {assessment.get('priority_score')}/100, "
                    f"reported severity {assessment.get('reported_severity')}, location {assessment.get('location')})."
                )
                parts.append(str(assessment.get("explanation") or ""))
            if recommendation:
                suggested = recommendation.get("suggested_departments") or []
                parts.append(
                    "Department suggestions: "
                    + (", ".join(suggested) if suggested else "insufficient information to suggest")
                    + " (AI suggestions only; nothing assigned — officer approval required)."
                )
            if iid in groups_by_incident:
                group = groups_by_incident[iid]
                parts.append(
                    f"Grouped in {group.get('group_id')} with {group.get('report_count')} report(s) at {group.get('location')}."
                )
            lines.append(" ".join(parts))
        if conflicts:
            lines.append(
                f"{len(conflicts)} conflict notice(s) involve these incident(s); review required."
            )
        return " ".join(lines), ["priority_assessments", "suggested_department_recommendations", "incident_groups"], found_any

    def _is_summary_question(self, q: str) -> bool:
        return any(
            kw in q
            for kw in ("summary", "situation report", "sitrep", "overview", "briefing", "what is happening", "status of incidents")
        )

    def _answer_summary(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        report = data.get("consolidated_situation_report")
        if not isinstance(report, str) or not report.strip():
            return (
                "No consolidated situation report is available in the current data; I cannot generate one without authorised data.",
                [],
            )
        return report, ["consolidated_situation_report"]

    def _is_priority_question(self, q: str) -> bool:
        return any(kw in q for kw in ("priority", "high priority", "urgent", "risk", "most critical", "critical incidents"))

    def _answer_priority(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so no priority assessment can be made.", []
        items = data.get("high_priority_incidents") or []
        config = data.get("priority_config") or {}
        if not items:
            return (
                "No incidents meet the configured high/critical priority thresholds in the current data. "
                "This reflects the configured criteria, not a guarantee that the situation is safe.",
                ["high_priority_incidents", "priority_config"],
            )
        lines = []
        for item in items[:5]:
            lines.append(
                f"{item.get('incident_id')} at {item.get('location')}: {item.get('priority_level')} "
                f"(score {item.get('priority_score')}/100). {item.get('explanation')} "
                f"Verification: {item.get('verification_level')}."
            )
        thresholds = config.get("thresholds", {})
        footer = (
            f"Configured thresholds: high >= {thresholds.get('high')}, critical >= {thresholds.get('critical')}. "
            "These are AI decision-support assessments with evidence; the authorised officer decides priority."
        )
        return " ".join(lines) + " " + footer, ["high_priority_incidents", "priority_config"]

    def _is_recommendation_question(self, q: str) -> bool:
        return any(
            kw in q
            for kw in (
                "recommend",
                "which department",
                "what department",
                "departments needed",
                "department needed",
                "unassigned",
                "not assigned",
                "assignment",
            )
        )

    def _answer_recommendations(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so no department suggestions can be made.", []
        unassigned = data.get("unassigned_incidents") or []
        recommendations = data.get("suggested_department_recommendations") or []
        lines = []
        if unassigned:
            lines.append(
                f"{len(unassigned)} unassigned incident(s): "
                + ", ".join(str(u.get("incident_id")) for u in unassigned[:10])
                + "."
            )
        else:
            lines.append("No unassigned unresolved incidents are recorded in the current data.")
        if recommendations:
            for rec in recommendations[:10]:
                suggested = rec.get("suggested_departments") or []
                if suggested:
                    coords = rec.get("coordination_requirements") or []
                    coord_text = (
                        " Coordination needed: "
                        + "; ".join(c.get("reason", "") for c in coords)
                        if coords
                        else ""
                    )
                    lines.append(
                        f"{rec.get('incident_id')}: suggested {', '.join(suggested)} — {rec.get('reasoning')}"
                        f"{coord_text}"
                    )
                else:
                    lines.append(f"{rec.get('incident_id')}: insufficient information to recommend a department.")
        lines.append("These are AI suggestions only; no department has been assigned or notified by the assistant.")
        return " ".join(lines), ["unassigned_incidents", "suggested_department_recommendations"]

    def _is_monitoring_question(self, q: str) -> bool:
        return any(
            kw in q
            for kw in (
                "pending",
                "acknowledg",
                "delayed",
                "overdue",
                "blocked",
                "task",
                "stale department",
                "stale update",
                "which department is stale",
                "has not updated",
                "haven't updated",
                "not submitted",
                "unresolved incident",
                "incomplete",
            )
        )

    def _answer_monitoring(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so response monitoring cannot be assessed.", []
        monitoring = data.get("response_monitoring") or {}
        stale = monitoring.get("stale_departments") or []
        unavailable = monitoring.get("unavailable_departments") or []
        pending = data.get("pending_acknowledgements") or []
        delayed = data.get("delayed_or_overdue_tasks") or []
        blocked = (data.get("tasks_overview") or {}).get("blocked_tasks") or []
        parts = [
            f"Pending acknowledgements: {monitoring.get('pending_acknowledgements_count', len(pending))}"
            + (
                f" ({monitoring.get('stale_pending_acknowledgements_count')} stale)"
                if monitoring.get("stale_pending_acknowledgements_count")
                else ""
            )
            + ".",
            f"Delayed/overdue tasks: {monitoring.get('delayed_or_overdue_tasks_count', len(delayed))}; "
            f"blocked tasks: {monitoring.get('blocked_tasks_count', len(blocked))}.",
            "Unresolved incidents: "
            f"{monitoring.get('unresolved_incidents_count', len(data.get('unresolved_incidents') or []))}; "
            f"incomplete reports: {monitoring.get('incomplete_reports_count', len(data.get('incomplete_reports') or []))}.",
            (
                "Departments with stale updates: " + ", ".join(stale) + "."
                if stale
                else "No connected department update is currently flagged stale."
            ),
            (
                "Departments with no connected output (status unknown, not zero): "
                + ", ".join(unavailable)
                + "."
                if unavailable
                else "All four department modules have connected output."
            ),
        ]
        return " ".join(parts), ["response_monitoring", "pending_acknowledgements", "delayed_or_overdue_tasks"]

    def _is_satellite_question(self, q: str) -> bool:
        return any(kw in q for kw in ("satellite", "sentinel", "imagery", "estimate"))

    def _answer_satellite(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        summary = data.get("satellite_summary") or {}
        items = summary.get("items") or []
        notice = (
            "Satellite observations are estimates only, not confirmed ground truth, and require field verification. "
        )
        if not items:
            return (
                notice
                + "No satellite intelligence is available in the current data. I cannot invent satellite findings.",
                ["satellite_summary"],
            )
        lines = [
            notice
            + f"{len(items)} satellite estimate(s) available (basis: satellite_estimated): "
            + "; ".join(
                f"{item.get('sensor', 'unknown sensor')} confidence {item.get('confidence', 'unknown')}"
                + (f" bbox {item.get('bbox_wgs84')}" if item.get("bbox_wgs84") else "")
                for item in items[:5]
            )
            + "."
        ]
        if summary.get("invalid_items_count"):
            lines.append(f"{summary.get('invalid_items_count')} satellite item(s) were invalid and ignored.")
        return " ".join(lines), ["satellite_summary"]

    def _is_conflict_question(self, q: str) -> bool:
        return any(kw in q for kw in ("conflict", "duplicate", "discrepancy", "mismatch"))

    def _answer_conflicts(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so conflict detection has not run on any reports.", []
        conflicts = data.get("coordination_conflicts") or []
        duplicates = data.get("duplicate_reports") or []
        lines = [f"{len(conflicts)} conflict/advisory notice(s) and {len(duplicates)} duplicate notice(s) recorded."]
        for conflict in conflicts[:5]:
            lines.append(
                f"- {conflict.get('type')}: {conflict.get('note') or conflict.get('incident_id') or conflict.get('location')}"
            )
        for duplicate in duplicates[:5]:
            lines.append(f"- {duplicate.get('type')}: {duplicate.get('incident_id') or duplicate.get('incident_ids')}")
        return " ".join(lines), ["coordination_conflicts", "duplicate_reports"]

    def _is_location_question(self, q: str) -> bool:
        return any(kw in q for kw in ("location", "area", "where", "affected", "affected areas"))

    def _answer_locations(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so no affected areas can be reported.", []
        locations = data.get("location_summaries") or []
        if not locations:
            return "No location summaries are available in the current data.", ["location_summaries"]
        lines = []
        for loc in locations[:10]:
            lines.append(
                f"{loc.get('location')}: {loc.get('count')} incident(s), {loc.get('critical')} reported critical, "
                f"{loc.get('high_priority_count')} high/critical priority (AI assessment), "
                f"{loc.get('unassigned_count')} unassigned."
            )
        return " ".join(lines), ["location_summaries"]

    def _is_verification_question(self, q: str) -> bool:
        return any(kw in q for kw in ("verification", "verified", "confirmed", "field verified", "how many incidents", "sos count", "sos report"))

    def _answer_verification(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        verification = data.get("verification_summary") or {}
        by_basis = verification.get("incidents_by_basis") or {}
        return (
            f"Unique incidents: {data.get('total_unique_incidents', 0)}; unique SOS reports: {data.get('total_sos_reports', 0)}. "
            f"Incidents by verification basis — reported: {by_basis.get('reported', 0)}, "
            f"officially confirmed: {by_basis.get('officially_confirmed', 0)}, "
            f"field verified: {by_basis.get('field_verified', 0)}, "
            f"AI-detected: {by_basis.get('ai_detected', 0)}, "
            f"satellite estimated observations: {verification.get('satellite_estimated_observations', 0)}. "
            "AI-detected consolidations are not official confirmations; satellite estimates are not ground truth.",
            ["total_unique_incidents", "total_sos_reports", "verification_summary"],
        )

    def _is_shortage_question(self, q: str) -> bool:
        return any(kw in q for kw in ("shortage", "shortages", "resource", "shortage overview", "lack of", "short of"))

    def _answer_shortages(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        if self._no_data(data):
            return "No operational data is available, so shortages are unknown.", []
        overview = data.get("shortages_overview") or {}
        coverage = overview.get("coverage") or {}
        parts = []
        for label, count_key, dept in (
            ("Food/resource shortages", "food_resource_shortages_count", "food_resources"),
            ("Medical resource shortages", "medical_resource_shortages_count", "medical"),
            ("Rescue blocked tasks", "rescue_blocked_tasks_count", "rescue"),
        ):
            if coverage.get(dept) == "unavailable":
                parts.append(f"{label}: unknown (department module not connected — not zero).")
            else:
                parts.append(f"{label}: {overview.get(count_key, 0)}.")
        return " ".join(parts), ["shortages_overview"]

    def _is_department_question(self, q: str) -> bool:
        if any(kw in q for kw in ("department", "departments", "update", "updated")):
            return True
        return any(kw in q for dept_words in DEPARTMENT_KEYWORDS.values() for kw in dept_words)

    def _answer_departments(self, q: str, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        summaries = data.get("department_summaries") or {}
        if not summaries:
            return "No department outputs are available in the current data.", ["department_summaries"]
        requested = [
            dept for dept, words in DEPARTMENT_KEYWORDS.items() if any(word in q for word in words)
        ]
        keys = requested or list(summaries.keys())
        lines = []
        for dept in keys:
            info = summaries.get(dept)
            if not isinstance(info, dict):
                continue
            if info.get("status") == "unavailable":
                lines.append(f"{dept.replace('_', ' ')}: unavailable (module not connected; status unknown).")
            else:
                lines.append(
                    f"{dept.replace('_', ' ')}: {info.get('freshness', 'unknown')} update at "
                    f"{info.get('generated_at') or 'unknown time'}; summary: {info.get('summary') or 'no summary text'}."
                )
        if not lines:
            return "No matching department information is available in the current data.", ["department_summaries"]
        return " ".join(lines), ["department_summaries"]

    def _is_gap_question(self, q: str) -> bool:
        return any(kw in q for kw in ("gap", "missing", "outdated", "stale", "fresh", "reliable", "data quality", "coverage"))

    def _answer_gaps(self, data: Dict[str, Any]) -> Tuple[str, List[str]]:
        gaps = data.get("data_freshness_and_gaps") or []
        status = data.get("data_status", "unknown")
        stale = data.get("stale_departments") or []
        if not gaps and not stale:
            return f"Data coverage status is {status}; no data gaps are recorded in the current assessment.", ["data_freshness_and_gaps"]
        lines = [f"Data coverage status: {status}."]
        if stale:
            lines.append("Stale departments: " + ", ".join(stale) + ".")
        for gap in gaps[:8]:
            if isinstance(gap, dict):
                lines.append(f"- {gap.get('module')}: {gap.get('issue')}")
        return " ".join(lines), ["data_freshness_and_gaps", "stale_departments"]
