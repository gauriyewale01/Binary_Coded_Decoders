"""Response contracts for the AEGIS Administration AI module.

Verification levels used throughout the response:

- ``reported``: citizen SOS / incident report supplied by people or departments
- ``ai_detected``: AI-generated observation / consolidation (including this module)
- ``satellite_estimated``: Sentinel-1/2 derived estimate (never ground truth)
- ``officially_confirmed``: confirmed by an authorised administrative officer
- ``field_verified``: verified on the ground by a field team / officer

The original Gemini-generated contract fields are preserved so existing
clients do not break; new fields are additive.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

DEPARTMENTS = ("rescue", "medical", "food_resources", "security")

VERIFICATION_LEVELS = (
    "reported",
    "ai_detected",
    "satellite_estimated",
    "officially_confirmed",
    "field_verified",
)

SCHEMA_VERSION = "2.0"

DISCLAIMER = (
    "AI decision support only. This module never independently issues orders, "
    "assigns departments, dispatches teams or resources, or overrides authorised "
    "officers. All official decisions require authorised administrator approval. "
    "Satellite observations are estimates, not confirmed ground truth."
)


@dataclass
class AdminIntelligenceOutput:
    generated_at: str
    total_unique_incidents: int
    total_sos_reports: int
    unassigned_incidents: List[Dict[str, Any]]
    high_priority_incidents: List[Dict[str, Any]]
    location_summaries: List[Dict[str, Any]]
    department_summaries: Dict[str, Dict[str, Any]]
    pending_acknowledgements: List[Dict[str, Any]]
    delayed_or_overdue_tasks: List[Dict[str, Any]]
    shortages_overview: Dict[str, Any]
    unresolved_cross_department_requests: List[Dict[str, Any]]
    coordination_conflicts: List[Dict[str, Any]]
    satellite_summary: Dict[str, Any]
    data_freshness_and_gaps: List[Dict[str, Any]]
    suggested_department_recommendations: List[Dict[str, Any]]
    consolidated_situation_report: str
    is_mock_ai: bool = False
    disclaimer: str = DISCLAIMER

    # Additive fields (schema 2.0)
    schema_version: str = SCHEMA_VERSION
    data_status: str = "ok"
    sitrep_source: str = "deterministic"
    data_source: str = "supplied_payload"
    pii_redacted: bool = True
    incident_groups: List[Dict[str, Any]] = field(default_factory=list)
    duplicate_reports: List[Dict[str, Any]] = field(default_factory=list)
    incomplete_reports: List[Dict[str, Any]] = field(default_factory=list)
    priority_assessments: List[Dict[str, Any]] = field(default_factory=list)
    priority_config: Dict[str, Any] = field(default_factory=dict)
    tasks_overview: Dict[str, Any] = field(default_factory=dict)
    response_monitoring: Dict[str, Any] = field(default_factory=dict)
    stale_departments: List[str] = field(default_factory=list)
    cross_department_coordination: List[Dict[str, Any]] = field(default_factory=list)
    verification_summary: Dict[str, int] = field(default_factory=dict)
    unresolved_incidents: List[Dict[str, Any]] = field(default_factory=list)
    situation_report_sections: Dict[str, Any] = field(default_factory=dict)
    ignored_input_fields: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
