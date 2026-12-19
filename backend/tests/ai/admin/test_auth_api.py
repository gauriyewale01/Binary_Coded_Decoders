import base64
import copy
import json

import pytest

from app.ai.admin.auth.permissions import authenticate_and_authorize
from app.ai.admin.config import Settings
from app.ai.admin.exceptions import AuthenticationError, AuthorizationError, ProviderError
from app.ai.admin.handlers import api_handler
from app.ai.admin.handlers.api_handler import AdminAIHandler, lambda_handler, reset_default_handler
from tests.ai.admin.helpers import VALID_EXP, make_claims, make_event


class FakeProvider:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0

    def load_administration_snapshot(self):
        self.calls += 1
        if self.error:
            raise self.error
        return copy.deepcopy(self.payload)


class FakeBedrock:
    def __init__(self, text):
        self.text = text

    def invoke_model(self, **kwargs):
        import io

        return {"body": io.BytesIO(json.dumps({"content": [{"type": "text", "text": self.text}]}).encode())}


def build_handler(settings=None, provider=None, now_dt=None, bedrock_client=None):
    return AdminAIHandler(
        settings=settings or Settings.from_env({}),
        provider=provider,
        now_dt=now_dt,
        bedrock_client=bedrock_client,
    )


def body_of(response):
    return json.loads(response["body"])


# ---------------------------------------------------------------------------
# Authentication / authorization
# ---------------------------------------------------------------------------

def test_missing_authorizer_claims_fail_closed():
    settings = Settings.from_env({})
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize({"httpMethod": "GET", "path": "/x"}, settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(authorizer_present=False), settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(claims={}), settings)


def test_expired_and_invalid_claims_rejected():
    settings = Settings.from_env({})
    with pytest.raises(AuthenticationError, match="expired"):
        authenticate_and_authorize(make_event(claims=make_claims(exp=1)), settings)
    with pytest.raises(AuthenticationError, match="Invalid authentication claim"):
        authenticate_and_authorize(make_event(claims=make_claims(exp="not-a-number")), settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(claims=make_claims(exp="abc")), settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(claims=make_claims(token_use="refresh")), settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(claims=make_claims(nbf=VALID_EXP + 1000)), settings)
    with pytest.raises(AuthenticationError):
        authenticate_and_authorize(make_event(claims=make_claims(iat=VALID_EXP + 1000)), settings)


def test_token_audience_checked_when_client_id_configured():
    settings = Settings.from_env({"AEGIS_COGNITO_CLIENT_ID": "client-123"})
    with pytest.raises(AuthenticationError, match="audience"):
        authenticate_and_authorize(make_event(claims=make_claims(aud="other-client")), settings)
    with pytest.raises(AuthenticationError, match="audience"):
        authenticate_and_authorize(make_event(claims=make_claims()), settings)
    allowed = authenticate_and_authorize(make_event(claims=make_claims(aud=["client-123"])), settings)
    assert allowed.subject == "user-admin-1"
    allowed2 = authenticate_and_authorize(make_event(claims=make_claims(client_id="client-123")), settings)
    assert allowed2.subject == "user-admin-1"


def test_roles_and_department_roles_enforced_fail_closed():
    settings = Settings.from_env({})
    with pytest.raises(AuthorizationError):
        authenticate_and_authorize(
            make_event(claims=make_claims(**{"custom:role": "citizen", "custom:department": "public", "custom:departmentRole": "citizen"})),
            settings,
        )
    # Department alone without a departmentRole is not enough (original code allowed this).
    with pytest.raises(AuthorizationError):
        authenticate_and_authorize(
            make_event(claims={"sub": "u", "token_use": "access", "exp": VALID_EXP, "custom:department": "administration"}),
            settings,
        )
    principal = authenticate_and_authorize(
        make_event(
            claims={
                "sub": "u2",
                "token_use": "access",
                "exp": VALID_EXP,
                "custom:department": "administration",
                "custom:departmentRole": "admin_officer",
            }
        ),
        settings,
    )
    assert "admin_officer" in principal.department_roles

    uppercase = authenticate_and_authorize(make_event(claims=make_claims(**{"custom:role": "ADMIN"})), settings)
    assert "admin" in uppercase.roles

    group = authenticate_and_authorize(
        make_event(claims=make_claims(**{"custom:role": "", "cognito:groups": ["admin"]})), settings
    )
    assert "admin" in group.roles

    perm = authenticate_and_authorize(
        make_event(
            claims={
                "sub": "u3",
                "token_use": "access",
                "exp": VALID_EXP,
                "custom:role": "viewer",
                "custom:permissions": "admin_ai:access",
            }
        ),
        settings,
    )
    assert perm.has_permission(["admin_ai:access"])

    wildcard = authenticate_and_authorize(
        make_event(
            claims={
                "sub": "u4",
                "token_use": "access",
                "exp": VALID_EXP,
                "custom:role": "viewer",
                "custom:permissions": "admin_ai:*",
            }
        ),
        settings,
    )
    assert wildcard.has_permission(["admin_ai:pii"])


def test_claims_json_string_and_http_api_v2_supported(fixed_now, sample_payload):
    settings = Settings.from_env({})
    handler = build_handler(settings=settings, provider=FakeProvider(sample_payload), now_dt=fixed_now)
    event = make_event("GET", "/api/v1/admin/ai/summary")
    event["requestContext"]["authorizer"]["claims"] = json.dumps(make_claims())
    assert handler.handle(event)["statusCode"] == 200

    v2_event = make_event("GET", "/api/v1/admin/ai/summary", v2=True)
    v2_event["requestContext"]["authorizer"] = {"jwt": {"claims": make_claims(custom_role="admin")}}
    # Note: JWT authorizer claims use plain names, not custom:role, unless configured.
    v2_event["requestContext"]["authorizer"] = {"jwt": {"claims": make_claims()}}
    assert handler.handle(v2_event)["statusCode"] == 200


def test_role_spoofing_in_headers_body_query_ignored(fixed_now, sample_payload):
    handler = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now)
    event = make_event(
        "POST",
        "/api/v1/admin/ai/consolidate",
        claims=make_claims(**{"custom:role": "citizen", "custom:department": "public", "custom:departmentRole": "citizen"}),
        body={"role": "admin", "custom:role": "admin", **sample_payload},
        headers={"X-Role": "admin", "X-Custom-Role": "admin", "Authorization": "Bearer fake"},
    )
    response = handler.handle(event)
    assert response["statusCode"] == 403
    assert body_of(response)["code"] == "FORBIDDEN"


def test_handler_unauthorized_events_return_401_and_403(fixed_now, sample_payload):
    handler = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now)
    response = handler.handle(make_event(authorizer_present=False))
    assert response["statusCode"] == 401
    assert body_of(response)["code"] == "UNAUTHENTICATED"
    expired = handler.handle(make_event(claims=make_claims(exp=1)))
    assert expired["statusCode"] == 401
    citizen = handler.handle(
        make_event(
            claims=make_claims(
                **{"custom:role": "citizen", "custom:department": "public", "custom:departmentRole": "citizen"}
            )
        )
    )
    assert citizen["statusCode"] == 403


# ---------------------------------------------------------------------------
# Routes, methods, parsing, validation errors
# ---------------------------------------------------------------------------

def test_consolidate_post_success_and_schema(fixed_now, sample_payload):
    handler = build_handler(now_dt=fixed_now)
    response = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", body=sample_payload))
    assert response["statusCode"] == 200
    data = body_of(response)
    assert data["success"] is True
    assert data["intelligence"]["schema_version"] == "2.0"
    assert data["intelligence"]["total_unique_incidents"] == 1
    assert data["intelligence"]["data_source"] == "supplied_payload"
    assert data["meta"]["schema_version"] == "2.0"
    headers = response["headers"]
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Content-Type"].startswith("application/json")
    assert "Access-Control-Allow-Origin" not in headers


def test_get_summary_uses_provider_and_returns_503_when_unconfigured(fixed_now, sample_payload):
    unconfigured = build_handler(settings=Settings.from_env({"AEGIS_DATA_PROVIDER": "none"}), now_dt=fixed_now)
    response = unconfigured.handle(make_event("GET", "/api/v1/admin/ai/summary"))
    assert response["statusCode"] == 503
    data = body_of(response)
    assert data["success"] is False
    assert data["code"] == "DATA_SOURCE_NOT_CONFIGURED"
    assert "does not fall back to mock" in data["error"]

    snapshot = copy.deepcopy(sample_payload)
    snapshot["metadata"] = {"source": "aegis_backend_http", "is_mock": False}
    provider = FakeProvider(snapshot)
    configured = build_handler(provider=provider, now_dt=fixed_now)
    ok = configured.handle(make_event("GET", "/api/v1/admin/ai/summary"))
    assert ok["statusCode"] == 200
    data = body_of(ok)
    assert data["success"] is True
    assert data["intelligence"]["data_source"] == "aegis_backend_http"
    assert provider.calls == 1


def test_provider_errors_map_to_502_and_invalid_snapshot_to_502(fixed_now):
    failing = build_handler(provider=FakeProvider(error=ProviderError("backend down")), now_dt=fixed_now)
    response = failing.handle(make_event("GET", "/api/v1/admin/ai/summary"))
    assert response["statusCode"] == 502
    assert body_of(response)["code"] == "DATA_SOURCE_ERROR"

    invalid = build_handler(provider=FakeProvider(payload=["not", "a", "dict"]), now_dt=fixed_now)
    response2 = invalid.handle(make_event("GET", "/api/v1/admin/ai/summary"))
    assert response2["statusCode"] == 502
    assert body_of(response2)["code"] == "DATA_SOURCE_ERROR"


def test_malformed_and_invalid_bodies(fixed_now, sample_payload):
    handler = build_handler(now_dt=fixed_now)
    malformed = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", raw_body="{not-json"))
    assert malformed["statusCode"] == 400
    assert body_of(malformed)["code"] == "INVALID_JSON"

    non_object = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", raw_body="[]"))
    assert non_object["statusCode"] == 422
    assert body_of(non_object)["code"] == "VALIDATION_ERROR"

    empty = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", raw_body=""))
    assert empty["statusCode"] == 422

    no_body = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate"))
    assert no_body["statusCode"] == 422

    wrong_schema = handler.handle(
        make_event("POST", "/api/v1/admin/ai/consolidate", body={"incidents": "not-an-array"})
    )
    assert wrong_schema["statusCode"] == 422
    data = body_of(wrong_schema)
    assert data["code"] == "VALIDATION_ERROR"
    assert any(detail["field"] == "incidents" for detail in data["details"])

    base64_event = make_event(
        "POST",
        "/api/v1/admin/ai/consolidate",
        raw_body=base64.b64encode(json.dumps(sample_payload).encode()).decode(),
        is_base64=True,
    )
    assert handler.handle(base64_event)["statusCode"] == 200

    bad_base64 = make_event("POST", "/api/v1/admin/ai/consolidate", raw_body="%%%notbase64%%%", is_base64=True)
    assert handler.handle(bad_base64)["statusCode"] == 400


def test_payload_too_large_returns_413(fixed_now, sample_payload):
    handler = build_handler(settings=Settings.from_env({"AEGIS_MAX_BODY_BYTES": "50"}), now_dt=fixed_now)
    response = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", body=sample_payload))
    assert response["statusCode"] == 413
    assert body_of(response)["code"] == "PAYLOAD_TOO_LARGE"


def test_routes_exact_match_404_405_and_trailing_slash(fixed_now, sample_payload):
    handler = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now)
    assert handler.handle(make_event("GET", "/api/v1/admin/ai/summary/"))["statusCode"] == 200
    assert handler.handle(make_event("GET", "/api/v1/unknown"))["statusCode"] == 404
    assert handler.handle(make_event("GET", "/evil/api/v1/admin/ai/summary"))["statusCode"] == 404
    assert handler.handle(make_event("POST", "/api/v1/admin/ai/summary/extra", body={}))["statusCode"] == 404

    wrong_method = handler.handle(make_event("GET", "/api/v1/admin/ai/consolidate"))
    assert wrong_method["statusCode"] == 405
    assert "POST" in wrong_method["headers"]["Allow"]
    assert body_of(wrong_method)["code"] == "METHOD_NOT_ALLOWED"

    wrong_method2 = handler.handle(make_event("DELETE", "/api/v1/admin/ai/chat"))
    assert wrong_method2["statusCode"] == 405
    assert "POST" in wrong_method2["headers"]["Allow"]


def test_chat_endpoint_validation_and_grounded_answer(fixed_now, sample_payload):
    handler = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now)
    missing = handler.handle(make_event("POST", "/api/v1/admin/ai/chat", body={}))
    assert missing["statusCode"] == 422
    assert any(d["field"] == "question" for d in body_of(missing)["details"])

    blank = handler.handle(make_event("POST", "/api/v1/admin/ai/chat", body={"question": "   "}))
    assert blank["statusCode"] == 422

    too_long = handler.handle(make_event("POST", "/api/v1/admin/ai/chat", body={"question": "x" * 1001}))
    assert too_long["statusCode"] == 422

    ok = handler.handle(make_event("POST", "/api/v1/admin/ai/chat", body={"question": "Give me the situation summary"}))
    assert ok["statusCode"] == 200
    data = body_of(ok)
    assert data["success"] is True
    assert "Administration situation report" in data["answer"]
    assert data["chat"]["intent"] == "summary"
    assert data["chat"]["grounded"] is True

    unconfigured = build_handler(now_dt=fixed_now).handle(
        make_event("POST", "/api/v1/admin/ai/chat", body={"question": "summary"})
    )
    assert unconfigured["statusCode"] == 503


def test_cors_preflight_and_origin_headers(fixed_now, sample_payload):
    settings = Settings.from_env({"AEGIS_CORS_ALLOWED_ORIGINS": "https://aegis.example.gov.in,https://staging.example.gov.in"})
    handler = build_handler(settings=settings, provider=FakeProvider(sample_payload), now_dt=fixed_now)

    preflight = handler.handle(
        make_event("OPTIONS", "/api/v1/admin/ai/summary", headers={"Origin": "https://aegis.example.gov.in"}, authorizer_present=False)
    )
    assert preflight["statusCode"] == 204
    assert preflight["headers"]["Access-Control-Allow-Origin"] == "https://aegis.example.gov.in"
    assert preflight["headers"]["Vary"] == "Origin"
    assert "Authorization" in preflight["headers"]["Access-Control-Allow-Headers"]

    denied = handler.handle(
        make_event("OPTIONS", "/api/v1/admin/ai/summary", headers={"Origin": "https://evil.example"}, authorizer_present=False)
    )
    assert denied["statusCode"] == 403
    assert body_of(denied)["code"] == "CORS_ORIGIN_DENIED"

    allowed_get = handler.handle(
        make_event("GET", "/api/v1/admin/ai/summary", headers={"origin": "https://staging.example.gov.in"})
    )
    assert allowed_get["headers"]["Access-Control-Allow-Origin"] == "https://staging.example.gov.in"

    no_cors = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now).handle(
        make_event("OPTIONS", "/api/v1/admin/ai/summary", headers={"Origin": "https://any.example"}, authorizer_present=False)
    )
    assert no_cors["statusCode"] == 204
    assert "Access-Control-Allow-Origin" not in no_cors["headers"]


def test_pii_redaction_and_permission_in_handler(fixed_now):
    from tests.ai.admin.test_analyzer_core import incident

    payload = {
        "incidents": [incident("PII-1", "Trapped child, call 9876543210", hazard_type="flood")],
        "admin_records": {
            "pending_acknowledgements": [
                {
                    "dept": "rescue",
                    "incident_id": "PII-1",
                    "timestamp": "2026-12-18T11:00:00Z",
                    "victim_phone": "9876543210",
                    "victim_name": "Asha",
                }
            ]
        },
    }
    default_out = build_handler(provider=FakeProvider(payload), now_dt=fixed_now).handle(
        make_event("GET", "/api/v1/admin/ai/summary")
    )
    serialized = default_out["body"]
    assert "9876543210" not in serialized
    assert "Asha" not in serialized
    assert body_of(default_out)["intelligence"]["pii_redacted"] is True

    expose_settings = Settings.from_env({"AEGIS_EXPOSE_VICTIM_PII": "true"})
    no_perm = build_handler(settings=expose_settings, provider=FakeProvider(payload), now_dt=fixed_now).handle(
        make_event("GET", "/api/v1/admin/ai/summary")
    )
    assert "9876543210" not in no_perm["body"]

    with_perm = build_handler(settings=expose_settings, provider=FakeProvider(payload), now_dt=fixed_now).handle(
        make_event(
            "GET",
            "/api/v1/admin/ai/summary",
            claims=make_claims(**{"custom:permissions": "admin_ai:access,admin_ai:pii"}),
        )
    )
    assert body_of(with_perm)["intelligence"]["pii_redacted"] is False
    assert "9876543210" in with_perm["body"]


def test_bedrock_report_through_handler(fixed_now, sample_payload):
    settings = Settings.from_env({"AEGIS_USE_BEDROCK": "true", "BEDROCK_MODEL_ID": "model-x"})
    handler = build_handler(settings=settings, now_dt=fixed_now, bedrock_client=FakeBedrock("Summary from Bedrock."))
    response = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", body=sample_payload))
    assert response["statusCode"] == 200
    intelligence = body_of(response)["intelligence"]
    assert intelligence["sitrep_source"] == "bedrock"
    assert "Summary from Bedrock." in intelligence["consolidated_situation_report"]


def test_unexpected_exception_returns_generic_500(fixed_now, monkeypatch):
    handler = build_handler(now_dt=fixed_now)

    def boom(*args, **kwargs):
        raise RuntimeError("sensitive internal details")

    monkeypatch.setattr(handler.analyzer, "analyze", boom)
    response = handler.handle(make_event("POST", "/api/v1/admin/ai/consolidate", body={"incidents": []}))
    assert response["statusCode"] == 500
    data = body_of(response)
    assert data["code"] == "INTERNAL_ERROR"
    assert "sensitive internal details" not in response["body"]
    assert "Traceback" not in response["body"]


def test_module_level_lambda_handler_fail_closed(monkeypatch):
    reset_default_handler()
    monkeypatch.setenv("AEGIS_DATA_PROVIDER", "none")
    response = lambda_handler(make_event(authorizer_present=False))
    assert response["statusCode"] == 401
    body = json.loads(response["body"])
    assert body["code"] == "UNAUTHENTICATED"
    reset_default_handler()


def test_module_level_configuration_error_is_safe(monkeypatch):
    reset_default_handler()
    monkeypatch.setenv("AEGIS_DATA_PROVIDER", "magic-provider")
    response = lambda_handler(make_event("GET", "/api/v1/admin/ai/summary"))
    assert response["statusCode"] == 500
    body = json.loads(response["body"])
    assert body["code"] == "CONFIGURATION_ERROR"
    assert "magic-provider" not in json.dumps(body)
    monkeypatch.delenv("AEGIS_DATA_PROVIDER", raising=False)
    reset_default_handler()


def test_lambda_handler_context_request_id(fixed_now, sample_payload):
    class Ctx:
        aws_request_id = "ctx-req-99"

    handler = build_handler(provider=FakeProvider(sample_payload), now_dt=fixed_now)
    response = handler.handle(make_event("GET", "/api/v1/admin/ai/summary"), Ctx())
    assert body_of(response)["meta"]["request_id"] == "ctx-req-99"
