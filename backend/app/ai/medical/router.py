"""FastAPI router: /api/v1/medical/*. Every route requires a Medical Department (or admin) principal."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import errors as pgerr

from ...db import get_connection
from . import engine, repo, service
from .schemas import *
from .security import (Principal, require_event_trigger, require_medical_read,
                       require_operational_writer, require_registry_writer)

router = APIRouter(prefix="/api/v1/medical", tags=["medical"])


def _db(fn):
    """Run fn(conn); map DB errors to clean HTTP errors (never leak SQL)."""
    try:
        with get_connection() as conn:
            return fn(conn)
    except HTTPException:
        raise
    except pgerr.ForeignKeyViolation:
        raise HTTPException(422, "A referenced record does not exist.") from None
    except pgerr.CheckViolation:
        raise HTTPException(422, "A value is outside the allowed range.") from None
    except Exception:
        raise HTTPException(503, "Medical data store is unavailable.") from None


def _rows(table, order, p, extra=""):
    def go(conn):
        repo.audit(conn, p, "list", table)
        return conn.execute(f"SELECT * FROM {table} {extra} ORDER BY {order} LIMIT 1000").fetchall()
    return _db(go)


# ---------------------------------------------------------------- registries
@router.get("/hospitals")
def list_hospitals(p: Principal = Depends(require_medical_read)):
    return {"success": True, "hospitals": _rows("medical_hospitals", "name", p)}


@router.post("/hospitals", status_code=201)
def add_hospital(body: HospitalIn, p: Principal = Depends(require_registry_writer)):
    d = body.model_dump(); d["services"] = json.dumps(d["services"]); hid = repo.new_id("HOSP")
    def go(conn):
        row = conn.execute("INSERT INTO medical_hospitals (hospital_id,name,hospital_type,district,address,latitude,longitude,"
                           "contact_phone,coordinator_name,services,total_beds,icu_beds,created_by) VALUES "
                           "(%(hid)s,%(name)s,%(hospital_type)s,%(district)s,%(address)s,%(latitude)s,%(longitude)s,%(contact_phone)s,"
                           "%(coordinator_name)s,%(services)s,%(total_beds)s,%(icu_beds)s,%(by)s) RETURNING *",
                           {**d, "hid": hid, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_hospitals", {"id": hid})
        return row
    return {"success": True, "hospital": _db(go)}


@router.get("/hospitals/availability")
def hospital_availability(p: Principal = Depends(require_medical_read)):
    def go(conn):
        repo.audit(conn, p, "list", "hospital_availability")
        return conn.execute("SELECT DISTINCT ON (a.hospital_id) a.*, h.name FROM medical_hospital_availability a "
                            "JOIN medical_hospitals h USING (hospital_id) ORDER BY a.hospital_id, a.reported_at DESC").fetchall()
    return {"success": True, "availability": _db(go)}


@router.post("/hospitals/{hospital_id}/availability", status_code=201)
def report_availability(hospital_id: str, body: AvailabilityIn, p: Principal = Depends(require_registry_writer)):
    d = body.model_dump(); d["services_available"] = json.dumps(d["services_available"])
    def go(conn):
        if not conn.execute("SELECT 1 FROM medical_hospitals WHERE hospital_id=%s", (hospital_id,)).fetchone():
            raise HTTPException(404, "Hospital not found.")
        row = conn.execute("INSERT INTO medical_hospital_availability (hospital_id,status,beds_available,icu_available,"
                           "ventilators_available,oxygen_available,services_available,verified,note,reported_by) VALUES "
                           "(%(h)s,%(status)s,%(beds_available)s,%(icu_available)s,%(ventilators_available)s,%(oxygen_available)s,"
                           "%(services_available)s,%(verified)s,%(note)s,%(by)s) RETURNING *", {**d, "h": hospital_id, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "update", "hospital_availability", {"hospital_id": hospital_id})
        return row
    return {"success": True, "availability": _db(go)}


@router.get("/ambulances")
def list_ambulances(p: Principal = Depends(require_medical_read)):
    return {"success": True, "ambulances": _rows("medical_ambulances", "callsign", p)}


@router.post("/ambulances", status_code=201)
def add_ambulance(body: AmbulanceIn, p: Principal = Depends(require_registry_writer)):
    d = body.model_dump(); d["capabilities"] = json.dumps(d["capabilities"]); aid = repo.new_id("AMB")
    def go(conn):
        row = conn.execute("INSERT INTO medical_ambulances (ambulance_id,callsign,vehicle_type,base_hospital_id,capabilities,status,"
                           "latitude,longitude,status_reported_by,created_by) VALUES (%(id)s,%(callsign)s,%(vehicle_type)s,%(base_hospital_id)s,"
                           "%(capabilities)s,%(status)s,%(latitude)s,%(longitude)s,%(by)s,%(by)s) RETURNING *", {**d, "id": aid, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_ambulances", {"id": aid})
        return row
    return {"success": True, "ambulance": _db(go)}


@router.patch("/ambulances/{ambulance_id}/status")
def set_ambulance_status(ambulance_id: str, body: AmbulanceStatusIn, p: Principal = Depends(require_registry_writer)):
    def go(conn):
        row = conn.execute("UPDATE medical_ambulances SET status=%(s)s, latitude=COALESCE(%(lat)s,latitude), longitude=COALESCE(%(lon)s,longitude),"
                           "assigned_request_ref=%(ref)s, status_reported_by=%(by)s, status_reported_at=NOW() WHERE ambulance_id=%(id)s RETURNING *",
                           {"s": body.status, "lat": body.latitude, "lon": body.longitude, "ref": body.assigned_request_ref,
                            "by": p.user_id, "id": ambulance_id}).fetchone()
        if not row:
            raise HTTPException(404, "Ambulance not found.")
        repo.audit(conn, p, "update", "medical_ambulances", {"id": ambulance_id, "status": body.status})
        return row
    return {"success": True, "ambulance": _db(go)}


@router.get("/resources")
def list_resources(p: Principal = Depends(require_medical_read)):
    return {"success": True, "resources": _rows("medical_resources", "name", p)}


@router.post("/resources", status_code=201)
def add_resource(body: ResourceIn, p: Principal = Depends(require_registry_writer)):
    rid = repo.new_id("RES")
    def go(conn):
        row = conn.execute("INSERT INTO medical_resources (resource_id,name,category,unit,quantity_available,minimum_required,location_type,"
                           "location_ref,location_label,verified,reported_by) VALUES (%(id)s,%(name)s,%(category)s,%(unit)s,%(quantity_available)s,"
                           "%(minimum_required)s,%(location_type)s,%(location_ref)s,%(location_label)s,%(verified)s,%(by)s) RETURNING *",
                           {**body.model_dump(), "id": rid, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_resources", {"id": rid})
        return row
    return {"success": True, "resource": _db(go)}


@router.patch("/resources/{resource_id}")
def update_resource(resource_id: str, body: ResourceUpdateIn, p: Principal = Depends(require_registry_writer)):
    def go(conn):
        row = conn.execute("UPDATE medical_resources SET quantity_available=%(q)s, minimum_required=COALESCE(%(m)s,minimum_required), verified=%(v)s,"
                           "reported_by=%(by)s, reported_at=NOW() WHERE resource_id=%(id)s RETURNING *",
                           {"q": body.quantity_available, "m": body.minimum_required, "v": body.verified, "by": p.user_id, "id": resource_id}).fetchone()
        if not row:
            raise HTTPException(404, "Resource not found.")
        repo.audit(conn, p, "update", "medical_resources", {"id": resource_id})
        return row
    return {"success": True, "resource": _db(go)}


# ---------------------------------------------------------------- operations
@router.get("/transfers")
def list_transfers(p: Principal = Depends(require_medical_read)):
    return {"success": True, "transfers": _rows("medical_transfers", "requested_at DESC", p)}


@router.post("/transfers", status_code=201)
def add_transfer(body: TransferIn, p: Principal = Depends(require_operational_writer)):
    tid = repo.new_id("TRF")
    def go(conn):
        row = conn.execute("INSERT INTO medical_transfers (transfer_id,request_ref,patient_ref,from_label,from_hospital_id,to_label,to_hospital_id,"
                           "ambulance_id,note,requested_by) VALUES (%(id)s,%(request_ref)s,%(patient_ref)s,%(from_label)s,%(from_hospital_id)s,"
                           "%(to_label)s,%(to_hospital_id)s,%(ambulance_id)s,%(note)s,%(by)s) RETURNING *", {**body.model_dump(), "id": tid, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_transfers", {"id": tid})
        return row
    return {"success": True, "transfer": _db(go)}


@router.patch("/transfers/{transfer_id}/status")
def set_transfer_status(transfer_id: str, body: TransferStatusIn, p: Principal = Depends(require_operational_writer)):
    def go(conn):
        row = conn.execute("UPDATE medical_transfers SET status=%(s)s, ambulance_id=COALESCE(%(a)s,ambulance_id), note=COALESCE(%(n)s,note),"
                           "updated_at=NOW() WHERE transfer_id=%(id)s RETURNING *",
                           {"s": body.status, "a": body.ambulance_id, "n": body.note, "id": transfer_id}).fetchone()
        if not row:
            raise HTTPException(404, "Transfer not found.")
        repo.audit(conn, p, "update", "medical_transfers", {"id": transfer_id, "status": body.status})
        return row
    return {"success": True, "transfer": _db(go)}


@router.get("/field-updates")
def list_updates(p: Principal = Depends(require_medical_read)):
    return {"success": True, "updates": _rows("medical_field_updates", "created_at DESC", p)}


@router.post("/field-updates", status_code=201)
def add_update(body: FieldUpdateIn, p: Principal = Depends(require_operational_writer)):
    uid = repo.new_id("UPD")
    def go(conn):
        row = conn.execute("INSERT INTO medical_field_updates (update_id,request_ref,update_type,note,team_label,created_by) VALUES "
                           "(%(id)s,%(request_ref)s,%(update_type)s,%(note)s,%(team_label)s,%(by)s) RETURNING *", {**body.model_dump(), "id": uid, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_field_updates", {"id": uid})
        return row
    out = _db(go)
    service.refresh_quietly("field_update")
    return {"success": True, "update": out}


@router.get("/coordination-requests")
def list_coord(p: Principal = Depends(require_medical_read)):
    return {"success": True, "requests": _rows("medical_coordination_requests", "created_at DESC", p)}


@router.post("/coordination-requests", status_code=201)
def add_coord(body: CoordinationIn, p: Principal = Depends(require_operational_writer)):
    cid = repo.new_id("COORD"); d = body.model_dump(); origin = "ai_suggestion_confirmed_by_officer" if d.pop("from_ai_suggestion") else "officer"
    def go(conn):
        row = conn.execute("INSERT INTO medical_coordination_requests (request_id,to_department,related_request_ref,need_type,details,priority,origin,created_by)"
                           " VALUES (%(id)s,%(to_department)s,%(related_request_ref)s,%(need_type)s,%(details)s,%(priority)s,%(o)s,%(by)s) RETURNING *",
                           {**d, "id": cid, "o": origin, "by": p.user_id}).fetchone()
        repo.audit(conn, p, "create", "medical_coordination_requests", {"id": cid})
        return row
    return {"success": True, "request": _db(go)}


@router.patch("/coordination-requests/{request_id}")
def update_coord(request_id: str, body: CoordinationUpdateIn, p: Principal = Depends(require_operational_writer)):
    def go(conn):
        row = conn.execute("UPDATE medical_coordination_requests SET status=%(s)s, response_note=%(n)s, responded_by=%(by)s, responded_at=NOW(),"
                           "updated_at=NOW() WHERE request_id=%(id)s RETURNING *", {"s": body.status, "n": body.response_note, "by": p.user_id, "id": request_id}).fetchone()
        if not row:
            raise HTTPException(404, "Coordination request not found.")
        repo.audit(conn, p, "update", "medical_coordination_requests", {"id": request_id})
        return row
    return {"success": True, "request": _db(go)}


# ---------------------------------------------------------------- AI
def _analysis(p, trigger):
    return _db(lambda conn: service.refresh(conn, trigger, p.user_id))


@router.get("/ai/overview")
def ai_overview(p: Principal = Depends(require_medical_read)):
    res = _analysis(p, "overview_view")
    return {"success": True, "summary": res["summary"], "snapshot_saved": res["snapshot_saved"]}


@router.get("/ai/requests")
def ai_requests(detail: bool = False, review_level: Optional[str] = None, p: Principal = Depends(require_medical_read)):
    res = _db(lambda conn: service.run_analysis(conn))
    items = [q for q in res["requests"] if not review_level or q["review_level"] == review_level]
    if detail:
        _db(lambda conn: repo.audit(conn, p, "detail_list", "ai_requests", {"count": len(items)}))
        return {"success": True, "detail": True, "requests": [engine.detail_request(q) for q in items]}
    return {"success": True, "detail": False, "requests": [engine.coarse_request(q) for q in items]}


@router.get("/ai/requests/{ref}")
def ai_request_detail(ref: str, p: Principal = Depends(require_medical_read)):
    res = _db(lambda conn: service.run_analysis(conn))
    q = next((x for x in res["requests"] if x["ref"] == ref), None)
    if not q:
        raise HTTPException(404, "Request not found or not flagged for medical review.")
    _db(lambda conn: repo.audit(conn, p, "detail_read", "ai_request", {"ref": ref}))
    return {"success": True, "request": engine.detail_request(q)}


@router.post("/ai/requests/{ref}/review", status_code=201)
def ai_review(ref: str, body: ReviewIn, p: Principal = Depends(require_operational_writer)):
    if body.clinically_verified and body.decision != "confirm_flag":
        raise HTTPException(422, "clinically_verified can only accompany confirm_flag.")
    def go(conn):
        row = conn.execute("INSERT INTO medical_ai_reviews (request_ref,decision,clinically_verified,note,reviewer_id,reviewer_role) VALUES "
                           "(%s,%s,%s,%s,%s,%s) RETURNING *", (ref, body.decision, body.clinically_verified, body.note, p.user_id, p.department_role)).fetchone()
        repo.audit(conn, p, "review", "ai_request", {"ref": ref, "decision": body.decision})
        return row
    return {"success": True, "review": _db(go)}


@router.get("/ai/demand")
def ai_demand(p: Principal = Depends(require_medical_read)):
    s = _analysis(p, "demand_view")["summary"]
    return {"success": True, "demand": s["demand"], "requirements": s["requirements"]}


@router.get("/ai/capacity")
def ai_capacity(p: Principal = Depends(require_medical_read)):
    s = _analysis(p, "capacity_view")["summary"]
    return {"success": True, "capacity": s["capacity"], "coordination": s["coordination"], "data_quality": s["data_quality"]}


@router.get("/ai/report")
def ai_report(p: Principal = Depends(require_medical_read)):
    res = _analysis(p, "report_view")
    return {"success": True, "report": res["report_text"], "generated_at": res["summary"]["generated_at"],
            "narrative_source": "deterministic", "disclaimer": res["summary"]["disclaimer"]}


@router.get("/ai/reports")
def ai_reports(limit: int = Query(20, ge=1, le=100), p: Principal = Depends(require_medical_read)):
    def go(conn):
        repo.audit(conn, p, "list", "ai_reports")
        return conn.execute("SELECT snapshot_id, generated_at, trigger, narrative_source, report_text FROM medical_ai_snapshots "
                            "ORDER BY generated_at DESC LIMIT %s", (limit,)).fetchall()
    return {"success": True, "reports": _db(go)}


@router.post("/ai/events")
def ai_event(p: Principal = Depends(require_event_trigger)):
    """EventBridge/SQS consumer or an officer asks for a re-analysis. Takes no payload: it re-reads the database."""
    res = _db(lambda conn: service.refresh(conn, "event", p.user_id))
    return {"success": True, "snapshot_saved": res["snapshot_saved"], "generated_at": res["summary"]["generated_at"]}
