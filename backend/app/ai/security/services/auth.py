"""Authorization for Security AI. Fails closed.

API Gateway's Cognito authorizer validates the JWT signature/expiry and injects claims into
requestContext.authorizer. This module refuses any request without such claims, re-checks `exp`,
and enforces department + departmentRole from environment-configured claim names.

ASSUMPTION: the real AEGIS claim names/role values were not supplied. Defaults below follow the
`department` / `departmentRole` model named in the task and MUST be confirmed (docs/ENDPOINT_MAPPING.md).
"""
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class Principal:
    subject: str
    department: str
    role: str


def _csv(name: str, default: str) -> Set[str]:
    return {x.strip().lower() for x in os.getenv(name, default).split(",") if x.strip()}


def _claims(event: Dict[str, Any]) -> Dict[str, Any]:
    ctx = event.get("requestContext")
    auth = ctx.get("authorizer") if isinstance(ctx, dict) else None
    if not isinstance(auth, dict):
        return {}
    claims = auth.get("claims")
    if not claims and isinstance(auth.get("jwt"), dict):  # HTTP API (v2) shape
        claims = auth["jwt"].get("claims")
    return claims if isinstance(claims, dict) else {}


def _norm(v: Any) -> str:
    return v.strip().lower() if isinstance(v, str) else ""


def authorize(event: Dict[str, Any], now: Optional[float] = None) -> Principal:
    claims = _claims(event)
    if not claims:
        raise HttpError(401, "Authentication required")
    exp = claims.get("exp")
    if exp is not None:
        try:
            if float(exp) <= (now if now is not None else time.time()):
                raise HttpError(401, "Token expired")
        except (TypeError, ValueError):
            raise HttpError(401, "Invalid token claims")
    if _norm(claims.get("token_use")) not in {"", "id", "access"}:
        raise HttpError(401, "Invalid token")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise HttpError(401, "Invalid token claims")

    dept_claim = os.getenv("AUTH_DEPARTMENT_CLAIM", "custom:department")
    role_claim = os.getenv("AUTH_ROLE_CLAIM", "custom:departmentRole")
    dept, role = _norm(claims.get(dept_claim)), _norm(claims.get(role_claim))
    if not dept or not role:
        raise HttpError(403, "Department and role claims required")
    if dept not in _csv("SECURITY_AI_ALLOWED_DEPARTMENTS", "security"):
        raise HttpError(403, "Not authorized for Security AI")
    allowed_roles = _csv("SECURITY_AI_ALLOWED_ROLES", "")
    if allowed_roles and role not in allowed_roles:
        raise HttpError(403, "Role not authorized for Security AI")
    return Principal(subject=sub, department=dept, role=role)
