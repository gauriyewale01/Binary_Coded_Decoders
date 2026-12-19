"""API Gateway (REST, Cognito authorizer) Lambda handler for AEGIS Security AI.

Routes (owned by this module; they are NOT existing AEGIS endpoints):
  GET  /api/v1/security/ai/summary  -> analyses live AEGIS data fetched with the caller's own token
  POST /api/v1/security/ai/analyze  -> analyses a client-supplied payload (labelled input_source=client_supplied)
There is intentionally no public/citizen route.
"""
import base64
import binascii
import json
import logging
import os
import uuid
from typing import Any, Dict

from app.ai.security.services.aegis_client import AegisClient
from app.ai.security.services.analyzer import SecurityAIAnalyzer
from app.ai.security.services.auth import HttpError, authorize

log = logging.getLogger()
log.setLevel(os.getenv("LOG_LEVEL", "INFO"))

MAX_BODY_BYTES = 1_000_000
MAX_ITEMS = 5000
ROUTES = {"/api/v1/security/ai/summary": "GET", "/api/v1/security/ai/analyze": "POST"}


def _resp(status: int, body: Dict[str, Any], rid: str) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    origin = os.getenv("ALLOWED_ORIGIN", "").strip()
    if origin and origin != "*":
        headers["Access-Control-Allow-Origin"] = origin
        headers["Vary"] = "Origin"
    body = dict(body, requestId=rid)
    return {"statusCode": status, "headers": headers, "body": json.dumps(body, ensure_ascii=False)}


def _header(event: Dict[str, Any], name: str) -> str:
    h = event.get("headers") or {}
    return next((v for k, v in h.items() if isinstance(k, str) and k.lower() == name and isinstance(v, str)), "")


def _parse_body(event: Dict[str, Any]) -> Dict[str, Any]:
    raw = event.get("body")
    if raw is None or raw == "":
        raise HttpError(400, "Request body required")
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            raise HttpError(400, "Invalid body encoding") from None
    if not isinstance(raw, str):
        raise HttpError(400, "Body must be a JSON string")
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        raise HttpError(413, "Body too large")
    try:
        data = json.loads(raw)
    except ValueError:
        raise HttpError(400, "Malformed JSON") from None
    if not isinstance(data, dict):
        raise HttpError(400, "JSON body must be an object")
    for k, v in data.items():
        if isinstance(v, list) and len(v) > MAX_ITEMS:
            raise HttpError(413, f"'{k}' exceeds {MAX_ITEMS} items")
    return data


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx = event.get("requestContext") if isinstance(event, dict) else None
    rid = str((ctx.get("requestId") if isinstance(ctx, dict) else None) or uuid.uuid4())
    try:
        if not isinstance(event, dict):
            raise HttpError(400, "Invalid event")
        principal = authorize(event)  # authentication + department/role BEFORE any routing detail or data access
        method = str(event.get("httpMethod") or "").upper()
        path = str(event.get("path") or "").rstrip("/")
        route = next((p for p in ROUTES if path.endswith(p)), None)
        if route is None:
            raise HttpError(404, "Route not found")
        if method != ROUTES[route]:
            raise HttpError(405, f"Method not allowed; use {ROUTES[route]}")

        analyzer = SecurityAIAnalyzer()
        if route.endswith("/analyze"):
            out = analyzer.analyze(_parse_body(event), input_source="client_supplied")
        else:
            auth_header = _header(event, "authorization")
            if not auth_header:
                raise HttpError(401, "Authorization header required")
            client = AegisClient.from_env()
            if client is None:
                raise HttpError(503, "Security AI integration not configured: set AEGIS_API_BASE_URL")
            payload, sources = client.fetch_all(auth_header)
            out = analyzer.analyze(payload, input_source="aegis_backend", sources=sources)
        log.info("security_ai ok route=%s dept=%s role=%s sub=%s", route, principal.department, principal.role, principal.subject)
        return _resp(200, {"success": True, "intelligence": out.to_dict()}, rid)
    except HttpError as e:
        return _resp(e.status, {"success": False, "error": e.message}, rid)
    except Exception:  # noqa: BLE001
        log.exception("security_ai unhandled error")
        return _resp(500, {"success": False, "error": "Internal error"}, rid)
