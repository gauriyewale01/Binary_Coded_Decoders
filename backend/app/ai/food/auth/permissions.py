"""Fail-closed authentication and authorization for Food & Resources AI.

Authentication relies on API Gateway's verified authorizer context (Cognito
user pool or JWT authorizer). The handler never reads roles, departments or
permissions from client headers, body or query parameters and never bypasses
authentication (the original Gemini ZIP had a fail-open "local dev" branch).

Claim names are configurable in ``Settings`` because the exact AEGIS Cognito
schema was not included with the module; the defaults cover the common
Cognito custom attributes (``custom:role``, ``custom:department``,
``custom:departmentRole``, ``custom:permissions``) plus ``cognito:groups``.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional, Set

from app.ai.food.config import Settings
from app.ai.food.exceptions import AuthenticationError, AuthorizationError


@dataclass
class Principal:
    subject: str
    roles: Set[str] = field(default_factory=set)
    departments: Set[str] = field(default_factory=set)
    department_roles: Set[str] = field(default_factory=set)
    permissions: Set[str] = field(default_factory=set)
    groups: Set[str] = field(default_factory=set)
    claims: Dict[str, Any] = field(default_factory=dict)

    def has_permission(self, permissions: Iterable[str]) -> bool:
        wanted = {p.strip().lower() for p in permissions if p and p.strip()}
        if not wanted:
            return False
        granted_set = set(self.permissions)
        if granted_set & wanted:
            return True
        if "*" in granted_set:
            return True
        for granted in granted_set:
            if granted.endswith(":*") and any(item.startswith(granted[:-1]) for item in wanted):
                return True
        return False


def _extract_claims(event: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(event, dict):
        raise AuthenticationError("Invalid API Gateway event")
    request_context = event.get("requestContext")
    if not isinstance(request_context, dict):
        raise AuthenticationError("Missing authentication context")
    authorizer = request_context.get("authorizer")
    if not isinstance(authorizer, dict):
        raise AuthenticationError("Missing authentication claims")

    claims: Any = None
    if isinstance(authorizer.get("claims"), dict):
        claims = authorizer["claims"]
    elif isinstance(authorizer.get("claims"), str):
        try:
            parsed = json.loads(authorizer["claims"])
        except (json.JSONDecodeError, TypeError):
            parsed = None
        if isinstance(parsed, dict):
            claims = parsed
    elif isinstance(authorizer.get("jwt"), dict):
        jwt_claims = authorizer["jwt"].get("claims")
        if isinstance(jwt_claims, dict):
            claims = jwt_claims
        elif isinstance(jwt_claims, str):
            try:
                parsed = json.loads(jwt_claims)
            except (json.JSONDecodeError, TypeError):
                parsed = None
            if isinstance(parsed, dict):
                claims = parsed

    if not isinstance(claims, dict) or not claims:
        raise AuthenticationError("Missing or invalid authentication claims")
    return claims


def _numeric_claim(claims: Dict[str, Any], name: str) -> Optional[float]:
    if name not in claims:
        return None
    value = claims[name]
    if isinstance(value, bool):
        raise AuthenticationError(f"Invalid authentication claim: {name}")
    if isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            raise AuthenticationError(f"Invalid authentication claim: {name}")
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise AuthenticationError(f"Invalid authentication claim: {name}") from exc
    raise AuthenticationError(f"Invalid authentication claim: {name}")


def _claim_values(claims: Dict[str, Any], names: Iterable[str]) -> Set[str]:
    values: Set[str] = set()
    for name in names:
        if name not in claims:
            continue
        raw = claims[name]
        if isinstance(raw, str):
            for part in raw.replace(" ", ",").split(","):
                part = part.strip().lower()
                if part:
                    values.add(part)
        elif isinstance(raw, (list, tuple, set)):
            for item in raw:
                if isinstance(item, str):
                    for part in item.replace(" ", ",").split(","):
                        part = part.strip().lower()
                        if part:
                            values.add(part)
    return values


def validate_claims(
    claims: Dict[str, Any],
    settings: Settings,
    *,
    now_epoch: Optional[float] = None,
) -> None:
    now = time.time() if now_epoch is None else now_epoch
    skew = settings.auth_clock_skew_seconds

    token_use = claims.get("token_use")
    if token_use is not None and str(token_use).strip().lower() not in ("access", "id"):
        raise AuthenticationError("Unsupported authentication token type")

    exp = _numeric_claim(claims, "exp")
    if exp is None:
        raise AuthenticationError("Authentication token is missing expiry claim")
    if now > exp + skew:
        raise AuthenticationError("Authentication token expired")
    nbf = _numeric_claim(claims, "nbf")
    if nbf is not None and now + skew < nbf:
        raise AuthenticationError("Authentication token not yet valid")
    iat = _numeric_claim(claims, "iat")
    if iat is not None and iat > now + skew:
        raise AuthenticationError("Authentication token issued in the future")

    if settings.cognito_client_id:
        expected = settings.cognito_client_id.strip()
        aud = claims.get("aud") or claims.get("client_id")
        if isinstance(aud, str):
            audiences = {part.strip() for part in aud.split(",") if part.strip()}
        elif isinstance(aud, (list, tuple, set)):
            audiences = {str(part).strip() for part in aud if str(part).strip()}
        else:
            audiences = set()
        if expected not in audiences:
            raise AuthenticationError("Authentication token audience mismatch")


def _build_principal(claims: Dict[str, Any], settings: Settings) -> Principal:
    roles = _claim_values(claims, settings.role_claims)
    departments = _claim_values(claims, settings.department_claims)
    department_roles = _claim_values(claims, settings.department_role_claims)
    permissions = _claim_values(claims, settings.permission_claims)
    groups = _claim_values(claims, ("cognito:groups",))
    roles = roles | groups
    return Principal(
        subject=str(claims.get("sub") or claims.get("username") or claims.get("email") or "unknown"),
        roles=roles,
        departments=departments,
        department_roles=department_roles,
        permissions=permissions,
        groups=groups,
        claims=claims,
    )


def authenticate_and_authorize(
    event: Dict[str, Any],
    settings: Settings,
    *,
    now_epoch: Optional[float] = None,
) -> Principal:
    """Extract and validate claims, then enforce Food & Resources AI access."""
    claims = _extract_claims(event)
    validate_claims(claims, settings, now_epoch=now_epoch)
    principal = _build_principal(claims, settings)

    allowed_roles = {r.lower() for r in settings.allowed_roles}
    allowed_departments = {d.lower() for d in settings.allowed_departments}
    allowed_dept_roles = {r.lower() for r in settings.allowed_department_roles}
    access_permissions = {p.lower() for p in settings.ai_access_permissions}

    role_ok = bool(principal.roles & allowed_roles)
    dept_ok = bool(
        (principal.departments & allowed_departments)
        and (principal.department_roles & allowed_dept_roles)
    )
    permission_ok = principal.has_permission(access_permissions)

    if not (role_ok or dept_ok or permission_ok):
        raise AuthorizationError(
            "Food & Resources AI access requires an authorised Food & Resources role, "
            "department with departmentRole, or explicit permission"
        )
    return principal


def can_view_sensitive_inventory(principal: Principal, settings: Settings) -> bool:
    """Whether the principal may see sensitive inventory/distribution details.

    Everyone authorised for the module sees aggregate shortage/surplus figures,
    but warehouse/organisation identities, coordinates and assignment details
    are only returned to principals holding a Food & Resources officer/head/
    administrator role or a sensitive-data permission. Others get a redacted
    view (``sensitivity_redacted: true``).
    """
    sensitive_roles = {r.lower() for r in settings.sensitive_roles}
    sensitive_dept_roles = {r.lower() for r in settings.sensitive_department_roles}
    sensitive_permissions = {p.lower() for p in settings.sensitive_permissions}

    if principal.roles & sensitive_roles:
        return True
    if (principal.departments & {d.lower() for d in settings.allowed_departments}) and (
        principal.department_roles & sensitive_dept_roles
    ):
        return True
    if principal.has_permission(sensitive_permissions):
        return True
    return False


def to_epoch(dt: Optional[datetime] = None) -> float:
    value = dt or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()
