"""Validated contracts and safe parsers for AEGIS Rescue AI."""
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple
import re

TEAM_STATES = (
    "available",
    "suggested",
    "assignment_pending_approval",
    "assigned",
    "acknowledged",
    "in_progress",
    "busy_deployed",
    "unavailable",
)

VERIFICATION_STATES = (
    "unverified",
    "pending_verification",
    "verified",
    "rejected",
    "conflicting",
)

URGENCY_RANK = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}

WORD_NUMBERS = {
    "zero": 0, "none": 0, "no one": 0, "nobody": 0,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


class ValidationError(ValueError):
    """Raised when incoming request data fails validation."""
    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.field = field


def parse_non_negative_int(value: Any, field_name: str, default: int = 0) -> Tuple[int, Optional[str]]:
    """Safely parse int, null, numeric string, or strings like '3 people'."""
    if value is None:
        return default, None
    if isinstance(value, bool):
        raise ValidationError(f"Invalid boolean for {field_name}; expected non-negative integer.", field=field_name)
    if isinstance(value, int):
        if value < 0:
            raise ValidationError(f"{field_name} cannot be negative ({value}).", field=field_name)
        return value, None
    if isinstance(value, float):
        if value < 0 or not value.is_integer():
            raise ValidationError(f"{field_name} must be a non-negative integer ({value}).", field=field_name)
        return int(value), None
    if isinstance(value, str):
        s = value.strip().lower()
        if not s:
            return default, None
        if s in WORD_NUMBERS:
            return WORD_NUMBERS[s], None
        m = re.match(r"^(-?\d+)\b", s)
        if m:
            num = int(m.group(1))
            if num < 0:
                raise ValidationError(f"{field_name} cannot be negative ({num}).", field=field_name)
            warning = None if s.isdigit() else f"Parsed numeric value {num} from string '{value}'"
            return num, warning
        raise ValidationError(f"Cannot parse integer from {field_name}: '{value}'.", field=field_name)
    raise ValidationError(f"Unsupported type for {field_name}: {type(value).__name__}.", field=field_name)


def parse_optional_coord(value: Any, field_name: str, min_val: float, max_val: float) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"Invalid coordinate type for {field_name}.", field=field_name)
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"Invalid coordinate value for {field_name}: '{value}'.", field=field_name)
    if not (min_val <= num <= max_val):
        raise ValidationError(f"{field_name} out of range [{min_val}, {max_val}]: {num}.", field=field_name)
    return num


def validate_payload(payload: Any) -> Dict[str, Any]:
    """Validate and normalize the Rescue AI analysis payload."""
    if not isinstance(payload, dict):
        raise ValidationError("Request payload must be a JSON object.")

    for key in ("victim_reports", "incidents", "rescue_teams", "operational_updates", "satellite_intelligence", "cross_department_requests"):
        if key in payload and payload[key] is not None and not isinstance(payload[key], list):
            raise ValidationError(f"Field '{key}' must be a list.", field=key)

    return {
        "victim_reports": payload.get("victim_reports") or payload.get("incidents") or [],
        "rescue_teams": payload.get("rescue_teams") or [],
        "operational_updates": payload.get("operational_updates") or [],
        "satellite_intelligence": payload.get("satellite_intelligence") or [],
        "cross_department_requests": payload.get("cross_department_requests") or [],
    }


@dataclass
class RescueIntelligenceOutput:
    generated_at: str
    data_source: str
    total_incidents_analyzed: int
    priority_queue: List[Dict[str, Any]]
    incident_clusters: List[Dict[str, Any]]
    category_counts: Dict[str, int]
    resource_requests_summary: List[Dict[str, Any]]
    suggested_team_matches: List[Dict[str, Any]]
    data_quality_and_conflicts: List[Dict[str, Any]]
    team_progress_summary: Dict[str, int]
    pending_or_blocked_tasks: List[Dict[str, Any]]
    cross_department_requests: List[Dict[str, Any]]
    integration_warnings: List[str]
    operational_briefing: str
    is_mock_ai: bool = True
    disclaimer: str = (
        "AI decision support only. Never autonomously dispatches teams or "
        "marks incidents as verified without authorized confirmation. "
        "Team suggestions do NOT reserve or assign teams."
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
