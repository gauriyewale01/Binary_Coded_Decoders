"""EventBridge / SQS handler for proactive AEGIS Victim AI suggestions."""
import json
from typing import Dict, Any

from app.ai.victim.models.schemas import AegisEvent
from app.ai.victim.services.assistant_engine import VictimAssistantEngine
from app.ai.victim.services.storage import get_store


def handle_event(raw_event: Dict[str, Any], engine=None, store=None) -> Dict[str, Any]:
    engine = engine or VictimAssistantEngine()
    store = store or get_store()

    detail = raw_event.get("detail", raw_event)
    if isinstance(detail, str):
        detail = json.loads(detail)

    evt = AegisEvent(
        event_id=detail["event_id"],
        event_type=detail["event_type"],
        victim_id=detail["victim_id"],
        timestamp=detail.get("timestamp", ""),
        incident_id=detail.get("incident_id"),
        hazard_type=detail.get("hazard_type"),
        report_status=detail.get("report_status"),
        submission_confirmed=detail.get("submission_confirmed", True),
        family_member_id=detail.get("family_member_id"),
        family_member_label=detail.get("family_member_label"),
        verification_status=detail.get("verification_status", "unverified"),
        authorized_data=detail.get("authorized_data", {}),
        language=detail.get("language", "en"),
    )
    if store.has_event(evt.victim_id, evt.event_id):
        return {"status": "duplicate_skipped", "event_id": evt.event_id}

    suggestion = engine.build_proactive_suggestion(evt)
    saved = store.save_suggestion(suggestion.to_dict())
    return {
        "status": "created" if saved else "duplicate_skipped",
        "suggestion": suggestion.to_dict(),
    }


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    return handle_event(event)
