"""Output contract for AEGIS Security AI (decision support only).

Information labels used throughout the output:
  victim_reported | ai_detected | satellite_estimate | officially_confirmed | field_verified
Satellite observations are NEVER ground-truth and never change verification_state.
"""
from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List

PRIORITY_RANK = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
URGENCY_RANK = PRIORITY_RANK  # backwards-compatible alias

DISCLAIMER = (
    "AI-generated decision support only. It does not direct police or security personnel, does not "
    "declare any area safe, and satellite observations are estimates, not confirmed ground conditions. "
    "All decisions remain with authorized officers."
)


@dataclass
class SecurityIntelligenceOutput:
    generated_at: str
    input_source: str                      # "aegis_backend" | "client_supplied"
    sources: Dict[str, Any]                # per-source status: ok | empty | not_configured | error
    total_incidents_analyzed: int
    pending_and_unresolved: int
    incident_summaries: List[Dict[str, Any]]
    category_counts: Dict[str, int]
    location_summaries: List[Dict[str, Any]]
    repeated_reports: List[Dict[str, Any]]
    potentially_unsafe_areas: List[Dict[str, Any]]
    reported_road_blockages: List[Dict[str, Any]]
    evacuation_requirements: List[Dict[str, Any]]
    conflicting_or_outdated_alerts: List[Dict[str, Any]]
    field_verification_requirements: List[Dict[str, Any]]
    delayed_requests: List[Dict[str, Any]]
    cross_department_requests: List[Dict[str, Any]]
    cross_department_assistance: List[Dict[str, Any]]
    satellite_context: List[Dict[str, Any]]
    data_quality: List[Dict[str, Any]]
    situation_report: str
    sitrep_source: str = "rule_based"      # "rule_based" | "bedrock"
    sitrep_note: str = ""
    ai_generated: bool = True
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
