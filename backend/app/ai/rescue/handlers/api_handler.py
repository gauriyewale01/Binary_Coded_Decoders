"""API Gateway Lambda handler for AEGIS Rescue AI with fail-closed RBAC."""
import json
import logging
import os
from typing import Any, Dict, Optional

from app.ai.rescue.adapters.aegis_client import AegisBackendClient, AegisBackendError
from app.ai.rescue.models.contracts import ValidationError
from app.ai.rescue.services.analyzer import RescueAIAnalyzer

logger = logging.getLogger("aegis.rescue_ai")
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

# Exact role names from AEGIS frontend/src/services/authService.js
ALLOWED_RESCUE_ROLES = {
    "Rescue Department Head",
    "Rescue Team Head",
    "Rescue Team Member",
}
ALLOWED_ADMIN_ROLES = {
    "Super Admin",
    "National Admin",
    "State Admin",
    "District Admin",
}


def _resp(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    origin = os.getenv("CORS_ALLOW_ORIGIN", "http://localhost:5173")
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
        },
        "body": json.dumps(body, ensure_ascii=False),
    }


def _extract_claims(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ctx = event.get("requestContext") or {}
    authorizer = ctx.get("authorizer") or {}
    claims = authorizer.get("claims") or (authorizer.get("jwt") or {}).get("claims")
    return claims if isinstance(claims, dict) and claims else None


def _is_authorized(event: Dict[str, Any]) -> bool:
    """Fail-closed authorization matching AEGIS department & departmentRole model."""
    claims = _extract_claims(event)
    if not claims:
        return False

    role = str(claims.get("role") or claims.get("custom:role") or "").strip().lower()
    dept = str(claims.get("department") or claims.get("custom:department") or "").strip()
    dept_role = str(claims.get("departmentRole") or claims.get("custom:departmentRole") or "").strip()

    if role == "admin" and dept in ("", "Administration") and (not dept_role or dept_role in ALLOWED_ADMIN_ROLES):
        return True
    if dept == "Administration" and dept_role in ALLOWED_ADMIN_ROLES:
        return True
    if dept == "Rescue" and dept_role in ALLOWED_RESCUE_ROLES:
        return True
    return False


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    if not _is_authorized(event):
        return _resp(403, {"success": False, "error": "Access denied. Authorized Rescue or Administration credentials required."})

    method = str(event.get("httpMethod") or event.get("requestContext", {}).get("http", {}).get("method") or "GET").upper()
    path = str(event.get("path") or event.get("rawPath") or "")
    headers = event.get("headers") or {}
    auth_header = headers.get("Authorization") or headers.get("authorization")

    analyzer = RescueAIAnalyzer()

    try:
        if method == "GET" and path.endswith("/api/v1/rescue/ai/summary"):
            client = AegisBackendClient()
            incidents, int_warnings = client.fetch_incidents(auth_header=auth_header)
            out = analyzer.analyze(
                {"victim_reports": incidents},
                data_source="aegis_api:/api/v1/incidents",
                integration_warnings=int_warnings,
            )
            return _resp(200, {"success": True, "intelligence": out.to_dict()})

        if method == "POST" and path.endswith("/api/v1/rescue/ai/analyze"):
            raw_body = event.get("body")
            if raw_body is None or raw_body == "":
                return _resp(400, {"success": False, "error": "Request body is required."})
            try:
                body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
            except json.JSONDecodeError:
                return _resp(400, {"success": False, "error": "Malformed JSON in request body."})
            out = analyzer.analyze(body, data_source="validated_post_payload")
            return _resp(200, {"success": True, "intelligence": out.to_dict()})

        return _resp(404, {"success": False, "error": f"Route not found: {method} {path}"})

    except ValidationError as exc:
        return _resp(400, {"success": False, "error": exc.message, "field": exc.field})
    except AegisBackendError as exc:
        logger.warning("Upstream AEGIS backend error: %s", exc)
        return _resp(exc.status_code, {"success": False, "error": str(exc)})
    except Exception:
        logger.exception("Unhandled error in Rescue AI handler")
        return _resp(500, {"success": False, "error": "Internal server error."})
