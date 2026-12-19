"""Data models and validation helpers for AEGIS Victim Proactive AI Assistant."""
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

ALLOWED_EVENT_TYPES = {
    "SOS_SUBMITTED",
    "SOS_FAILED",
    "REPORT_SUBMITTED",
    "REPORT_STATUS_CHANGED",
    "FAMILY_MEMBER_UPDATE",
    "FAMILY_LOCATION_UPDATED",
    "OFFICIAL_ALERT_ISSUED",
}

ALLOWED_LANGUAGES = {"en", "hi", "mr"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AegisEvent:
    event_id: str
    event_type: str
    victim_id: str
    timestamp: str = field(default_factory=utc_now_iso)
    incident_id: Optional[str] = None
    hazard_type: Optional[str] = None
    report_status: Optional[str] = None
    submission_confirmed: bool = True
    family_member_id: Optional[str] = None
    family_member_label: Optional[str] = None
    verification_status: str = "unverified"  # verified | unverified | awaiting_confirmation
    authorized_data: Dict[str, Any] = field(default_factory=dict)
    language: str = "en"

    def validate(self) -> None:
        if self.event_type not in ALLOWED_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type: {self.event_type}")
        if not self.event_id or not self.victim_id:
            raise ValueError("event_id and victim_id are required.")
        if self.language not in ALLOWED_LANGUAGES:
            self.language = "en"


@dataclass
class ProactiveSuggestion:
    suggestion_id: str
    victim_id: str
    trigger_event_id: str
    event_type: str
    category: str
    priority: str  # urgent | high | normal
    title: str
    message: str
    recommended_actions: List[str]
    precautions: List[str]
    verification_status: str
    language: str
    source_type: str  # official_instruction | verified_update | unverified_report | ai_guidance
    created_at: str = field(default_factory=utc_now_iso)
    read_status: bool = False
    is_mock_ai: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
