"""Public (unauthenticated) read-only feeds expected by the citizen frontend.

Privacy: the public incident feed returns only incidents whose status shows the
response authority has accepted them, never includes free-text descriptions,
reporter ids or exact addresses, and rounds coordinates to two decimals (~1 km)
so victim locations are not exposed.
"""
from __future__ import annotations

import json
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, assert_staff, current_principal
from .db import get_connection

router = APIRouter(prefix="/api/v1", tags=["Public feeds"])

PUBLIC_INCIDENT_STATUSES = {
    "verified", "assigned", "acknowledged", "in progress", "on hold", "blocked",
    "resolved", "completed",
}
PUBLIC_RELIEF_STATUSES = {"active", "open", "verified"}


@router.get("/public/incidents")
def public_incidents():
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT incident_id, category, hazard_type, severity, latitude, longitude, status, created_at, updated_at FROM incidents ORDER BY created_at DESC LIMIT 500"
            ).fetchall()
    except Exception:
        raise HTTPException(503, "Public incident feed is unavailable.") from None
    items = []
    for row in rows:
        if (row.get("status") or "").strip().lower() not in PUBLIC_INCIDENT_STATUSES:
            continue
        hazard = row.get("hazard_type") or row.get("category") or "Incident"
        items.append(
            {
                "incident_id": row["incident_id"],
                "title": f"{hazard} incident",
                "description": f"Reported {hazard} incident (location generalised for public view).",
                "category": row.get("category"),
                "hazard_type": row.get("hazard_type"),
                "severity": row.get("severity"),
                "latitude": round(float(row["latitude"]), 2),
                "longitude": round(float(row["longitude"]), 2),
                "status": row.get("status"),
                "approximate": True,
                "public_visible": True,
                "created_at": row.get("created_at"),
                "updated_at": row.get("updated_at"),
            }
        )
    return {"success": True, "incidents": items, "count": len(items)}


@router.get("/public/relief-centres")
def public_relief_centres():
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM department_records WHERE resource_type='evacuations' ORDER BY created_at DESC LIMIT 300"
            ).fetchall()
    except Exception:
        raise HTTPException(503, "Public relief-centre feed is unavailable.") from None
    centres = []
    for row in rows:
        if (row.get("status") or "").strip().lower() not in PUBLIC_RELIEF_STATUSES:
            continue
        data = row.get("data") if isinstance(row.get("data"), dict) else {}
        name = data.get("shelter") or data.get("shelter_name") or data.get("assembly_point") or row.get("title")
        centres.append(
            {
                "id": row["record_id"],
                "name": name,
                "address": row.get("location") or data.get("address") or "",
                "location": row.get("location") or data.get("address") or "",
                "phone": data.get("contact_phone") or data.get("phone"),
                "status": row.get("status"),
            }
        )
    return {"success": True, "centres": centres, "count": len(centres)}


@router.get("/public/announcements")
def public_announcements(limit: int = 50):
    limit = max(1, min(limit, 200))
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT notification_id, title, message, created_at FROM aegis_notifications
                   WHERE event_type='public_announcement' ORDER BY created_at DESC LIMIT %s""",
                (limit,),
            ).fetchall()
    except Exception:
        raise HTTPException(503, "Public announcements feed is unavailable.") from None
    return {
        "success": True,
        "announcements": [
            {
                "id": row["notification_id"],
                "title": row.get("title"),
                "body": row.get("message"),
                "created_at": row.get("created_at"),
            }
            for row in rows
        ],
        "count": len(rows),
    }


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=5000)


@router.post("/admin/announcements", status_code=201)
def create_announcement(payload: AnnouncementIn, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    from .main import new_id

    notification_id = new_id("ANN")
    try:
        with get_connection() as conn:
            row = conn.execute(
                """INSERT INTO aegis_notifications (notification_id, target_department, event_type, title, message, metadata)
                   VALUES (%s,'all','public_announcement',%s,%s,%s::jsonb) RETURNING *""",
                (notification_id, payload.title.strip(), payload.body.strip(),
                 json.dumps({"created_by": principal.user_id})),
            ).fetchone()
    except Exception:
        raise HTTPException(503, "Could not publish the announcement.") from None
    return {"success": True, "announcement": {
        "id": row["notification_id"], "title": row["title"], "body": row["message"], "created_at": row["created_at"],
    }}
