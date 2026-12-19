"""API Gateway Lambda handler for AEGIS Administration AI.

Routes (all require fail-closed API Gateway authorizer claims):
- POST {prefix}/admin/ai/consolidate  -> analyze a supplied authorization-scoped snapshot
- GET  {prefix}/admin/ai/summary      -> load snapshot from configured provider and analyze
- POST {prefix}/admin/ai/chat         -> grounded chatbot over the configured provider snapshot

Errors are explicit JSON responses: 400 (malformed JSON), 401 (missing/expired
claims), 403 (unauthorized role), 404, 405, 413, 422 (schema validation),
502/503 (data source), 500 (unexpected, generic message only).
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import re
from typing import Any, Dict, Optional, Tuple

from app.ai.admin.auth.permissions import Principal, authenticate_and_authorize
from app.ai.admin.config import ConfigError, Settings
from app.ai.admin.exceptions import (
    AdminAIError,
    AuthenticationError,
    AuthorizationError,
    BadRequestError,
    MethodNotAllowedError,
    NotFoundError,
    PayloadTooLargeError,
    ProviderError,
    ValidationError,
)
from app.ai.admin.models.contracts import SCHEMA_VERSION
from app.ai.admin.services.analyzer import AdministrationAIAnalyzer
from app.ai.admin.services.chatbot import AdministrationChatbot
from app.ai.admin.services.data_provider import AdminDataProvider, build_provider

logger = logging.getLogger("aegis.admin_ai.handler")


class AdminAIHandler:
    def __init__(
        self,
        settings: Optional[Settings] = None,
        provider: Optional[AdminDataProvider] = None,
        now_dt: Any = None,
        bedrock_client: Any = None,
    ):
        self.settings = settings or Settings.from_env()
        self.provider = provider
        self.now_dt = now_dt
        self.bedrock_client = bedrock_client
        self.analyzer = AdministrationAIAnalyzer(
            now_dt=now_dt, settings=self.settings, bedrock_client=bedrock_client
        )
        self.chatbot = AdministrationChatbot()
        self._routes: Dict[Tuple[str, str], str] = {
            ("POST", self._path("/admin/ai/consolidate")): "consolidate",
            ("GET", self._path("/admin/ai/summary")): "summary",
            ("POST", self._path("/admin/ai/chat")): "chat",
        }
        self._path_methods: Dict[str, Tuple[str, ...]] = {}
        for method, path in self._routes:
            self._path_methods.setdefault(path, ())
            self._path_methods[path] = self._path_methods[path] + (method,)
        self._allowed_methods_by_path = {
            path: sorted({m for m, p in self._routes if p == path})
            for path in {p for _m, p in self._routes}
        }

    def _path(self, suffix: str) -> str:
        prefix = self.settings.path_prefix.rstrip("/")
        return f"{prefix}{suffix}"

    # -- event parsing -----------------------------------------------------
    @staticmethod
    def _method_and_path(event: Dict[str, Any]) -> Tuple[str, str]:
        request_context = event.get("requestContext") if isinstance(event, dict) else {}
        if not isinstance(request_context, dict):
            request_context = {}
        http_context = request_context.get("http") if isinstance(request_context.get("http"), dict) else {}
        method = event.get("httpMethod") or http_context.get("method") or ""
        path = event.get("path") or event.get("rawPath") or ""
        method = str(method).upper()
        path = str(path).split("?", 1)[0]
        path = re.sub(r"/+", "/", path)
        if len(path) > 1:
            path = path.rstrip("/")
        return method, path

    def _request_id(self, event: Dict[str, Any], context: Any) -> str:
        if context is not None and getattr(context, "aws_request_id", None):
            return str(context.aws_request_id)
        request_context = event.get("requestContext") if isinstance(event, dict) else {}
        if isinstance(request_context, dict) and request_context.get("requestId"):
            return str(request_context["requestId"])
        return "unknown"

    def _origin(self, event: Dict[str, Any]) -> Optional[str]:
        headers = event.get("headers") if isinstance(event, dict) else None
        if isinstance(headers, dict):
            for key, value in headers.items():
                if isinstance(key, str) and key.lower() == "origin" and isinstance(value, str):
                    return value
        return None

    def _cors_headers(self, event: Dict[str, Any]) -> Dict[str, str]:
        origins = self.settings.cors_allowed_origins
        if not origins:
            return {}
        if "*" in origins:
            return {"Access-Control-Allow-Origin": "*"}
        origin = self._origin(event)
        if origin and origin in origins:
            return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
        return {}

    def _base_headers(self, event: Dict[str, Any], extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }
        headers.update(self._cors_headers(event))
        if extra:
            headers.update(extra)
        return headers

    def _response(
        self,
        status: int,
        body: Dict[str, Any],
        event: Dict[str, Any],
        *,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        return {
            "statusCode": status,
            "headers": self._base_headers(event, extra_headers),
            "body": json.dumps(body, ensure_ascii=False, default=str),
        }

    def _error_response(
        self,
        error: AdminAIError,
        event: Dict[str, Any],
        request_id: str,
        *,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "success": False,
            "error": error.message,
            "code": error.code,
            "details": error.details,
            "meta": {"request_id": request_id},
        }
        return self._response(error.status_code, body, event, extra_headers=extra_headers)

    def _handle_preflight(self, event: Dict[str, Any], request_id: str) -> Dict[str, Any]:
        origins = self.settings.cors_allowed_origins
        origin = self._origin(event)
        if origins and "*" not in origins and origin and origin not in origins:
            error = AuthorizationError("Origin is not allowed by CORS policy", code="CORS_ORIGIN_DENIED")
            return self._error_response(error, event, request_id)
        headers = {
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Authorization, Content-Type",
            "Access-Control-Max-Age": "600",
        }
        headers.update(self._cors_headers(event))
        return {
            "statusCode": 204,
            "headers": {**headers},
            "body": "",
        }

    def _read_json_body(self, event: Dict[str, Any]) -> Dict[str, Any]:
        raw_body = event.get("body") if isinstance(event, dict) else None
        if raw_body is None:
            raise ValidationError(
                "Request body is required",
                details=[{"field": "$", "issue": "request body must be a JSON object"}],
            )
        if isinstance(raw_body, dict):
            try:
                encoded = json.dumps(raw_body).encode("utf-8")
            except (TypeError, ValueError) as exc:
                raise ValidationError("Request body must be JSON-serialisable") from exc
            if len(encoded) > self.settings.max_body_bytes:
                raise PayloadTooLargeError("Request body exceeds configured size limit")
            return raw_body
        if isinstance(raw_body, bytes):
            body_bytes = raw_body
        elif isinstance(raw_body, str):
            if event.get("isBase64Encoded") is True:
                try:
                    body_bytes = base64.b64decode(raw_body, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise BadRequestError("Request body is not valid base64") from exc
            else:
                body_bytes = raw_body.encode("utf-8")
        else:
            raise ValidationError(
                "Request body must be a JSON string or object",
                details=[{"field": "$", "issue": "unsupported body type"}],
            )
        if len(body_bytes) > self.settings.max_body_bytes:
            raise PayloadTooLargeError("Request body exceeds configured size limit")
        if not body_bytes.strip():
            raise ValidationError(
                "Request body is required",
                details=[{"field": "$", "issue": "request body is empty"}],
            )
        try:
            text = body_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise BadRequestError("Request body must be UTF-8 encoded JSON") from exc
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise BadRequestError(
                "Request body is not valid JSON",
                code="INVALID_JSON",
                details=[{"field": "$", "issue": f"JSON parse error at line {exc.lineno} column {exc.colno}"}],
            ) from exc
        if not isinstance(parsed, dict):
            raise ValidationError(
                "Request body must be a JSON object",
                details=[{"field": "$", "issue": "must be an object"}],
            )
        return parsed

    # -- provider / privacy -------------------------------------------------
    def _resolve_provider(self) -> AdminDataProvider:
        if self.provider is not None:
            return self.provider
        return build_provider(self.settings)

    def _load_snapshot(self) -> Dict[str, Any]:
        provider = self._resolve_provider()
        snapshot = provider.load_administration_snapshot()
        if not isinstance(snapshot, dict):
            raise ProviderError("Data provider returned an invalid snapshot (expected a JSON object)")
        return snapshot

    def _redact_pii_for(self, principal: Principal) -> bool:
        if not self.settings.expose_victim_pii:
            return True
        if principal.has_permission(self.settings.pii_permissions):
            return False
        return True

    # -- main entry ---------------------------------------------------------
    def handle(self, event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
        request_id = self._request_id(event if isinstance(event, dict) else {}, context)
        if not isinstance(event, dict):
            error = BadRequestError("Invalid API Gateway event")
            return self._error_response(error, {}, request_id)

        method, path = self._method_and_path(event)
        if method == "OPTIONS":
            return self._handle_preflight(event, request_id)

        try:
            principal = authenticate_and_authorize(event, self.settings)
            handler_name = self._routes.get((method, path))
            if handler_name is None:
                if path in self._allowed_methods_by_path:
                    allowed = self._allowed_methods_by_path[path]
                    error = MethodNotAllowedError(
                        f"Method {method} is not allowed for {path}",
                        details=[{"field": "method", "issue": f"allowed methods: {', '.join(allowed)}"}],
                    )
                    return self._error_response(
                        error, event, request_id, extra_headers={"Allow": ", ".join(allowed)}
                    )
                error = NotFoundError(f"Route not found: {method} {path}")
                return self._error_response(error, event, request_id)

            redact_pii = self._redact_pii_for(principal)
            meta = {
                "request_id": request_id,
                "schema_version": SCHEMA_VERSION,
                "generated_at": self.analyzer._now().isoformat(),
            }

            if handler_name == "consolidate":
                body = self._read_json_body(event)
                output = self.analyzer.analyze(body, redact_pii=redact_pii)
                payload = output.to_dict()
                logger.info("admin_ai consolidate succeeded request_id=%s data_status=%s", request_id, payload["data_status"])
                return self._response(
                    200,
                    {"success": True, "intelligence": payload, "meta": meta},
                    event,
                )

            if handler_name == "summary":
                snapshot = self._load_snapshot()
                output = self.analyzer.analyze(snapshot, redact_pii=redact_pii)
                payload = output.to_dict()
                meta["data_source"] = payload.get("data_source")
                logger.info("admin_ai summary succeeded request_id=%s data_status=%s", request_id, payload["data_status"])
                return self._response(
                    200,
                    {"success": True, "intelligence": payload, "meta": meta},
                    event,
                )

            if handler_name == "chat":
                body = self._read_json_body(event)
                if "question" not in body:
                    raise ValidationError(
                        "Field 'question' is required",
                        details=[{"field": "question", "issue": "is required"}],
                    )
                snapshot = self._load_snapshot()
                output = self.analyzer.analyze(snapshot, redact_pii=redact_pii)
                answer = self.chatbot.answer(body.get("question"), output.to_dict())
                logger.info("admin_ai chat succeeded request_id=%s intent=%s", request_id, answer.get("intent"))
                return self._response(
                    200,
                    {"success": True, "answer": answer["answer"], "chat": answer, "meta": meta},
                    event,
                )

            error = NotFoundError(f"Route not found: {method} {path}")
            return self._error_response(error, event, request_id)

        except AdminAIError as error:
            return self._error_response(error, event, request_id)
        except Exception as exc:  # noqa: BLE001 - last-resort handler boundary
            logger.exception("Unhandled error in Administration AI handler request_id=%s type=%s", request_id, type(exc).__name__)
            error = AdminAIError("Internal server error")
            return self._error_response(error, event, request_id)


_default_handler: Optional[AdminAIHandler] = None


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    global _default_handler
    if _default_handler is None:
        try:
            _default_handler = AdminAIHandler()
        except ConfigError as exc:
            logger.error("Administration AI configuration error: %s", str(exc))
            body = {
                "success": False,
                "error": "Server configuration is invalid",
                "code": "CONFIGURATION_ERROR",
                "details": [],
                "meta": {"request_id": "-"},
            }
            return {
                "statusCode": 500,
                "headers": {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
                "body": json.dumps(body),
            }
    return _default_handler.handle(event, context)


def reset_default_handler() -> None:
    """Testing helper to clear the cached module-level handler."""
    global _default_handler
    _default_handler = None
