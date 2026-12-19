"""Authentication endpoints backed by the PostgreSQL ``users`` table.

Covers registration (citizen instant access, department accounts pending
hierarchical verification), sign-in with a signed bearer token, profile updates
and the approval queue used by the Approvals page.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import (
    DEPARTMENTS,
    Principal,
    _jwt_secret,
    auth_mode,
    current_principal,
    get_approver,
    hash_password,
    verify_password,
)
from .db import get_connection

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PASSWORD_KEY = "pbkdf2_sha256"


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(min_length=5, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    accountType: str = "citizen"
    department: Optional[str] = None
    departmentRole: Optional[str] = None
    organization: Optional[str] = None
    location: Optional[str] = None
    supportingDocument: Optional[str] = None


class LoginIn(BaseModel):
    email: str
    password: str


class ProfileIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    phone: Optional[str] = Field(default=None, max_length=40)


class DecideIn(BaseModel):
    decision: str


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10].upper()}"


def _db_error(exc: Exception) -> HTTPException:
    logging.getLogger("aegis.auth").exception("auth database operation failed")
    return HTTPException(
        503,
        "Authentication service is unavailable. Check backend/.env, DATABASE_URL and database connectivity.",
    )


def _session_user(row: Dict[str, Any]) -> Dict[str, Any]:
    role = row.get("role") or "citizen"
    if role not in ("citizen", "department", "admin"):
        role = "citizen"
    return {
        "id": row["id"],
        "name": row.get("full_name") or "",
        "email": row.get("email") or "",
        "phone": row.get("phone") or "",
        "role": role,
        "department": row.get("department") or "",
        "departmentRole": row.get("department_role") or row.get("departmentRole") or "",
    }


def _request_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": row["request_id"],
        "userId": row.get("user_id"),
        "name": row.get("full_name") or "",
        "email": row.get("email") or "",
        "phone": row.get("phone") or "",
        "department": row.get("department") or "",
        "departmentRole": row.get("requested_role") or "",
        "organization": row.get("organization") or "",
        "location": row.get("location") or "",
        "supportingDocument": row.get("supporting_document") or "",
        "approver": row.get("approver") or get_approver(row.get("requested_role")),
        "status": row.get("status") or "Pending",
        "createdAt": row.get("created_at").isoformat() if row.get("created_at") else None,
    }


def _reviewer_role(principal: Principal) -> str:
    if principal.role == "admin":
        return "Super Admin"
    return principal.department_role or ""


def _can_review(reviewer: str, approver: str) -> bool:
    if reviewer == "Super Admin":
        return True
    if reviewer == "Admin":
        return approver == "Admin"
    return approver == reviewer


def _issue_session(row: Dict[str, Any]) -> Dict[str, Any]:
    from .auth import create_access_token

    user = _session_user(row)
    token = create_access_token(
        user_id=user["id"],
        email=user["email"],
        name=user["name"],
        role=user["role"],
        department=user["department"],
        department_role=user["departmentRole"],
    )
    return {"success": True, "user": user, "token": token}


@router.post("/register", status_code=201)
def register(payload: RegisterIn):
    # Fail early if local authentication is not configured.
    if auth_mode() != "local":
        raise HTTPException(400, "Registration is only available when AEGIS_AUTH_MODE=local.")
    _jwt_secret()

    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    account_type = (payload.accountType or "citizen").strip().lower()
    if account_type not in ("citizen", "department"):
        raise HTTPException(422, "accountType must be citizen or department.")
    name = payload.name.strip()
    phone = payload.phone.strip()

    department = (payload.department or "").strip()
    dept_role = (payload.departmentRole or "").strip()
    if account_type == "department":
        if department not in DEPARTMENTS:
            raise HTTPException(422, "Select a valid department.")
        if dept_role not in DEPARTMENTS[department]:
            raise HTTPException(422, "Select a valid role for the selected department.")
        if not (payload.organization or "").strip() or not (payload.location or "").strip():
            raise HTTPException(422, "Enter your organization name and operating location.")
    password_hash = hash_password(payload.password)
    user_id = f"aegis-{uuid4().hex[:10]}"
    try:
        with get_connection() as conn:
            existing = conn.execute("SELECT id FROM users WHERE lower(email) = %s", (email,)).fetchone()
            if existing:
                raise HTTPException(409, "An account with this email already exists.")
            if account_type == "citizen":
                row = conn.execute(
                    """INSERT INTO users (id, email, full_name, phone, role, department, approval_status, password_hash)
                       VALUES (%s,%s,%s,%s,'citizen','','approved',%s) RETURNING *""",
                    (user_id, email, name, phone, password_hash),
                ).fetchone()
                return _issue_session(row)

            approver = get_approver(dept_role)
            row = conn.execute(
                """INSERT INTO users (id, email, full_name, phone, role, department, approval_status, password_hash)
                   VALUES (%s,%s,%s,%s,'department',%s,'pending',%s) RETURNING *""",
                (user_id, email, name, phone, department, password_hash),
            ).fetchone()
            # department_role is added as an optional column by ensure_schema
            conn.execute("UPDATE users SET department_role = %s WHERE id = %s", (dept_role, user_id))
            conn.execute(
                """INSERT INTO verification_requests
                   (request_id, user_id, requested_role, department, status, approver, organization, location, supporting_document)
                   VALUES (%s,%s,%s,%s,'Pending',%s,%s,%s,%s)""",
                (
                    _new_id("VR"), user_id, dept_role, department, approver,
                    (payload.organization or "").strip(), (payload.location or "").strip(),
                    (payload.supportingDocument or "").strip(),
                ),
            )
        return {"success": True, "pending": True, "approver": approver}
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc


@router.post("/login")
def login(payload: LoginIn):
    if auth_mode() != "local":
        raise HTTPException(
            400,
            "Email/password sign-in is only available when AEGIS_AUTH_MODE=local. Sign in with Cognito instead.",
        )
    _jwt_secret()
    email = payload.email.strip().lower()
    if not email or not payload.password:
        raise HTTPException(422, "Email and password are required.")
    try:
        with get_connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE lower(email) = %s", (email,)).fetchone()
            if row and row.get("approval_status") == "pending":
                pending = conn.execute(
                    "SELECT approver FROM verification_requests WHERE user_id=%s AND status='Pending' ORDER BY created_at DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                approver = (pending or {}).get("approver") or get_approver(row.get("department_role"))
                raise HTTPException(
                    403,
                    f"Your registration is awaiting verification by {approver}. You cannot sign in until it is approved.",
                )
            if row and row.get("approval_status") == "rejected":
                raise HTTPException(
                    403, "Your registration was rejected. Please contact the approving authority."
                )
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc

    if not row or row.get("approval_status") != "approved" or not verify_password(payload.password, row.get("password_hash")):
        raise HTTPException(401, "Email or password is incorrect.")
    return _issue_session(row)


@router.get("/me")
def me(principal: Principal = Depends(current_principal)):
    return {"success": True, "user": principal.to_user()}


@router.patch("/profile")
def update_profile(payload: ProfileIn, principal: Principal = Depends(current_principal)):
    if principal.is_service:
        raise HTTPException(403, "Service principals cannot update a profile.")
    changes: Dict[str, Any] = {}
    if payload.name is not None:
        changes["full_name"] = payload.name.strip()
    if payload.phone is not None:
        changes["phone"] = payload.phone.strip()
    if not changes:
        return {"success": True, "user": principal.to_user()}
    try:
        with get_connection() as conn:
            sets = ", ".join(f"{k}=%s" for k in changes)
            row = conn.execute(
                f"UPDATE users SET {sets}, updated_at=NOW() WHERE id=%s RETURNING *",
                (*changes.values(), principal.user_id),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Account not found.")
        user = _session_user(row)
        # A fresh token keeps the display name in sync with the session.
        from .auth import create_access_token

        token = create_access_token(
            user_id=user["id"], email=user["email"], name=user["name"], role=user["role"],
            department=user["department"], department_role=user["departmentRole"],
        )
        return {"success": True, "user": user, "token": token}
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc


@router.get("/verification-requests")
def list_verification_requests(principal: Principal = Depends(current_principal)):
    if not principal.is_staff:
        raise HTTPException(403, "Department staff access is required.")
    reviewer = _reviewer_role(principal)
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT v.*, u.full_name, u.email, u.phone
                   FROM verification_requests v JOIN users u ON u.id = v.user_id
                   WHERE v.status = 'Pending'
                   ORDER BY v.created_at DESC"""
            ).fetchall()
    except Exception as exc:
        raise _db_error(exc) from exc
    items = [_request_row(r) for r in rows if _can_review(reviewer, r.get("approver") or get_approver(r.get("requested_role")))]
    return {"success": True, "requests": items, "reviewer": reviewer}


@router.post("/verification-requests/{request_id}/decide")
def decide_verification_request(request_id: str, payload: DecideIn, principal: Principal = Depends(current_principal)):
    if not principal.is_staff:
        raise HTTPException(403, "Department staff access is required.")
    decision = (payload.decision or "").strip()
    if decision.lower() not in ("approved", "rejected"):
        raise HTTPException(422, "decision must be Approved or Rejected.")
    decision = "Approved" if decision.lower() == "approved" else "Rejected"
    reviewer = _reviewer_role(principal)
    try:
        with get_connection() as conn:
            request = conn.execute(
                "SELECT * FROM verification_requests WHERE request_id=%s", (request_id,)
            ).fetchone()
            if not request:
                raise HTTPException(404, "Registration request not found.")
            if request["status"] != "Pending":
                raise HTTPException(409, "This registration request has already been decided.")
            approver = request.get("approver") or get_approver(request.get("requested_role"))
            if not _can_review(reviewer, approver):
                raise HTTPException(403, "You are not authorized to review this registration.")
            conn.execute(
                "UPDATE verification_requests SET status=%s, reviewed_by=%s, reviewed_at=NOW() WHERE request_id=%s",
                (decision, principal.user_id, request_id),
            )
            conn.execute(
                "UPDATE users SET approval_status=%s, updated_at=NOW() WHERE id=%s",
                (decision.lower(), request["user_id"]),
            )
            conn.execute(
                "INSERT INTO audit_logs (action, entity_type, entity_id, actor_id, department, new_value) VALUES (%s,%s,%s,%s,%s,%s::jsonb)",
                (
                    "registration_" + decision.lower(), "verification_request", request_id,
                    principal.user_id, principal.department,
                    json.dumps({"decision": decision, "reviewer": reviewer, "user_id": request["user_id"]}),
                ),
            )
            row = conn.execute(
                """SELECT v.*, u.full_name, u.email, u.phone
                   FROM verification_requests v JOIN users u ON u.id = v.user_id
                   WHERE v.request_id = %s""",
                (request_id,),
            ).fetchone()
        return {"success": True, "request": _request_row(row)}
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc) from exc


def ensure_bootstrap_admin() -> None:
    """Create the configured bootstrap administrator account if it does not exist."""
    email = os.getenv("AEGIS_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("AEGIS_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email or not password:
        return
    try:
        with get_connection() as conn:
            existing = conn.execute("SELECT id FROM users WHERE lower(email) = %s", (email,)).fetchone()
            if existing:
                return
            conn.execute(
                """INSERT INTO users (id, email, full_name, phone, role, department, department_role, approval_status, password_hash)
                   VALUES (%s,%s,'AEGIS Super Admin','','admin','Administration','Super Admin','approved',%s)""",
                ("aegis-bootstrap-super-admin", email, hash_password(password)),
            )
    except Exception:
        # Never block application startup on bootstrap failure.
        pass
