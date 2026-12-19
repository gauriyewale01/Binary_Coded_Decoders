from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4
import json
import os
import urllib.request
import urllib.error
from typing import Any
from pydantic import BaseModel, Field

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import Principal, assert_staff, current_principal, optional_principal
from .auth_routes import ensure_bootstrap_admin, router as auth_router
from .config import CORS_ORIGINS
from .db import get_connection, ensure_schema
from .schemas import IncidentCreate, SOSCreate, FamilyAssistanceCreate
from .satellite import router as satellite_router
from .public import router as public_router
from .ai.medical.repo import ensure_medical_schema
from .ai.medical.service import refresh_quietly
from .ai.medical.router import router as medical_router
from .ai.routers import (
    admin_ai_router,
    food_ai_router,
    rescue_ai_router,
    security_ai_router,
    victim_ai_router,
)
from .ai.victim.service import trigger_event_quietly
from .assistant_engine import AssistantEngine, polish_with_groq

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema creation is idempotent. It only creates missing AEGIS tables/indexes.
    ensure_schema()
    ensure_medical_schema()
    ensure_bootstrap_admin()
    yield

app = FastAPI(
    title="AEGIS API",
    version="1.1.0",
    description="AEGIS disaster-response API backed by Neon PostgreSQL",
    lifespan=lifespan,
)
app.include_router(satellite_router)
app.include_router(public_router)
app.include_router(auth_router)
app.include_router(medical_router)
app.include_router(admin_ai_router)
app.include_router(food_ai_router)
app.include_router(rescue_ai_router)
app.include_router(security_ai_router)
app.include_router(victim_ai_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    error_text = detail if isinstance(detail, str) else (json.dumps(detail) if isinstance(detail, (dict, list)) else str(detail))
    headers = getattr(exc, "headers", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "error": error_text, "detail": detail},
        headers=headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    message = "; ".join(
        f"{'.'.join(str(part) for part in err.get('loc', []))}: {err.get('msg')}" for err in errors
    ) or "Validation failed"
    return JSONResponse(
        status_code=422,
        content={"success": False, "error": message, "detail": json.loads(json.dumps(errors, default=str))},
    )


def _medical_hook(trigger: str):
    """Pre-compute Medical AI analysis after intake; never affects the citizen's response."""
    try:
        refresh_quietly(trigger)
    except Exception:
        pass


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10].upper()}"

def database_error(exc: Exception):
    raise HTTPException(
        status_code=503,
        detail="Neon PostgreSQL is unavailable. Check backend/.env, DATABASE_URL, "
               "network access, and the Neon branch status.",
    ) from exc

@app.get("/")
def root():
    return {"success": True, "service": "AEGIS API", "database": "Neon PostgreSQL", "docs": "/docs"}

@app.get("/health")
def health():
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
            rows = conn.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """).fetchall()
        return {
            "success": True,
            "database": "connected",
            "database_type": "Neon PostgreSQL",
            "tables": [row["table_name"] for row in rows],
        }
    except Exception as exc:
        return {
            "success": False,
            "database": "not_connected",
            "database_type": "Neon PostgreSQL",
            "message": str(exc),
        }

def emit_notification(conn, *, title: str, message: str, event_type: str, department: str = "all", user_id: str | None = None, metadata: dict | None = None):
    conn.execute(
        """INSERT INTO aegis_notifications
           (notification_id, target_department, target_user_id, event_type, title, message, metadata)
           VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)""",
        (new_id("NTF"), department, user_id, event_type, title, message, json.dumps(metadata or {})),
    )


def _sos_guidance(hazard: str, description: str = "") -> dict:
    q = f"{hazard} {description}".lower()
    if any(k in q for k in ("fire", "smoke", "burn")):
        return {"immediate_actions": ["Activate the SOS and contact local fire/emergency services.", "Leave by a safe exit if possible; stay low if there is smoke.", "Do not use lifts and do not re-enter the building.", "If trapped, close doors between you and smoke and signal your location."], "precautions": ["Do not attempt to fight a spreading fire.", "Avoid breathing smoke and do not enter unsafe areas."]}
    if any(k in q for k in ("medical", "injury", "bleed", "ambulance")):
        return {"immediate_actions": ["Request medical assistance through SOS and contact local emergency services.", "For severe external bleeding, apply firm direct pressure with clean material if safe.", "Do not move a person with a suspected spinal injury unless there is immediate danger.", "Follow instructions from emergency dispatchers."], "precautions": ["Do not give food, drink or medication to an unconscious person.", "Do not put yourself in danger while helping."]}
    if any(k in q for k in ("earthquake", "collapse", "rubble", "trapped", "building")):
        return {"immediate_actions": ["During shaking, Drop, Cover and Hold On.", "After shaking stops, move away from damaged structures if safe.", "If trapped, protect your airway, conserve phone battery and signal responders.", "Use SOS to share your location and whether anyone is injured."], "precautions": ["Do not enter unstable rubble or damaged buildings.", "Avoid flames if a gas leak may be present."]}
    if any(k in q for k in ("road", "accident", "collision", "crash")):
        return {"immediate_actions": ["Move to a safe place away from traffic if possible and activate SOS.", "Contact emergency medical services and provide the exact location.", "Do not move seriously injured people unless there is immediate danger.", "If safe, warn approaching traffic without standing in the roadway."], "precautions": ["Do not stand near damaged vehicles, fuel leaks or live traffic.", "Do not remove a helmet from an injured rider unless necessary to protect life and directed by a trained responder."]}
    if any(k in q for k in ("security", "violence", "threat", "attack")):
        return {"immediate_actions": ["Move away from the threat and seek a secure location if you can do so safely.", "Use SOS and contact local emergency services when safe.", "Keep quiet and avoid confrontation; follow official responder instructions.", "Share your location only when it is safe to do so."], "precautions": ["Do not approach the threatening person or attempt to intervene.", "Do not share unverified information publicly."]}
    try:
        from .ai.victim.services.rag_retriever import KnowledgeRetriever
        return KnowledgeRetriever().retrieve(hazard or description or "general", "en")
    except Exception:
        return {"immediate_actions": ["Move away from immediate danger if you can do so safely.", "Contact local emergency services and provide your location.", "Follow instructions from authorized responders."], "precautions": ["Do not enter unsafe areas to help others."]}


@app.post("/api/v1/incidents", status_code=201)
def create_incident(payload: IncidentCreate, background: BackgroundTasks):
    data = payload.model_dump()
    category = data.get("category") or data.get("hazard_type") or "Other"
    incident_id = new_id("AEGIS")
    title = data.get("title") or f"{category} emergency"
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO incidents
                (incident_id, title, description, category, hazard_type, severity,
                 latitude, longitude, reporter_id, address, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'New')
                RETURNING *
                """,
                (
                    incident_id, title, data["description"], category,
                    data.get("hazard_type"), data["severity"], data["latitude"],
                    data["longitude"], data.get("reporter_id"), data.get("address"),
                ),
            ).fetchone()
            is_critical = str(data.get("severity", "")).lower() == "critical"
            emit_notification(conn, title="Critical emergency report" if is_critical else "New incident reported", message=f"{title} ({incident_id}) has been reported.", event_type="critical_incident" if is_critical else "incident_created", department="all", metadata={"incident_id": incident_id, "severity": data["severity"]})
            if data.get("reporter_id"):
                emit_notification(conn, title="Your emergency report was received", message=f"Report {incident_id} was received by AEGIS. This is not confirmation of responder dispatch.", event_type="incident_receipt", department="citizen", user_id=data.get("reporter_id"), metadata={"incident_id": incident_id, "status": "New"})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,new_value) VALUES (%s,%s,%s,%s,%s::jsonb)", ("created", "incident", incident_id, data.get("reporter_id"), json.dumps({"status": row["status"], "severity": row["severity"], "category": row["category"]})))
        trigger_event_quietly(
            data.get("reporter_id"), "REPORT_SUBMITTED", f"incident:{incident_id}",
            incident_id=incident_id, hazard_type=category, report_status="New",
        )
        background.add_task(_medical_hook, "incident_created")
        result = {"success": True, "incident": row}
        if str(data.get("severity", "")).lower() == "critical":
            guidance = _sos_guidance(data.get("hazard_type") or category, data.get("description") or "")
            result["ai_guidance"] = {"title": "Immediate safety guidance", "message": "Your emergency report was received. This confirms receipt only; responder dispatch is not confirmed until an authorized team is assigned.", "actions": guidance.get("immediate_actions", []), "precautions": guidance.get("precautions", [])}
        return result
    except Exception as exc:
        database_error(exc)

@app.get("/api/v1/incidents")
def list_incidents(principal: Principal = Depends(current_principal)):
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM incidents ORDER BY created_at DESC"
            ).fetchall()
        return {"success": True, "incidents": rows}
    except Exception as exc:
        database_error(exc)

@app.get("/api/v1/incidents/{incident_id}")
def get_incident(incident_id: str, principal: Principal = Depends(current_principal)):
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE incident_id = %s",
                (incident_id,),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Incident not found")
        return {"success": True, "incident": row}
    except HTTPException:
        raise
    except Exception as exc:
        database_error(exc)


MAX_INCIDENT_IMAGE_BYTES = 5 * 1024 * 1024


@app.post("/api/v1/incidents/{incident_id}/image", status_code=201)
async def upload_incident_image(
    incident_id: str,
    image: UploadFile = File(...),
    principal: Principal | None = Depends(optional_principal),
):
    """Attach one photo to an existing incident report (optional citizen upload)."""
    data = await image.read()
    if not data:
        raise HTTPException(status_code=422, detail="Choose a non-empty image file.")
    if len(data) > MAX_INCIDENT_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image is larger than the 5 MB limit.")
    mime = (image.content_type or "").lower().strip()
    if not mime.startswith("image/"):
        raise HTTPException(status_code=422, detail="Only JPG, PNG or WebP images are accepted.")
    try:
        with get_connection() as conn:
            row = conn.execute(
                "UPDATE incidents SET image_mime=%s, image_data=%s, updated_at=NOW() "
                "WHERE incident_id=%s RETURNING incident_id",
                (mime, data, incident_id),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Incident not found")
            conn.execute(
                "INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,new_value) VALUES (%s,%s,%s,%s,%s::jsonb)",
                ("image_uploaded", "incident", incident_id,
                 (principal.user_id if principal else None), json.dumps({"mime": mime, "bytes": len(data)})),
            )
        return {"success": True, "incident_id": incident_id, "image_uploaded": True, "bytes": len(data)}
    except HTTPException:
        raise
    except Exception as exc:
        database_error(exc)


@app.get("/api/v1/incidents/{incident_id}/image")
def get_incident_image(incident_id: str, principal: Principal = Depends(current_principal)):
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT image_mime, image_data FROM incidents WHERE incident_id = %s",
                (incident_id,),
            ).fetchone()
        if not row or not row.get("image_data"):
            raise HTTPException(status_code=404, detail="No image is attached to this incident.")
        return Response(content=bytes(row["image_data"]), media_type=row.get("image_mime") or "application/octet-stream")
    except HTTPException:
        raise
    except Exception as exc:
        database_error(exc)

@app.post("/api/v1/sos", status_code=201)
def create_sos(payload: SOSCreate, background: BackgroundTasks, principal: Principal | None = Depends(optional_principal)):
    request_id = new_id("SOS")
    reporter_id = (principal.user_id if principal and principal.user_id else None) or payload.reporter_id
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO sos_requests
                (request_id, latitude, longitude, description, emergency_type, reporter_id, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'Received')
                RETURNING *
                """,
                (
                    request_id, payload.latitude, payload.longitude,
                    payload.description, payload.emergency_type, reporter_id,
                ),
            ).fetchone()
            sos_meta = {"sos_id": request_id, "latitude": payload.latitude, "longitude": payload.longitude, "reporter_id": reporter_id}
            emit_notification(conn, title="Emergency SOS received", message=f"SOS {request_id} requires immediate review. Location: {payload.latitude:.5f}, {payload.longitude:.5f}.", event_type="sos_created", department="all", metadata=sos_meta)
            if reporter_id:
                emit_notification(conn, title="Your SOS was received", message=f"SOS {request_id} was received by AEGIS. This does not confirm responder dispatch.", event_type="sos_receipt", department="citizen", user_id=reporter_id, metadata={"sos_id": request_id, "status": "Received"})
        trigger_event_quietly(
            reporter_id, "SOS_SUBMITTED", f"sos:{request_id}",
            incident_id=request_id, hazard_type=payload.emergency_type or "flood",
            report_status="Received", submission_confirmed=True,
        )
        background.add_task(_medical_hook, "sos_created")
        # Immediate deterministic safety guidance is returned with the SOS receipt.
        # It does not delay responder notifications and never claims dispatch occurred.
        hazard = (payload.emergency_type or "general").strip().lower()
        guidance = _sos_guidance(hazard, payload.description or "")
        return {"success": True, "sos": row, "ai_guidance": {"title": "Immediate safety guidance", "message": "Your SOS was received by AEGIS. This confirms receipt, not responder dispatch. Follow these safety steps while authorized responders review your request.", "actions": guidance.get("immediate_actions", []), "precautions": guidance.get("precautions", [])}}
    except Exception as exc:
        database_error(exc)

@app.get("/api/v1/sos/my")
def list_my_sos(reporter_id: str | None = None, principal: Principal = Depends(current_principal)):
    target = reporter_id if principal.is_staff else principal.user_id
    if not target:
        raise HTTPException(422, "reporter_id is required")
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM sos_requests
                WHERE reporter_id = %s
                ORDER BY created_at DESC
                """,
                (target,),
            ).fetchall()
        return {"success": True, "requests": rows}
    except Exception as exc:
        database_error(exc)

@app.post("/api/v1/family-assistance", status_code=201)
def create_family_request(payload: FamilyAssistanceCreate):
    request_id = new_id("FAM")
    data = payload.model_dump()
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO family_assistance
                (request_id, requester_id, full_name, contact, person_name,
                 last_seen_location, contact_phone, details, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Received')
                RETURNING *
                """,
                (
                    request_id, data.get("requester_id"), data.get("full_name"),
                    data.get("contact"), data["person_name"], data["last_seen"],
                    data.get("contact"), data.get("description") or "",
                ),
            ).fetchone()
        trigger_event_quietly(
            data.get("requester_id"), "FAMILY_MEMBER_UPDATE", f"family:{request_id}",
            family_member_id=request_id, family_member_label=data.get("person_name"),
            verification_status="unverified",
        )
        return {"success": True, "request": row, "request_id": request_id}
    except Exception as exc:
        database_error(exc)


# Generic, persistent operational modules used by all department interfaces.
# resource_type is allow-listed to prevent arbitrary table/column access.
DEPARTMENT_RESOURCES = {
    "rescue": {"teams", "availability", "assignments", "evacuations", "resources", "field-updates", "requirements", "coordination-requests", "organizations", "personnel", "capabilities", "equipment", "notifications"},
    "medical": {"hospitals", "ambulances", "organizations", "teams", "personnel", "hospital-availability", "resources", "assignments", "evacuations", "transfers", "blood-banks", "coordination-requests", "field-updates", "notifications"},
    "food-resources": {"requests", "inventory", "resources", "assignments", "evacuations", "allocations", "distributions", "deliveries", "organizations", "suppliers", "warehouses", "distribution-centres", "kitchens", "teams", "personnel", "shortages", "coordination-requests", "field-updates", "notifications"},
    "security": {"organizations", "teams", "personnel", "team-availability", "evacuations", "assignments", "resources", "crowd-operations", "restricted-areas", "access-requests", "coordination-requests", "field-updates", "notifications"},
}

class OperationalRecord(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    status: str = Field(default="Open", max_length=60)
    priority: str = Field(default="Normal", max_length=40)
    incident_id: str | None = None
    location: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    actor_id: str | None = None

class OperationalPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    status: str | None = Field(default=None, max_length=60)
    priority: str | None = Field(default=None, max_length=40)
    incident_id: str | None = None
    location: str | None = None
    data: dict[str, Any] | None = None
    actor_id: str | None = None

def validate_scope(department: str, resource: str):
    if department not in DEPARTMENT_RESOURCES or resource not in DEPARTMENT_RESOURCES[department]:
        raise HTTPException(status_code=404, detail="Operational module not found")

def _assert_record_scope(principal: Principal, department: str):
    if principal.is_admin or principal.department_key == "administration" or principal.department_key == department:
        return
    raise HTTPException(403, "You do not have permission to access records for this department.")


@app.get("/api/v1/operations/{department}/{resource}")
def list_operational_records(department: str, resource: str, status: str | None = None, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    _assert_record_scope(principal, department)
    validate_scope(department, resource)
    try:
        with get_connection() as conn:
            if status:
                rows = conn.execute("SELECT * FROM department_records WHERE department=%s AND resource_type=%s AND status=%s ORDER BY created_at DESC", (department, resource, status)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM department_records WHERE department=%s AND resource_type=%s ORDER BY created_at DESC", (department, resource)).fetchall()
        return {"success": True, "records": rows}
    except Exception as exc: database_error(exc)

@app.post("/api/v1/operations/{department}/{resource}", status_code=201)
def create_operational_record(department: str, resource: str, payload: OperationalRecord, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    _assert_record_scope(principal, department)
    validate_scope(department, resource)
    payload = payload.model_copy(update={"actor_id": principal.user_id})
    record_id = new_id(resource[:3].upper())
    try:
        with get_connection() as conn:
            row = conn.execute("""INSERT INTO department_records
                (record_id, department, resource_type, title, status, priority, incident_id, location, data, created_by, updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s) RETURNING *""",
                (record_id, department, resource, payload.title, payload.status, payload.priority, payload.incident_id, payload.location, json.dumps(payload.data), payload.actor_id, payload.actor_id)).fetchone()
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb)", ("created", resource, record_id, payload.actor_id, department, json.dumps(row, default=str)))
            emit_notification(conn, title=f"{resource.replace('-', ' ').title()} updated", message=f"{payload.title} was added by {department}.", event_type="operational_record_created", department="all", metadata={"record_id": record_id, "resource_type": resource, "department": department})
        return {"success": True, "record": row}
    except Exception as exc: database_error(exc)

@app.patch("/api/v1/operations/{department}/{resource}/{record_id}")
def update_operational_record(department: str, resource: str, record_id: str, payload: OperationalPatch, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    _assert_record_scope(principal, department)
    validate_scope(department, resource)
    values = payload.model_dump(exclude_unset=True)
    values["actor_id"] = principal.user_id
    try:
        with get_connection() as conn:
            old = conn.execute("SELECT * FROM department_records WHERE record_id=%s AND department=%s AND resource_type=%s", (record_id, department, resource)).fetchone()
            if not old: raise HTTPException(status_code=404, detail="Record not found")
            merged = {**(old.get("data") or {}), **(values.pop("data", None) or {})}
            actor = values.pop("actor_id", None)
            fields = {k:v for k,v in values.items() if v is not None}
            fields["data"] = json.dumps(merged)
            fields["updated_by"] = actor
            sets=[]; params=[]
            for key,value in fields.items():
                sets.append(f"{key}=%s" + ("::jsonb" if key=="data" else "")); params.append(value)
            sets.append("updated_at=NOW()")
            params.extend([record_id, department, resource])
            row=conn.execute(f"UPDATE department_records SET {', '.join(sets)} WHERE record_id=%s AND department=%s AND resource_type=%s RETURNING *", params).fetchone()
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,old_value,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)", ("updated", resource, record_id, actor, department, json.dumps(old, default=str), json.dumps(row, default=str)))
            emit_notification(conn, title=f"{resource.replace('-', ' ').title()} changed", message=f"{row['title']} was updated by {department}.", event_type="operational_record_updated", department="all", metadata={"record_id": record_id, "resource_type": resource, "department": department})
        return {"success": True, "record": row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)

@app.delete("/api/v1/operations/{department}/{resource}/{record_id}")
def delete_operational_record(department: str, resource: str, record_id: str, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    _assert_record_scope(principal, department)
    validate_scope(department, resource)
    try:
        with get_connection() as conn:
            old=conn.execute("SELECT * FROM department_records WHERE record_id=%s AND department=%s AND resource_type=%s", (record_id, department, resource)).fetchone()
            row=conn.execute("DELETE FROM department_records WHERE record_id=%s AND department=%s AND resource_type=%s RETURNING record_id", (record_id, department, resource)).fetchone()
            if row and old:
                conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,department,old_value) VALUES (%s,%s,%s,%s,%s::jsonb)", ("deleted", resource, record_id, department, json.dumps(old, default=str)))
                emit_notification(conn, title=f"{resource.replace('-', ' ').title()} removed", message=f"{old['title']} was removed by {department}.", event_type="operational_record_deleted", department="all", metadata={"record_id": record_id, "resource_type": resource, "department": department})
        if not row: raise HTTPException(status_code=404, detail="Record not found")
        return {"success": True, "deleted_id": record_id}
    except HTTPException: raise
    except Exception as exc: database_error(exc)


@app.get("/api/v1/sos")
def list_sos_requests(principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    try:
        with get_connection() as conn:
            rows=conn.execute("SELECT * FROM sos_requests ORDER BY created_at DESC").fetchall()
        return {"success": True, "requests": rows}
    except Exception as exc: database_error(exc)

@app.patch("/api/v1/incidents/{incident_id}/status")
def update_incident_status(incident_id: str, payload: dict, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    allowed={"Pending", "Under Verification", "Verified", "Assigned", "Acknowledged", "In Progress", "Blocked", "On Hold", "Completed", "Rejected", "Cancelled", "New", "Received", "Resolved", "reported", "under_review", "response_assigned", "resolved"}
    status=str(payload.get("status", "")).strip()
    if status not in allowed: raise HTTPException(status_code=422, detail="Invalid incident status")
    actor=principal.user_id
    note=payload.get("note")
    try:
        with get_connection() as conn:
            old=conn.execute("SELECT status FROM incidents WHERE incident_id=%s",(incident_id,)).fetchone()
            if not old: raise HTTPException(status_code=404, detail="Incident not found")
            row=conn.execute("UPDATE incidents SET status=%s, updated_at=NOW() WHERE incident_id=%s RETURNING *",(status,incident_id)).fetchone()
            conn.execute("INSERT INTO incident_status_history (incident_id,old_status,new_status,changed_by,note) VALUES (%s,%s,%s,%s,%s)",(incident_id,old["status"],status,actor,note))
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,old_value,new_value,note) VALUES (%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s)", ("status_changed", "incident", incident_id, actor, json.dumps({"status": old["status"]}), json.dumps({"status": status}), note))
            emit_notification(conn, title="Incident status updated", message=f"Incident {incident_id}: {old['status']} → {status}.", event_type="incident_status", department="all", metadata={"incident_id": incident_id, "old_status": old["status"], "new_status": status})
        trigger_event_quietly(
            row.get("reporter_id"), "REPORT_STATUS_CHANGED", f"incident-status:{incident_id}:{status}",
            incident_id=incident_id, hazard_type=row.get("hazard_type") or row.get("category"),
            report_status=status,
        )
        return {"success":True,"incident":row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)


# Admin organization registry backed by department_records (no sample/demo rows).
@app.get("/api/v1/admin/organizations")
def admin_list_organizations(department: str | None = None, status: str | None = None, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    try:
        with get_connection() as conn:
            clauses = ["resource_type = 'organizations'", "department IN ('rescue','medical','food-resources','security')"]
            params = []
            if department:
                if department not in {'rescue','medical','food-resources','security'}:
                    raise HTTPException(status_code=422, detail='Invalid department')
                clauses.append('department = %s'); params.append(department)
            if status:
                clauses.append('status = %s'); params.append(status)
            rows = conn.execute(f"SELECT * FROM department_records WHERE {' AND '.join(clauses)} ORDER BY created_at DESC", params).fetchall()
        return {"success": True, "organizations": rows, "count": len(rows)}
    except HTTPException: raise
    except Exception as exc: database_error(exc)

@app.patch("/api/v1/admin/organizations/{record_id}/status")
def admin_update_organization_status(record_id: str, payload: dict, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    status = str(payload.get('status', '')).strip()
    if status not in {'Pending','Verified','Rejected','Active','Inactive'}:
        raise HTTPException(status_code=422, detail='Invalid organization status')
    try:
        with get_connection() as conn:
            row = conn.execute("UPDATE department_records SET status=%s, updated_at=NOW() WHERE record_id=%s AND resource_type='organizations' AND department IN ('rescue','medical','food-resources','security') RETURNING *", (status, record_id)).fetchone()
            if not row: raise HTTPException(status_code=404, detail='Organization not found')
            emit_notification(conn, title='Organization status updated', message=f"{row['title']} status changed to {status}.", event_type='organization_status', department=row['department'], metadata={'organization_id': record_id, 'status': status})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,department,new_value) VALUES (%s,%s,%s,%s,%s::jsonb)", ("status_changed", "organization", record_id, row['department'], json.dumps({"status": status})))
        return {"success": True, "organization": row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)

@app.get("/api/v1/admin/notifications")
def admin_list_notifications(limit: int = 100, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    return list_notifications(department='all', user_id=principal.user_id, limit=limit, principal=principal)

@app.get("/api/v1/notifications")
def list_notifications(department: str = 'all', user_id: str | None = None, limit: int = 100, principal: Principal = Depends(current_principal)):
    limit = max(1, min(limit, 200))
    actual_user = principal.user_id
    try:
        with get_connection() as conn:
            if principal.role == "citizen":
                rows = conn.execute("""SELECT n.*, (CASE WHEN %s = ANY(n.read_by) THEN TRUE ELSE FALSE END) AS is_read
                    FROM aegis_notifications n
                    WHERE n.target_user_id=%s OR (n.target_department='citizen' AND n.target_user_id=%s)
                    ORDER BY n.created_at DESC LIMIT %s""", (actual_user, actual_user, actual_user, limit)).fetchall()
            else:
                dep = "administration" if (principal.is_admin or principal.department_key == "administration") else (principal.department_key or department)
                rows = conn.execute("""SELECT n.*, (CASE WHEN %s = ANY(n.read_by) THEN TRUE ELSE FALSE END) AS is_read
                    FROM aegis_notifications n
                    WHERE (n.target_department='all' OR %s='administration' OR n.target_department=%s)
                      AND (n.target_user_id IS NULL OR n.target_user_id=%s)
                    ORDER BY n.created_at DESC LIMIT %s""", (actual_user, dep, dep, actual_user, limit)).fetchall()
        return {"success": True, "notifications": rows, "unread_count": sum(1 for r in rows if not r['is_read'])}
    except Exception as exc: database_error(exc)

@app.patch("/api/v1/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str, payload: dict | None = None, principal: Principal = Depends(current_principal)):
    user_id = principal.user_id
    try:
        with get_connection() as conn:
            if principal.role == "citizen":
                row = conn.execute("UPDATE aegis_notifications SET read_by = CASE WHEN %s = ANY(read_by) THEN read_by ELSE array_append(read_by, %s) END WHERE notification_id=%s AND (target_user_id=%s OR target_department='citizen') RETURNING notification_id", (user_id, user_id, notification_id, user_id)).fetchone()
            else:
                dep = "administration" if (principal.is_admin or principal.department_key == "administration") else principal.department_key
                row = conn.execute("UPDATE aegis_notifications SET read_by = CASE WHEN %s = ANY(read_by) THEN read_by ELSE array_append(read_by, %s) END WHERE notification_id=%s AND (target_department='all' OR %s='administration' OR target_department=%s) AND (target_user_id IS NULL OR target_user_id=%s) RETURNING notification_id", (user_id, user_id, notification_id, dep, dep, user_id)).fetchone()
        if not row: raise HTTPException(status_code=404, detail='Notification not found or not accessible')
        return {"success": True, "notification_id": notification_id, "is_read": True}
    except HTTPException: raise
    except Exception as exc: database_error(exc)


# Administration read-only operational rollups. All results are live DB rows; no sample data.
ADMIN_RESOURCE_MAP = {
    "teams": ("teams",),
    "assignments": ("assignments",),
    "coordination-requests": ("coordination-requests",),
    "evacuations": ("evacuations",),
    "resources": ("inventory", "resources", "shortages", "requests", "requirements"),
}

def _admin_records(resource_types: tuple[str, ...], department: str | None = None, limit: int = 250):
    limit = max(1, min(limit, 500))
    try:
        with get_connection() as conn:
            clauses = ["resource_type = ANY(%s)", "department = ANY(%s)"]
            params: list[Any] = [list(resource_types), [department] if department else ["rescue", "medical", "food-resources", "security"]]
            rows = conn.execute(f"SELECT * FROM department_records WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC LIMIT %s", (*params, limit)).fetchall()
        return rows
    except Exception as exc: database_error(exc)

@app.get("/api/v1/admin/teams")
def admin_teams(department: str | None = None, limit: int = 250, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    rows = _admin_records(ADMIN_RESOURCE_MAP["teams"], department, limit)
    return {"success": True, "teams": rows, "count": len(rows)}

@app.get("/api/v1/admin/assignments")
def admin_assignments(department: str | None = None, limit: int = 250, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    rows = _admin_records(ADMIN_RESOURCE_MAP["assignments"], department, limit)
    return {"success": True, "assignments": rows, "count": len(rows)}

@app.get("/api/v1/admin/coordination-requests")
def admin_coordination_requests(department: str | None = None, limit: int = 250, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    rows = _admin_records(ADMIN_RESOURCE_MAP["coordination-requests"], department, limit)
    return {"success": True, "requests": rows, "count": len(rows)}

@app.get("/api/v1/admin/evacuations")
def admin_evacuations(department: str | None = None, limit: int = 250, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    rows = _admin_records(ADMIN_RESOURCE_MAP["evacuations"], department, limit)
    return {"success": True, "evacuations": rows, "count": len(rows)}

@app.get("/api/v1/admin/resources")
def admin_resources(department: str | None = None, limit: int = 250, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    rows = _admin_records(ADMIN_RESOURCE_MAP["resources"], department, limit)
    return {"success": True, "resources": rows, "count": len(rows)}

@app.get("/api/v1/admin/audit-logs")
def admin_audit_logs(limit: int = 250, entity_type: str | None = None, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    limit = max(1, min(limit, 500))
    try:
        with get_connection() as conn:
            if entity_type:
                rows = conn.execute("SELECT * FROM audit_logs WHERE entity_type=%s ORDER BY created_at DESC LIMIT %s", (entity_type, limit)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT %s", (limit,)).fetchall()
        return {"success": True, "audit_logs": rows, "count": len(rows)}
    except Exception as exc: database_error(exc)


# -----------------------------------------------------------------------------
# Shared interdepartmental operations: central resources, help requests, chat,
# and a conversational assistant. All records are persisted in PostgreSQL.
# -----------------------------------------------------------------------------
SHARED_DEPARTMENTS = {"administration", "rescue", "medical", "food-resources", "security"}


def _staff_department(principal: Principal) -> str:
    dep = (principal.department_key or "").strip().lower()
    if principal.is_admin or dep in {"admin", "administration"}:
        return "administration"
    if dep not in SHARED_DEPARTMENTS:
        raise HTTPException(403, "A verified department account is required for this operation.")
    return dep


class SharedResourceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    category: str = Field(min_length=2, max_length=100)
    quantity: float = Field(ge=0)
    unit: str = Field(default="units", max_length=40)
    location: str | None = None
    status: str = Field(default="Available", max_length=40)
    incident_id: str | None = None
    notes: str | None = None


class HelpRequestCreate(BaseModel):
    to_department: str
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=4000)
    resource_type: str = Field(default="General assistance", max_length=100)
    priority: str = Field(default="Normal", max_length=30)
    incident_id: str | None = None
    location: str | None = None


class HelpRequestUpdate(BaseModel):
    status: str
    response_note: str | None = Field(default=None, max_length=2000)
    assigned_team: str | None = Field(default=None, max_length=180)


class DepartmentMessageCreate(BaseModel):
    channel_id: str = Field(min_length=2, max_length=120)
    channel_name: str = Field(min_length=2, max_length=120)
    channel_scope: str = Field(default="all", max_length=80)
    message: str = Field(min_length=1, max_length=5000)


@app.get("/api/v1/shared/resources")
def shared_resources(principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    try:
        with get_connection() as conn:
            rows = conn.execute("SELECT * FROM aegis_shared_resources ORDER BY updated_at DESC LIMIT 500").fetchall()
        return {"success": True, "resources": rows}
    except Exception as exc: database_error(exc)


@app.post("/api/v1/shared/resources", status_code=201)
def add_shared_resource(payload: SharedResourceCreate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    rid = new_id("RES")
    try:
        with get_connection() as conn:
            row = conn.execute("""INSERT INTO aegis_shared_resources
                (resource_id,owner_department,owner_id,name,category,quantity,unit,location,status,incident_id,notes)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (rid, department, principal.user_id, payload.name, payload.category, payload.quantity, payload.unit, payload.location, payload.status, payload.incident_id, payload.notes)).fetchone()
            emit_notification(conn, title="Shared resource updated", message=f"{payload.name} ({payload.quantity:g} {payload.unit}) was added by {department}.", event_type="shared_resource_created", department="all", metadata={"resource_id": rid, "owner_department": department})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb)", ("created", "shared_resource", rid, principal.user_id, department, json.dumps(row, default=str)))
        return {"success": True, "resource": row}
    except Exception as exc: database_error(exc)


@app.patch("/api/v1/shared/resources/{resource_id}")
def update_shared_resource(resource_id: str, payload: dict, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    allowed = {"name", "category", "quantity", "unit", "location", "status", "incident_id", "notes"}
    changes = {k:v for k,v in payload.items() if k in allowed}
    if not changes: raise HTTPException(422, "No valid resource fields supplied.")
    if "quantity" in changes and float(changes["quantity"]) < 0: raise HTTPException(422, "Quantity cannot be negative.")
    try:
        with get_connection() as conn:
            old = conn.execute("SELECT * FROM aegis_shared_resources WHERE resource_id=%s", (resource_id,)).fetchone()
            if not old: raise HTTPException(404, "Resource not found")
            if not (principal.is_admin or department == "administration" or old["owner_department"] == department):
                raise HTTPException(403, "Only the owning department or Administration can update this resource.")
            sets=[]; params=[]
            for key,value in changes.items(): sets.append(f"{key}=%s"); params.append(value)
            sets.append("updated_at=NOW()"); params.append(resource_id)
            row=conn.execute(f"UPDATE aegis_shared_resources SET {', '.join(sets)} WHERE resource_id=%s RETURNING *", params).fetchone()
            emit_notification(conn, title="Shared resource changed", message=f"{row['name']} was updated by {department}.", event_type="shared_resource_updated", department="all", metadata={"resource_id": resource_id, "owner_department": row["owner_department"]})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,old_value,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)", ("updated", "shared_resource", resource_id, principal.user_id, department, json.dumps(old, default=str), json.dumps(row, default=str)))
        return {"success": True, "resource": row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)


@app.get("/api/v1/collaboration/help-requests")
def get_help_requests(principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    try:
        with get_connection() as conn:
            rows = conn.execute("""SELECT * FROM aegis_help_requests
                WHERE %s='administration' OR from_department=%s OR to_department=%s
                ORDER BY created_at DESC LIMIT 500""", (department, department, department)).fetchall()
        return {"success": True, "requests": rows}
    except Exception as exc: database_error(exc)


@app.post("/api/v1/collaboration/help-requests", status_code=201)
def create_help_request(payload: HelpRequestCreate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    target = payload.to_department.strip().lower()
    if target not in SHARED_DEPARTMENTS or target == department: raise HTTPException(422, "Choose another valid department.")
    rid = new_id("HELP")
    try:
        with get_connection() as conn:
            row = conn.execute("""INSERT INTO aegis_help_requests
                (request_id,incident_id,from_department,to_department,requested_by,title,description,resource_type,priority,location)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (rid,payload.incident_id,department,target,principal.user_id,payload.title,payload.description,payload.resource_type,payload.priority,payload.location)).fetchone()
            emit_notification(conn, title="New interdepartmental help request", message=f"{department} requests {payload.resource_type.lower()}: {payload.title}", event_type="help_request_created", department=target, metadata={"request_id": rid, "from_department": department})
            emit_notification(conn, title="Help request submitted", message=f"Your request to {target} has been sent.", event_type="help_request_created", department=department, metadata={"request_id": rid, "to_department": target})
            emit_notification(conn, title="Interdepartmental help request", message=f"{department} requested support from {target}: {payload.title}", event_type="help_request_created", department="administration", metadata={"request_id": rid, "from_department": department, "to_department": target})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb)", ("created", "help_request", rid, principal.user_id, department, json.dumps(row, default=str)))
        return {"success": True, "request": row}
    except Exception as exc: database_error(exc)


@app.patch("/api/v1/collaboration/help-requests/{request_id}")
def update_help_request(request_id: str, payload: HelpRequestUpdate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    if payload.status not in {"Accepted", "Rejected", "In progress", "Completed", "Cancelled", "Pending clarification"}:
        raise HTTPException(422, "Invalid help request status.")
    try:
        with get_connection() as conn:
            old=conn.execute("SELECT * FROM aegis_help_requests WHERE request_id=%s", (request_id,)).fetchone()
            if not old: raise HTTPException(404, "Help request not found")
            if not (department in {old["to_department"], "administration"} or (department == old["from_department"] and payload.status == "Cancelled")):
                raise HTTPException(403, "Only the receiving department, requesting department (for cancellation), or Administration can update this request.")
            row=conn.execute("UPDATE aegis_help_requests SET status=%s,response_note=%s,assigned_team=%s,updated_at=NOW() WHERE request_id=%s RETURNING *", (payload.status,payload.response_note,payload.assigned_team,request_id)).fetchone()
            emit_notification(conn, title="Help request status changed", message=f"{request_id}: {payload.status}", event_type="help_request_updated", department=old["from_department"], metadata={"request_id": request_id, "status": payload.status})
            emit_notification(conn, title="Help request updated", message=f"{request_id}: {payload.status}", event_type="help_request_updated", department=old["to_department"], metadata={"request_id": request_id, "status": payload.status})
            emit_notification(conn, title="Help request updated", message=f"{request_id}: {payload.status}", event_type="help_request_updated", department="administration", metadata={"request_id": request_id, "status": payload.status})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,old_value,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)", ("status_changed", "help_request", request_id, principal.user_id, department, json.dumps(old, default=str), json.dumps(row, default=str)))
        return {"success": True, "request": row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)


@app.get("/api/v1/collaboration/messages")
def get_department_messages(channel_id: str = "general", limit: int = 100, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    limit=max(1,min(limit,200))
    try:
        with get_connection() as conn:
            rows=conn.execute("""SELECT * FROM aegis_department_messages WHERE channel_id=%s
                AND (channel_scope='all' OR channel_scope=%s OR channel_scope='administration')
                ORDER BY created_at DESC LIMIT %s""", (channel_id, department, limit)).fetchall()
        return {"success": True, "messages": list(reversed(rows))}
    except Exception as exc: database_error(exc)


@app.post("/api/v1/collaboration/messages", status_code=201)
def post_department_message(payload: DepartmentMessageCreate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    scope=payload.channel_scope.strip().lower()
    if scope not in {"all", "administration", department}: raise HTTPException(403, "You cannot post to this channel.")
    mid=new_id("MSG")
    try:
        with get_connection() as conn:
            user=conn.execute("SELECT full_name FROM users WHERE id=%s", (principal.user_id,)).fetchone()
            name=(user or {}).get("full_name") or principal.user_id
            row=conn.execute("""INSERT INTO aegis_department_messages
                (message_id,channel_id,channel_name,channel_scope,sender_id,sender_name,sender_department,message)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (mid,payload.channel_id,payload.channel_name,scope,principal.user_id,name,department,payload.message)).fetchone()
            emit_notification(conn, title=f"New message: {payload.channel_name}", message=f"{name} ({department}): {payload.message[:180]}", event_type="department_message", department="all" if scope=="all" else scope, metadata={"channel_id": payload.channel_id, "message_id": mid})
        return {"success": True, "message": row}
    except Exception as exc: database_error(exc)


class AssistantChatPayload(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=20)
    context: str | None = Field(default=None, max_length=1000)
    language: str = Field(default="en", max_length=12)


def _assistant_response(payload: AssistantChatPayload, principal: Principal | None, *, public: bool = False) -> dict:
    question = payload.message.strip()
    if not question:
        raise HTTPException(422, "Message cannot be empty.")
    engine = AssistantEngine(principal if not public else None, role="citizen" if public else None)
    draft = engine.respond(
        question,
        language=payload.language,
        context=payload.context,
        history=payload.history,
        include_live=not public,
    )
    polished = polish_with_groq(draft, question, payload.language, payload.history, payload.context)
    answer = polished or draft["answer"]
    if payload.language != "en":
        if polished:
            pass
        elif payload.language == "hi":
            answer += "\n\n(सीमित ऑफ़लाइन सहायता: पूर्ण बहुभाषी उत्तरों के लिए backend/.env में GROQ_API_KEY कॉन्फ़िगर करें।)"
        else:
            answer += "\n\n(Limited offline assistance: configure GROQ_API_KEY in backend/.env for full multilingual AI answers.)"
    return {
        "success": True,
        "answer": answer,
        "provider": "groq" if polished else "rules",
        "is_live_llm": bool(polished),
        **{k: v for k, v in draft.items() if k != "answer"},
    }


@app.post("/api/v1/assistant/chat")
def assistant_chat(payload: AssistantChatPayload, principal: Principal = Depends(current_principal)):
    return _assistant_response(payload, principal)


@app.get("/api/v1/assistant/greeting")
def assistant_greeting(principal: Principal = Depends(current_principal)):
    greeting = AssistantEngine(principal).greeting()
    return {"success": True, **greeting}


@app.post("/api/v1/public/assistant/chat")
def public_assistant_chat(payload: AssistantChatPayload):
    """Public safety assistant for guests on the citizen safety page (no live data, no PII)."""
    return _assistant_response(payload, None, public=True)


class JointOperationCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=4000)
    participating_departments: list[str] = Field(min_length=1, max_length=5)
    incident_id: str | None = None
    location: str | None = None
    priority: str = Field(default="Normal", max_length=30)


class JointOperationUpdate(BaseModel):
    status: str | None = None
    progress_note: str | None = Field(default=None, max_length=3000)


@app.get("/api/v1/collaboration/joint-operations")
def list_joint_operations(principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    try:
        with get_connection() as conn:
            if department == "administration":
                rows = conn.execute("SELECT * FROM aegis_joint_operations ORDER BY updated_at DESC LIMIT 300").fetchall()
            else:
                rows = conn.execute("SELECT * FROM aegis_joint_operations WHERE %s=ANY(participating_departments) OR lead_department=%s ORDER BY updated_at DESC LIMIT 300", (department, department)).fetchall()
        return {"success": True, "operations": rows}
    except Exception as exc: database_error(exc)


@app.post("/api/v1/collaboration/joint-operations", status_code=201)
def create_joint_operation(payload: JointOperationCreate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    participants = list(dict.fromkeys([department] + [d.strip().lower() for d in payload.participating_departments]))
    if any(d not in SHARED_DEPARTMENTS for d in participants): raise HTTPException(422, "One or more participating departments are invalid.")
    oid = new_id("JOINT")
    try:
        with get_connection() as conn:
            row=conn.execute("""INSERT INTO aegis_joint_operations
                (operation_id,title,description,incident_id,lead_department,participating_departments,location,priority,created_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (oid,payload.title,payload.description,payload.incident_id,department,participants,payload.location,payload.priority,principal.user_id)).fetchone()
            for target in participants:
                emit_notification(conn, title="New joint operation", message=f"{payload.title} — {department} has invited your department to coordinate.", event_type="joint_operation_created", department=target, metadata={"operation_id": oid, "lead_department": department})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb)", ("created", "joint_operation", oid, principal.user_id, department, json.dumps(row, default=str)))
        return {"success": True, "operation": row}
    except Exception as exc: database_error(exc)


@app.patch("/api/v1/collaboration/joint-operations/{operation_id}")
def update_joint_operation(operation_id: str, payload: JointOperationUpdate, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    department = _staff_department(principal)
    if payload.status and payload.status not in {"Planning", "Active", "Paused", "Completed", "Cancelled"}:
        raise HTTPException(422, "Invalid joint operation status.")
    try:
        with get_connection() as conn:
            old=conn.execute("SELECT * FROM aegis_joint_operations WHERE operation_id=%s", (operation_id,)).fetchone()
            if not old: raise HTTPException(404, "Joint operation not found")
            if department != "administration" and department not in old["participating_departments"]:
                raise HTTPException(403, "Your department is not part of this joint operation.")
            row=conn.execute("UPDATE aegis_joint_operations SET status=COALESCE(%s,status),progress_note=COALESCE(%s,progress_note),updated_by=%s,updated_at=NOW() WHERE operation_id=%s RETURNING *", (payload.status,payload.progress_note,principal.user_id,operation_id)).fetchone()
            for target in row["participating_departments"]:
                emit_notification(conn, title="Joint operation updated", message=f"{row['title']}: {row['status']}", event_type="joint_operation_updated", department=target, metadata={"operation_id": operation_id, "status": row["status"]})
            conn.execute("INSERT INTO audit_logs (action,entity_type,entity_id,actor_id,department,old_value,new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)", ("updated", "joint_operation", operation_id, principal.user_id, department, json.dumps(old, default=str), json.dumps(row, default=str)))
        return {"success": True, "operation": row}
    except HTTPException: raise
    except Exception as exc: database_error(exc)
