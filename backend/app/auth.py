"""Unified authentication and authorization for the AEGIS API.

Two modes, configured by ``AEGIS_AUTH_MODE``:

* ``local`` (default) - accounts are stored in the PostgreSQL ``users`` table and
  signed-in users receive an HMAC-SHA256 (HS256) JWT issued by
  ``POST /api/v1/auth/login``. Requires ``AEGIS_JWT_SECRET``; without it every
  protected endpoint answers 503 (fail-closed).
* ``cognito`` - verifies an Amazon Cognito JWT (RS256, JWKS) using
  ``COGNITO_REGION``, ``COGNITO_USER_POOL_ID`` and ``COGNITO_APP_CLIENT_ID``.

Both modes produce the same :class:`Principal` so every AI module enforces the
same role / department / department-role rules as the frontend
(``Rescue``, ``Medical``, ``Food & Resources``, ``Security``, ``Administration``
with the department roles defined in ``DEPARTMENTS``).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set

from fastapi import Header, HTTPException

# ---------------------------------------------------------------------------
# Organisation model (mirrors frontend/src/services/authService.js DEPARTMENTS)
# ---------------------------------------------------------------------------
DEPARTMENTS: Dict[str, list[str]] = {
    "Administration": ["National Admin", "State Admin", "District Admin"],
    "Rescue": ["Rescue Department Head", "Rescue Team Head", "Rescue Team Member"],
    "Medical": ["Medical Department Head", "Hospital Coordinator", "Medical Staff"],
    "Food & Resources": [
        "Food & Resources Department Head",
        "Organization Coordinator",
        "Resource Team Member",
    ],
    "Security": ["Security Department Head", "Security Representative", "Security Personnel"],
}

# Super Admin is the role of the bootstrap account (role == "admin").
ADMIN_ROLES: Set[str] = {"Super Admin"}

APPROVER: Dict[str, str] = {
    "National Admin": "Super Admin",
    "State Admin": "National Admin",
    "District Admin": "State Admin",
    "Rescue Department Head": "Admin",
    "Rescue Team Head": "Rescue Department Head",
    "Rescue Team Member": "Rescue Team Head",
    "Medical Department Head": "Admin",
    "Hospital Coordinator": "Medical Department Head",
    "Medical Staff": "Hospital Coordinator",
    "Food & Resources Department Head": "Admin",
    "Organization Coordinator": "Food & Resources Department Head",
    "Resource Team Member": "Organization Coordinator",
    "Security Department Head": "Admin",
    "Security Representative": "Security Department Head",
    "Security Personnel": "Security Representative",
}

DEPARTMENT_ALIASES: Dict[str, str] = {
    "administration": "administration",
    "admin": "administration",
    "rescue": "rescue",
    "medical": "medical",
    "food & resources": "food-resources",
    "food and resources": "food-resources",
    "food_resources": "food-resources",
    "food-resources": "food-resources",
    "food resources": "food-resources",
    "security": "security",
}

DEPARTMENT_KEYS = {"administration", "rescue", "medical", "food-resources", "security"}


def department_key(department: Optional[str]) -> str:
    """Normalise a display department name (e.g. 'Food & Resources') to its key."""
    return DEPARTMENT_ALIASES.get((department or "").strip().lower(), "")


def get_approver(department_role: Optional[str]) -> str:
    return APPROVER.get(department_role or "", "Admin")


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str = ""
    name: str = ""
    role: str = "citizen"          # citizen | department | admin | service
    department: str = ""
    department_role: str = ""
    via: str = "user"              # user | service

    @property
    def is_admin(self) -> bool:
        """Super Admin (bootstrap administrator account)."""
        return self.role == "admin"

    @property
    def is_service(self) -> bool:
        return self.via == "service"

    @property
    def is_staff(self) -> bool:
        return self.role in ("department", "admin")

    @property
    def department_key(self) -> str:
        return department_key(self.department)

    @property
    def is_administration(self) -> bool:
        return self.is_admin or self.department_key == "administration"

    def to_user(self) -> Dict[str, Any]:
        return {
            "id": self.user_id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "department": self.department,
            "departmentRole": self.department_role,
        }


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def auth_mode() -> str:
    return (os.getenv("AEGIS_AUTH_MODE", "").strip().lower() or "local")


def _jwt_secret() -> str:
    secret = os.getenv("AEGIS_JWT_SECRET", "").strip()
    if len(secret) < 16:
        raise HTTPException(503, "Authentication is not configured: set AEGIS_JWT_SECRET (at least 16 characters).")
    return secret


def _token_ttl_seconds() -> int:
    try:
        minutes = int(os.getenv("AEGIS_TOKEN_TTL_MINUTES", "720"))
    except ValueError:
        minutes = 720
    return max(5, minutes) * 60


TOKEN_ISSUER = "aegis-api"


def create_access_token(
    *,
    user_id: str,
    email: str,
    name: str,
    role: str,
    department: str,
    department_role: str,
    now: Optional[float] = None,
) -> str:
    """Issue an HS256 access token for a locally authenticated user."""
    import jwt

    issued = int(now if now is not None else time.time())
    claims = {
        "sub": user_id,
        "email": email,
        "name": name,
        "role": role,
        "department": department,
        "departmentRole": department_role,
        "token_use": "access",
        "iss": TOKEN_ISSUER,
        "iat": issued,
        "exp": issued + _token_ttl_seconds(),
    }
    return jwt.encode(claims, _jwt_secret(), algorithm="HS256")


def hash_password(password: str, *, iterations: int = 210_000) -> str:
    import base64
    import hashlib

    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: Optional[str]) -> bool:
    import base64
    import binascii
    import hashlib
    import hmac

    if not stored or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = base64.b64decode(parts[2])
        expected = base64.b64decode(parts[3])
    except (ValueError, binascii.Error):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


# ---------------------------------------------------------------------------
# Token verification
# ---------------------------------------------------------------------------
def _bearer(authorization: Optional[str]) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentication required.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Authentication required.")
    return token


def _principal_from_claims(claims: Dict[str, Any]) -> Principal:
    role = str(claims.get("role") or claims.get("custom:role") or "citizen").strip().lower()
    if role not in ("citizen", "department", "admin"):
        # A department role stored directly in the role claim.
        all_roles = {r for roles in DEPARTMENTS.values() for r in roles}
        if str(claims.get("role") or claims.get("custom:role") or "").strip() in all_roles:
            role = "department"
            claims = {**claims, "departmentRole": claims.get("departmentRole") or claims.get("custom:departmentRole") or claims.get("role")}
        else:
            role = "citizen"
    department = str(claims.get("department") or claims.get("custom:department") or "").strip()
    dept_role = str(
        claims.get("departmentRole")
        or claims.get("custom:departmentRole")
        or claims.get("custom:department_role")
        or claims.get("department_role")
        or ""
    ).strip()
    if role == "admin" and not department:
        department = "Administration"
    if role == "admin" and not dept_role:
        dept_role = "Super Admin"
    return Principal(
        user_id=str(claims.get("sub") or claims.get("username") or claims.get("email") or ""),
        email=str(claims.get("email") or ""),
        name=str(claims.get("name") or claims.get("username") or claims.get("email") or ""),
        role=role,
        department=department,
        department_role=dept_role,
    )


def _from_local_token(token: str) -> Principal:
    import jwt

    mode = auth_mode()
    if mode != "local":
        raise HTTPException(503, "Authentication mode is misconfigured.")
    secret = _jwt_secret()
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=TOKEN_ISSUER,
            options={"require": ["exp", "sub", "iat"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired. Please sign in again.") from None
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token.") from None
    if str(claims.get("token_use") or "access") != "access":
        raise HTTPException(401, "Invalid token.")
    principal = _principal_from_claims(claims)
    if not principal.user_id:
        raise HTTPException(401, "Invalid token.")
    return principal


_jwk_client = None


def _signing_key(token: str):
    global _jwk_client
    import jwt

    region = os.getenv("COGNITO_REGION", "").strip()
    pool = os.getenv("COGNITO_USER_POOL_ID", "").strip()
    if not region or not pool:
        raise HTTPException(503, "Authentication is not configured: set COGNITO_REGION and COGNITO_USER_POOL_ID.")
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(
            f"https://cognito-idp.{region}.amazonaws.com/{pool}/.well-known/jwks.json"
        )
    return _jwk_client.get_signing_key_from_jwt(token).key


def _from_cognito_token(token: str) -> Principal:
    import jwt

    region = os.getenv("COGNITO_REGION", "").strip()
    pool = os.getenv("COGNITO_USER_POOL_ID", "").strip()
    client_id = (os.getenv("COGNITO_APP_CLIENT_ID") or os.getenv("COGNITO_CLIENT_ID") or "").strip()
    if not (region and pool and client_id):
        raise HTTPException(
            503,
            "Authentication is not configured: set COGNITO_REGION, COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID.",
        )
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool}"
    try:
        key = _signing_key(token)
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"verify_aud": False, "require": ["exp", "iss", "sub"]},
        )
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired. Please sign in again.") from None
    except Exception:
        raise HTTPException(401, "Invalid or expired token.") from None
    if claims.get("aud") != client_id and claims.get("client_id") != client_id:
        raise HTTPException(401, "Invalid token audience.")
    groups = claims.get("cognito:groups") or []
    if isinstance(groups, str):
        groups = [groups]
    if not claims.get("role") and not claims.get("custom:role") and "admin" in [str(g).lower() for g in groups]:
        claims = {**claims, "role": "admin"}
    return _principal_from_claims(claims)


def authenticate_token(token: str) -> Principal:
    mode = auth_mode()
    if mode == "local":
        return _from_local_token(token)
    if mode == "cognito":
        return _from_cognito_token(token)
    raise HTTPException(503, "Authentication mode is not configured. Set AEGIS_AUTH_MODE to local or cognito.")


def current_principal(
    authorization: Optional[str] = Header(default=None),
    x_aegis_service_token: Optional[str] = Header(default=None, alias="X-AEGIS-Service-Token"),
) -> Principal:
    """FastAPI dependency: resolve the caller's Principal or fail closed."""
    mode = auth_mode()
    if mode not in ("local", "cognito"):
        raise HTTPException(503, "Authentication mode is not configured. Set AEGIS_AUTH_MODE to local or cognito.")
    if x_aegis_service_token is not None:
        import hmac

        configured = os.getenv("AEGIS_SERVICE_TOKEN", "").strip()
        if configured and hmac.compare_digest(x_aegis_service_token, configured):
            return Principal(user_id="service:event-consumer", role="service", via="service")
        raise HTTPException(401, "Invalid service token.")
    return authenticate_token(_bearer(authorization))


def optional_principal(
    authorization: Optional[str] = Header(default=None),
) -> Optional[Principal]:
    """FastAPI dependency: resolve the caller if a valid bearer token is present, else None.

    Used only by public emergency-intake endpoints that also accept anonymous users.
    """
    if not authorization:
        return None
    try:
        return authenticate_token(_bearer(authorization))
    except HTTPException:
        return None


# ---------------------------------------------------------------------------
# Authorization helpers
# ---------------------------------------------------------------------------
def require_authenticated(principal: Principal = None) -> Principal:  # pragma: no cover - helper alias
    return principal


def assert_department(principal: Principal, key: str) -> None:
    """Allow a department's own staff (or Super Admin)."""
    if principal.is_admin:
        return
    if principal.role == "department" and principal.department_key == key:
        return
    raise HTTPException(403, f"You do not have permission to access the {key.replace('-', ' ').title()} module.")


def assert_staff(principal: Principal) -> None:
    if principal.is_staff:
        return
    raise HTTPException(403, "Department staff access is required.")
