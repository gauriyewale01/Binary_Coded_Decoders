"""Event → proactive suggestion helper for the Victim Proactive AI Assistant."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from .services.assistant_engine import VictimAssistantEngine
from .services.storage import BaseStore
from .models.schemas import AegisEvent
from .store import PostgresStore

logger = logging.getLogger("aegis.ai.victim")


def handle_event(raw_event: Dict[str, Any], engine=None, store: Optional[BaseStore] = None) -> Dict[str, Any]:
    engine = engine or VictimAssistantEngine()
    store = store or PostgresStore()
    detail = raw_event.get("detail", raw_event)
    evt = AegisEvent(
        event_id=detail["event_id"],
        event_type=detail["event_type"],
        victim_id=detail["victim_id"],
        timestamp=detail.get("timestamp") or "",
        incident_id=detail.get("incident_id"),
        hazard_type=detail.get("hazard_type"),
        report_status=detail.get("report_status"),
        submission_confirmed=detail.get("submission_confirmed", True),
        family_member_id=detail.get("family_member_id"),
        family_member_label=detail.get("family_member_label"),
        verification_status=detail.get("verification_status", "unverified"),
        authorized_data=detail.get("authorized_data") or {},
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


def trigger_event_quietly(victim_id: Optional[str], event_type: str, event_id: str, **fields: Any) -> None:
    """Create a proactive suggestion after a citizen action; never raises."""
    if not victim_id:
        return
    try:
        from ...db import get_connection

        with get_connection() as conn:
            user = conn.execute("SELECT id FROM users WHERE id=%s", (victim_id,)).fetchone()
        if not user:
            return
        payload = {"event_id": event_id, "event_type": event_type, "victim_id": victim_id, **fields}
        handle_event(payload)
    except Exception:  # noqa: BLE001 - proactive suggestions must never break the main request
        logger.exception("victim assistant event hook failed event_type=%s", event_type)
