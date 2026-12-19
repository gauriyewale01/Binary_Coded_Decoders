"""FastAPI routers that expose the six integrated AEGIS AI modules.

All routes live under the main API prefix ``/api/v1`` and use the shared
authentication / department permissions from ``app.auth``. Each module analyses
live data built from the AEGIS PostgreSQL database by ``app.ai.snapshots``.
AI modules are decision support only: no route dispatches, approves or assigns.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..auth import (
    Principal,
    assert_department,
    current_principal,
)
from ..db import get_connection
from . import snapshots

logger = logging.getLogger("aegis.ai")

# ---------------------------------------------------------------------------
# Administration AI  (/api/v1/admin/ai/*)
# ---------------------------------------------------------------------------
admin_ai_router = APIRouter(prefix="/api/v1/admin/ai", tags=["Administration AI"])


class AdminChatIn(BaseModel):
    question: str


def _admin_error(exc: Any) -> JSONResponse:
    return JSONResponse(
        status_code=getattr(exc, "status_code", 500),
        content={
            "success": False,
            "error": getattr(exc, "message", str(exc)),
            "code": getattr(exc, "code", "ERROR"),
            "details": getattr(exc, "details", []),
        },
    )


def _food_error(exc: Any) -> JSONResponse:
    return JSONResponse(
        status_code=getattr(exc, "status_code", 500),
        content={
            "success": False,
            "error": getattr(exc, "message", str(exc)),
            "code": getattr(exc, "code", "ERROR"),
            "details": getattr(exc, "details", []),
        },
    )


def _admin_dependency(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.is_service:
        raise HTTPException(403, "Service principals cannot access Administration AI.")
    if not principal.is_administration:
        raise HTTPException(403, "Administration AI requires an Administration department login.")
    return principal


def _admin_settings():
    from .admin.config import Settings

    return Settings.from_env()


def _admin_analyze(snapshot: Dict[str, Any], principal: Principal):
    from .admin.services.analyzer import AdministrationAIAnalyzer

    settings = _admin_settings()
    redact = True
    if settings.expose_victim_pii and principal.is_admin:
        redact = False
    return AdministrationAIAnalyzer(settings=settings).analyze(snapshot, redact_pii=redact)


@admin_ai_router.get("/summary")
def admin_ai_summary(principal: Principal = Depends(_admin_dependency)):
    from .admin.exceptions import AdminAIError
    from .admin.models.contracts import SCHEMA_VERSION

    try:
        with get_connection() as conn:
            snapshot = snapshots.build_admin_snapshot(conn)
        output = _admin_analyze(snapshot, principal)
        payload = output.to_dict()
        return {
            "success": True,
            "intelligence": payload,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": payload.get("generated_at"),
                "data_source": payload.get("data_source"),
                "data_source_detail": "aegis_postgresql",
            },
        }
    except AdminAIError as exc:
        return _admin_error(exc)
    except HTTPException:
        raise
    except Exception:
        logger.exception("admin ai summary failed")
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": "Administration AI could not read AEGIS data. Check database connectivity.",
                "code": "DATA_SOURCE_UNAVAILABLE",
                "details": [],
            },
        )


@admin_ai_router.post("/consolidate")
def admin_ai_consolidate(payload: Dict[str, Any], principal: Principal = Depends(_admin_dependency)):
    from .admin.exceptions import AdminAIError, ValidationError
    from .admin.models.contracts import SCHEMA_VERSION

    try:
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a JSON object")
        output = _admin_analyze(payload, principal)
        data = output.to_dict()
        return {
            "success": True,
            "intelligence": data,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": data.get("generated_at"),
                "data_source": data.get("data_source"),
            },
        }
    except AdminAIError as exc:
        return _admin_error(exc)


@admin_ai_router.post("/chat")
def admin_ai_chat(body: AdminChatIn, principal: Principal = Depends(_admin_dependency)):
    from .admin.exceptions import AdminAIError
    from .admin.models.contracts import SCHEMA_VERSION
    from .admin.services.chatbot import AdministrationChatbot

    try:
        if not body.question or not body.question.strip():
            from .admin.exceptions import ValidationError

            raise ValidationError("Field 'question' is required", details=[{"field": "question", "issue": "is required"}])
        with get_connection() as conn:
            snapshot = snapshots.build_admin_snapshot(conn)
        output = _admin_analyze(snapshot, principal)
        data = output.to_dict()
        answer = AdministrationChatbot().answer(body.question, data)
        return {
            "success": True,
            "answer": answer["answer"],
            "chat": answer,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": data.get("generated_at"),
                "data_source": data.get("data_source"),
            },
        }
    except AdminAIError as exc:
        return _admin_error(exc)


# ---------------------------------------------------------------------------
# Food & Resources AI  (/api/v1/resources/ai/*)
# ---------------------------------------------------------------------------
food_ai_router = APIRouter(prefix="/api/v1/resources/ai", tags=["Food & Resources AI"])


class FoodChatIn(BaseModel):
    question: str


def _food_dependency(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.is_service:
        raise HTTPException(403, "Service principals cannot access Food & Resources AI.")
    assert_department(principal, "food-resources")
    return principal


def _food_analyze(snapshot: Dict[str, Any]):
    from .food.services.analyzer import FoodResourcesAnalyzer

    return FoodResourcesAnalyzer().analyze(snapshot, redact_sensitive=True)


@food_ai_router.get("/summary")
def food_ai_summary(principal: Principal = Depends(_food_dependency)):
    from .food.exceptions import FoodResourcesAIError
    from .food.models.contracts import SCHEMA_VERSION

    try:
        with get_connection() as conn:
            snapshot = snapshots.build_food_snapshot(conn)
        output = _food_analyze(snapshot)
        payload = output.to_dict()
        return {
            "success": True,
            "analysis": payload,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": payload.get("generated_at"),
                "data_source": payload.get("data_source"),
                "data_source_detail": "aegis_postgresql",
            },
        }
    except FoodResourcesAIError as exc:
        return _food_error(exc)
    except HTTPException:
        raise
    except Exception:
        logger.exception("food resources ai summary failed")
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": "Food & Resources AI could not read AEGIS data. Check database connectivity.",
                "code": "DATA_SOURCE_UNAVAILABLE",
                "details": [],
            },
        )


@food_ai_router.post("/analyze")
def food_ai_analyze(payload: Dict[str, Any], principal: Principal = Depends(_food_dependency)):
    from .food.exceptions import FoodResourcesAIError
    from .food.models.contracts import SCHEMA_VERSION

    try:
        output = _food_analyze(payload)
        data = output.to_dict()
        return {
            "success": True,
            "analysis": data,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": data.get("generated_at"),
                "data_source": data.get("data_source"),
            },
        }
    except FoodResourcesAIError as exc:
        return _food_error(exc)


@food_ai_router.post("/chat")
def food_ai_chat(body: FoodChatIn, principal: Principal = Depends(_food_dependency)):
    from .food.exceptions import FoodResourcesAIError
    from .food.models.contracts import SCHEMA_VERSION
    from .food.services.chatbot import FoodResourcesChatbot

    try:
        from .food.config import Settings as FoodSettings

        food_settings = FoodSettings.from_env()
        chatbot = FoodResourcesChatbot()
        question = chatbot.validate_question(body.question, max_chars=food_settings.max_question_chars)
        with get_connection() as conn:
            snapshot = snapshots.build_food_snapshot(conn)
        output = _food_analyze(snapshot)
        data = output.to_dict()
        chat = chatbot.answer(question, data, max_chars=food_settings.max_question_chars)
        return {
            "success": True,
            "answer": chat["answer"],
            "chat": chat,
            "meta": {
                "schema_version": SCHEMA_VERSION,
                "generated_at": data.get("generated_at"),
                "data_source": data.get("data_source"),
            },
        }
    except FoodResourcesAIError as exc:
        return _food_error(exc)


# ---------------------------------------------------------------------------
# Rescue AI  (/api/v1/rescue/ai/*)
# ---------------------------------------------------------------------------
rescue_ai_router = APIRouter(prefix="/api/v1/rescue/ai", tags=["Rescue AI"])


def _rescue_dependency(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.is_service:
        raise HTTPException(403, "Service principals cannot access Rescue AI.")
    assert_department(principal, "rescue")
    return principal


@rescue_ai_router.get("/summary")
def rescue_ai_summary(principal: Principal = Depends(_rescue_dependency)):
    from .rescue.models.contracts import ValidationError
    from .rescue.services.analyzer import RescueAIAnalyzer

    try:
        with get_connection() as conn:
            snapshot = snapshots.build_rescue_snapshot(conn)
        output = RescueAIAnalyzer().analyze(snapshot, data_source="aegis_postgresql")
        return {"success": True, "intelligence": output.to_dict()}
    except ValidationError as exc:
        return JSONResponse(status_code=400, content={"success": False, "error": exc.message, "field": exc.field})
    except HTTPException:
        raise
    except Exception:
        logger.exception("rescue ai summary failed")
        return JSONResponse(
            status_code=503,
            content={"success": False, "error": "Rescue AI could not read AEGIS data. Check database connectivity."},
        )


@rescue_ai_router.post("/analyze")
def rescue_ai_analyze(payload: Dict[str, Any], principal: Principal = Depends(_rescue_dependency)):
    from .rescue.models.contracts import ValidationError
    from .rescue.services.analyzer import RescueAIAnalyzer

    try:
        if not isinstance(payload, dict):
            raise ValidationError("Request payload must be a JSON object.")
        output = RescueAIAnalyzer().analyze(payload, data_source="client_supplied")
        return {"success": True, "intelligence": output.to_dict()}
    except ValidationError as exc:
        return JSONResponse(status_code=400, content={"success": False, "error": exc.message, "field": exc.field})


# ---------------------------------------------------------------------------
# Security AI  (/api/v1/security/ai/*)
# ---------------------------------------------------------------------------
security_ai_router = APIRouter(prefix="/api/v1/security/ai", tags=["Security AI"])


def _security_dependency(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.is_service:
        raise HTTPException(403, "Service principals cannot access Security AI.")
    assert_department(principal, "security")
    return principal


def _security_response(body: Dict[str, Any], status: int = 200) -> JSONResponse:
    body = dict(body, requestId=str(uuid4()))
    return JSONResponse(status_code=status, content=body)


@security_ai_router.get("/summary")
def security_ai_summary(principal: Principal = Depends(_security_dependency)):
    from .security.services.analyzer import SecurityAIAnalyzer

    try:
        with get_connection() as conn:
            snapshot = snapshots.build_security_snapshot(conn)
        output = SecurityAIAnalyzer().analyze(
            snapshot,
            input_source="aegis_database",
            sources={"database": {"status": "ok", "detail": "aegis_postgresql"}},
        )
        return _security_response({"success": True, "intelligence": output.to_dict()})
    except HTTPException:
        raise
    except Exception:
        logger.exception("security ai summary failed")
        return JSONResponse(
            status_code=503,
            content={"success": False, "error": "Security AI could not read AEGIS data.", "requestId": str(uuid4())},
        )


@security_ai_router.post("/analyze")
def security_ai_analyze(payload: Dict[str, Any], principal: Principal = Depends(_security_dependency)):
    from .security.services.analyzer import SecurityAIAnalyzer

    try:
        if not isinstance(payload, dict):
            return _security_response({"success": False, "error": "JSON body must be an object"}, 400)
        output = SecurityAIAnalyzer().analyze(payload, input_source="client_supplied")
        return _security_response({"success": True, "intelligence": output.to_dict()})
    except Exception:
        logger.exception("security ai analyze failed")
        return _security_response({"success": False, "error": "Internal error"}, 500)


# ---------------------------------------------------------------------------
# Victim Proactive AI Assistant  (/api/v1/victim/assistant/*)
# ---------------------------------------------------------------------------
victim_ai_router = APIRouter(prefix="/api/v1/victim/assistant", tags=["Victim AI Assistant"])


class VictimChatIn(BaseModel):
    message: str
    language: str = "en"


class SuggestionReadIn(BaseModel):
    suggestion_id: str


class VictimEventIn(BaseModel):
    event_id: str
    event_type: str
    victim_id: str
    timestamp: str = ""
    incident_id: str | None = None
    hazard_type: str | None = None
    report_status: str | None = None
    submission_confirmed: bool = True
    family_member_id: str | None = None
    family_member_label: str | None = None
    verification_status: str = "unverified"
    authorized_data: Dict[str, Any] = {}
    language: str = "en"


def _victim_user(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.is_service or not principal.user_id:
        raise HTTPException(403, "A signed-in user account is required.")
    return principal


@victim_ai_router.get("/suggestions")
def victim_suggestions(principal: Principal = Depends(_victim_user)):
    from .victim.store import PostgresStore

    try:
        return {"success": True, "suggestions": PostgresStore().list_suggestions(principal.user_id)}
    except HTTPException:
        raise
    except Exception:
        logger.exception("victim suggestions failed")
        raise HTTPException(503, "Victim assistant storage is unavailable.") from None


@victim_ai_router.post("/suggestions/read")
def victim_mark_read(body: SuggestionReadIn, principal: Principal = Depends(_victim_user)):
    from .victim.store import PostgresStore

    if not body.suggestion_id.strip():
        raise HTTPException(422, "suggestion_id is required")
    try:
        updated = PostgresStore().mark_read(principal.user_id, body.suggestion_id.strip())
    except Exception:
        logger.exception("victim mark read failed")
        raise HTTPException(503, "Victim assistant storage is unavailable.") from None
    if not updated:
        raise HTTPException(404, "Suggestion not found")
    return {"success": True, "suggestion": updated}


@victim_ai_router.post("/chat")
def victim_chat(body: VictimChatIn, principal: Principal = Depends(_victim_user)):
    from .victim.services.assistant_engine import VictimAssistantEngine
    from .victim.store import PostgresStore

    question = (body.message or "").strip()
    if not question:
        raise HTTPException(400, "message is required")
    language = (body.language or "en").strip().lower()
    if language not in ("en", "hi", "mr"):
        language = "en"
    store = PostgresStore()
    try:
        store.append_chat(principal.user_id, {"role": "user", "message": question, "language": language})
        reply = VictimAssistantEngine().answer_question(principal.user_id, question, language=language)
        store.append_chat(principal.user_id, {"role": "assistant", "message": reply["answer"], "language": language})
    except HTTPException:
        raise
    except Exception:
        logger.exception("victim chat failed")
        raise HTTPException(503, "Victim assistant is unavailable right now.") from None
    return {"success": True, **reply}


@victim_ai_router.get("/chat/history")
def victim_chat_history(principal: Principal = Depends(_victim_user)):
    from .victim.store import PostgresStore

    try:
        return {"success": True, "history": PostgresStore().get_chat_history(principal.user_id)}
    except HTTPException:
        raise
    except Exception:
        logger.exception("victim chat history failed")
        raise HTTPException(503, "Victim assistant storage is unavailable.") from None


@victim_ai_router.get("/overview")
def victim_overview(principal: Principal = Depends(_victim_user)):
    """Proactive citizen briefing: recent reports/SOS/status + situational prompts.

    The citizen assistant uses this on load so the conversation starts with
    useful, context-aware questions and next steps instead of waiting to be asked.
    """
    from datetime import datetime, timezone
    from .victim.store import PostgresStore

    uid = principal.user_id
    data: Dict[str, Any] = {"user": None, "reports": [], "sos": [], "family": []}
    try:
        with get_connection() as conn:
            user = conn.execute("SELECT full_name FROM users WHERE id=%s", (uid,)).fetchone()
            data["user"] = (user or {}).get("full_name")
            data["reports"] = [
                {**dict(r), "created_at": r["created_at"].isoformat() if r.get("created_at") else None}
                for r in conn.execute(
                    "SELECT incident_id, title, category, severity, status, address, created_at FROM incidents "
                    "WHERE reporter_id=%s ORDER BY created_at DESC LIMIT 5", (uid,),
                ).fetchall()
            ]
            data["sos"] = [
                {**dict(r), "created_at": r["created_at"].isoformat() if r.get("created_at") else None}
                for r in conn.execute(
                    "SELECT request_id, emergency_type, description, status, created_at FROM sos_requests "
                    "WHERE reporter_id=%s ORDER BY created_at DESC LIMIT 5", (uid,),
                ).fetchall()
            ]
            data["family"] = [
                {**dict(r), "created_at": r["created_at"].isoformat() if r.get("created_at") else None}
                for r in conn.execute(
                    "SELECT request_id, person_name, last_seen_location AS last_seen, status, created_at FROM family_assistance "
                    "WHERE requester_id=%s ORDER BY created_at DESC LIMIT 5", (uid,),
                ).fetchall()
            ]
    except HTTPException:
        raise
    except Exception:
        logger.exception("victim overview query failed")
        raise HTTPException(503, "Victim assistant is unavailable right now.") from None

    try:
        suggestions = PostgresStore().list_suggestions(uid)
    except Exception:
        suggestions = []

    first_name = (data["user"] or "").strip().split(" ")[0] if data.get("user") else ""
    greeting = (
        f"Hello{', ' + first_name if first_name else ''}. I'm your AEGIS citizen assistant. "
        "I can guide you step by step in an emergency and follow up on your reports, SOS alerts and family requests."
    )

    reports = data["reports"]
    sos = data["sos"]
    family = data["family"]
    prompts: List[str] = []
    next_steps: List[str] = []

    open_statuses = {"resolved", "closed", "cancelled"}
    latest_report = next((r for r in reports if str(r.get("status") or "").strip().lower() not in open_statuses), None)
    latest_sos = next((s for s in sos if str(s.get("status") or "").strip().lower() not in open_statuses), None)
    latest_family = next((f for f in family if str(f.get("status") or "").strip().lower() not in open_statuses), None)

    if latest_sos:
        prompts.append("What should I do while I wait after sending SOS?")
        prompts.append("How do I make sure responders can find my location?")
        next_steps.append(
            f"Your SOS {latest_sos.get('request_id')} has status '{latest_sos.get('status') or 'Received'}'. "
            "Receipt is not confirmation of dispatch — call 112 as well if you are in immediate danger."
        )
    if latest_report:
        hazard = (latest_report.get("category") or "").lower()
        prompts.append(f"What happens next with my report {latest_report.get('incident_id')}?")
        if any(w in hazard for w in ("flood", "water")):
            prompts.append("What should I do in a flood right now?")
        elif any(w in hazard for w in ("fire", "smoke")):
            prompts.append("What should I do during a fire?")
        elif any(w in hazard for w in ("injury", "medical")):
            prompts.append("What first aid should I give while waiting?")
        else:
            prompts.append("What safety steps should I follow while I wait for help?")
        next_steps.append(
            f"Report {latest_report.get('incident_id')} is '{latest_report.get('status') or 'New'}'. "
            "Open Requests/History to track updates; keep your phone reachable."
        )
    if latest_family:
        prompts.append("How will I be updated about my family member?")
        next_steps.append(
            f"Family request {latest_family.get('request_id')} for {latest_family.get('person_name') or 'your family member'} "
            f"is '{latest_family.get('status') or 'Received'}'. Wait for a verified update before travelling."
        )
    if not prompts:
        prompts = [
            "What should I do in a flood right now?",
            "How do I send an SOS?",
            "What happens after I submit a report?",
            "Where can I get relief or shelter?",
        ]
    if not next_steps:
        next_steps = [
            "Allow location access in your browser so SOS can send your exact position quickly.",
            "Save 112 as an emergency contact and check official announcements in Notifications.",
            "Keep drinking water, medicines, torch, phone and power bank ready if evacuation is possible.",
        ]
    # Always keep a safety prompt available at the end.
    for extra in ("How do I send an SOS?", "What should I do in a flood right now?"):
        if extra not in prompts:
            prompts.append(extra)

    return {
        "success": True,
        "greeting": greeting,
        "user_name": data.get("user"),
        "situation": {
            "reports": reports,
            "sos": sos,
            "family": family,
            "latest_report": latest_report,
            "latest_sos": latest_sos,
            "latest_family": latest_family,
        },
        "suggestions": suggestions,
        "prompts": prompts[:6],
        "next_steps": next_steps[:5],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@victim_ai_router.post("/events")
def victim_event(body: VictimEventIn, principal: Principal = Depends(current_principal)):
    from .victim.service import handle_event

    if not (principal.is_service or principal.is_admin or principal.role == "department"):
        raise HTTPException(403, "Not permitted.")
    try:
        result = handle_event(body.model_dump())
        return {"success": True, **result}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:
        logger.exception("victim event failed")
        raise HTTPException(503, "Victim assistant storage is unavailable.") from None
