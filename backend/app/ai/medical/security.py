"""Authentication / RBAC for the Medical AI endpoints (integrated).

Delegates authentication to the shared AEGIS auth layer (``app.auth``) so the
Medical module accepts exactly the same bearer tokens as the rest of the
application (local HS256 session tokens or Amazon Cognito JWTs) and applies the
same department model: Medical Department roles are ``Medical Department Head``,
``Hospital Coordinator`` and ``Medical Staff``; Super Admin (role ``admin``) is
allowed read access.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException

from ...auth import Principal as AuthPrincipal, current_principal

HEAD = "Medical Department Head"
COORDINATOR = "Hospital Coordinator"
STAFF = "Medical Staff"
REGISTRY_WRITERS = {HEAD, COORDINATOR}
OPERATIONAL_WRITERS = {HEAD, COORDINATOR, STAFF}


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str                 # citizen | department | admin | service
    department: Optional[str]
    department_role: Optional[str]
    via: str = "user"         # user | service

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_medical(self):
        return self.role == "department" and (self.department or "").strip().lower() == "medical"

    @property
    def is_service(self):
        return self.via == "service"


def _convert(auth_principal: AuthPrincipal) -> Principal:
    return Principal(
        user_id=auth_principal.user_id,
        role=auth_principal.role,
        department=auth_principal.department,
        department_role=auth_principal.department_role,
        via=auth_principal.via,
    )


def get_principal(p: AuthPrincipal = Depends(current_principal)) -> Principal:
    return _convert(p)


def require_medical_read(p: Principal = Depends(get_principal)) -> Principal:
    if p.is_service or not (p.is_medical or p.is_admin):
        raise HTTPException(403, "Medical Department access is required.")
    return p


def _writer(allowed):
    def dep(p: Principal = Depends(get_principal)) -> Principal:
        if p.is_service or p.is_admin or not p.is_medical:
            raise HTTPException(403, "You are not permitted to change medical records.")
        if p.department_role not in allowed:
            raise HTTPException(403, "Your Medical Department role cannot perform this action.")
        return p
    return dep


require_registry_writer = _writer(REGISTRY_WRITERS)
require_operational_writer = _writer(OPERATIONAL_WRITERS)


def require_event_trigger(p: Principal = Depends(get_principal)) -> Principal:
    if p.is_service or p.is_medical or p.is_admin:
        return p
    raise HTTPException(403, "Not permitted.")
