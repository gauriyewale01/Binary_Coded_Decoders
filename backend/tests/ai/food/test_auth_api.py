"""Authentication, authorization, HTTP contract and error-handling tests."""
import base64
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import app.ai.food.handlers.api_handler as handler_module
from app.ai.food.config import ConfigError, Settings
from app.ai.food.exceptions import ProviderError
from app.ai.food.handlers.api_handler import FoodResourcesAIHandler, lambda_handler, reset_default_handler
from app.ai.food.services.data_provider import FoodResourcesDataProvider
from tests.ai.food.conftest import make_claims, make_event


class StaticProvider(FoodResourcesDataProvider):
    def __init__(self, payload=None, exc=None):
        self.payload = payload if payload is not None else {}
        self.exc = exc

    def load_food_resources_snapshot(self):
        if self.exc:
            raise self.exc
        return self.payload


def make_handler(payload=None, **settings_overrides):
    settings = Settings(**settings_overrides)
    return FoodResourcesAIHandler(settings=settings, provider=StaticProvider(payload if payload is not None else {}))


def body_of(resp):
    return json.loads(resp["body"])


# ------------------------------------------------------------------ auth
def test_missing_auth_context_is_401():
    handler = make_handler()
    for event in (
        make_event("GET", "/api/v1/resources/ai/summary", claims=None),
        {"httpMethod": "GET", "path": "/api/v1/resources/ai/summary"},
        {"httpMethod": "GET", "path": "/api/v1/resources/ai/summary", "requestContext": {}},
        {"httpMethod": "GET", "path": "/api/v1/resources/ai/summary", "requestContext": {"authorizer": {}}},
    ):
        resp = handler.handle(event)
        assert resp["statusCode"] == 401
        assert body_of(resp)["code"] == "UNAUTHENTICATED"


@pytest.mark.parametrize(
    "claims,expected_code",
    [
        ({"sub": "u", "custom:role": "admin"}, "UNAUTHENTICATED"),  # missing exp
        ({"sub": "u", "custom:role": "admin", "exp": time.time() - 60}, "UNAUTHENTICATED"),  # expired
        ({"sub": "u", "custom:role": "admin", "exp": "not-a-number"}, "UNAUTHENTICATED"),
        ({"sub": "u", "custom:role": "admin", "exp": time.time() + 3600, "nbf": time.time() + 600}, "UNAUTHENTICATED"),
        ({"sub": "u", "custom:role": "admin", "exp": time.time() + 3600, "iat": time.time() + 600}, "UNAUTHENTICATED"),
        ({"sub": "u", "custom:role": "admin", "exp": time.time() + 3600, "token_use": "refresh"}, "UNAUTHENTICATED"),
    ],
)
def test_invalid_claims_rejected(claims, expected_code):
    handler = make_handler()
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=claims))
    assert resp["statusCode"] == 401
    assert body_of(resp)["code"] == expected_code


def test_expiry_within_clock_skew_accepted():
    handler = make_handler()
    claims = make_claims(exp=time.time() - 10)  # inside default 60s skew
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=claims))
    assert resp["statusCode"] == 200


def test_audience_checked_when_client_id_configured():
    handler = make_handler(cognito_client_id="client-123")
    claims = make_claims(aud="other-client")
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=claims))
    assert resp["statusCode"] == 401
    claims_ok = make_claims(aud="client-123")
    assert handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=claims_ok))["statusCode"] == 200


@pytest.mark.parametrize(
    "claims",
    [
        {"custom:role": "admin"},
        {"custom:role": "administrator"},
        {"custom:role": "food_resources_head"},
        {"custom:role": "food_resources_officer"},
        {"custom:role": "resources_officer"},
        {"custom:department": "food_resources", "custom:departmentRole": "officer"},
        {"custom:department": "food_resources", "custom:departmentRole": "head"},
        {"custom:department": "Food_Resources", "custom:departmentRole": "Officer"},
        {"cognito:groups": "food_resources_officer"},
        {"custom:permissions": "food_resources_ai:access"},
        {"custom:permissions": "food_resources_ai:*"},
        {"custom:permissions": "*"},
    ],
)
def test_authorised_principals_allowed(claims):
    handler = make_handler()
    full = make_claims(**claims)
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=full))
    assert resp["statusCode"] == 200


@pytest.mark.parametrize(
    "claims",
    [
        {"custom:role": "citizen"},
        {"custom:role": "medical_officer", "custom:department": "medical", "custom:departmentRole": "officer"},
        {"custom:role": "", "custom:department": "food_resources"},  # department without departmentRole
        {"custom:role": "", "custom:department": "food_resources", "custom:departmentRole": "intern"},
        {"custom:role": "", "custom:department": "food_resources", "custom:departmentRole": "viewer"},
        {"custom:role": "", "custom:permissions": "admin_ai:access"},  # wrong module permission
        {"custom:role": ""},
    ],
)
def test_unauthorised_principals_denied_403(claims):
    handler = make_handler()
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(**claims)))
    assert resp["statusCode"] == 403
    assert body_of(resp)["code"] == "FORBIDDEN"


def test_role_spoofing_via_headers_body_query_ignored():
    handler = make_handler()
    event = make_event(
        "POST",
        "/api/v1/resources/ai/analyze?role=admin&department=food_resources",
        body={"resource_requests": [], "role": "admin", "department": "food_resources", "departmentRole": "head"},
        claims=make_claims(**{"custom:role": "citizen"}),
        headers={"X-Role": "admin", "X-Department": "food_resources", "X-Department-Role": "head"},
    )
    resp = handler.handle(event)
    assert resp["statusCode"] == 403


def test_claims_as_json_string_and_http_api_v2_event():
    handler = make_handler()
    claims = make_claims()
    event = {
        "version": "2.0",
        "rawPath": "/api/v1/resources/ai/summary",
        "requestContext": {
            "requestId": "v2-req",
            "http": {"method": "GET", "path": "/api/v1/resources/ai/summary"},
            "authorizer": {"jwt": {"claims": json.dumps(claims)}},
        },
    }
    resp = handler.handle(event)
    assert resp["statusCode"] == 200
    assert body_of(resp)["meta"]["request_id"] == "v2-req"


def test_sensitive_inventory_redaction_by_permission():
    payload = {
        "inventory": [
            {"item_id": "I1", "category": "food", "quantity_available": 20, "warehouse_name": "Secret WH", "latitude": 19.9, "longitude": 73.8, "last_updated": "2026-12-18T02:30:00Z"}
        ]
    }
    handler = make_handler(payload)
    # general AI access permission only -> redacted
    resp = handler.handle(
        make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(**{"custom:role": "", "custom:permissions": "food_resources_ai:access"}))
    )
    assert resp["statusCode"] == 200
    body = body_of(resp)
    assert body["meta"]["sensitivity_redacted"] is True
    assert body["analysis"]["available_inventory"][0]["warehouse_name"] is None
    assert "Secret WH" not in resp["body"]
    # officer -> full details
    resp2 = handler.handle(
        make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(**{"custom:role": "", "custom:department": "food_resources", "custom:departmentRole": "officer"}))
    )
    body2 = body_of(resp2)
    assert body2["meta"]["sensitivity_redacted"] is False
    assert body2["analysis"]["available_inventory"][0]["warehouse_name"] == "Secret WH"


# ---------------------------------------------------------------- routes
def test_analyze_route_success_contract(sample_payload):
    handler = make_handler()
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/analyze", sample_payload, claims=make_claims()))
    assert resp["statusCode"] == 200
    body = body_of(resp)
    assert body["success"] is True
    assert "analysis" in body
    assert body["meta"]["schema_version"] == "2.0"
    assert body["meta"]["data_source"] == "supplied_payload"
    assert resp["headers"]["Cache-Control"] == "no-store"
    assert resp["headers"]["X-Content-Type-Options"] == "nosniff"
    assert "analysis" in body and body["analysis"]["disclaimer"]


def test_summary_provider_success_and_failure(analyzer, sample_payload):
    handler = make_handler(sample_payload)
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
    assert resp["statusCode"] == 200
    assert body_of(resp)["analysis"]["total_reported_demand"]["water"] == 310.0
    # provider error -> 502
    err_handler = FoodResourcesAIHandler(settings=Settings(), provider=StaticProvider(exc=ProviderError("backend down")))
    resp2 = err_handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
    assert resp2["statusCode"] == 502
    assert body_of(resp2)["code"] == "DATA_SOURCE_ERROR"


def test_summary_unconfigured_provider_503():
    handler = FoodResourcesAIHandler(settings=Settings(data_provider="none"))
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
    assert resp["statusCode"] == 503
    assert body_of(resp)["code"] == "DATA_SOURCE_NOT_CONFIGURED"


def test_chat_route_grounded_answer(sample_payload):
    handler = make_handler(sample_payload)
    resp = handler.handle(
        make_event("POST", "/api/v1/resources/ai/chat", {"question": "What are the shortages?"}, claims=make_claims())
    )
    assert resp["statusCode"] == 200
    body = body_of(resp)
    assert body["success"] is True
    assert "water" in body["answer"]
    assert body["chat"]["intent"] == "shortages"
    assert body["chat"]["grounded"] is True
    assert body["chat"]["data_status"] == "ok"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": 123},
        {"question": None},
        {"question": "x" * 1001},
    ],
)
def test_chat_validation_errors_422(payload):
    handler = make_handler({})
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/chat", payload, claims=make_claims()))
    assert resp["statusCode"] == 422
    body = body_of(resp)
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"] and body["details"][0]["field"] == "question"


def test_chat_validates_question_before_loading_provider():
    # provider raises if called; invalid question must fail with 422 not 503/502
    handler = FoodResourcesAIHandler(settings=Settings(data_provider="none"), provider=StaticProvider(exc=ProviderError("should not be called")))
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/chat", {"question": ""}, claims=make_claims()))
    assert resp["statusCode"] == 422


def test_wrong_method_405_with_allow_header():
    handler = make_handler()
    resp = handler.handle(make_event("DELETE", "/api/v1/resources/ai/analyze", claims=make_claims()))
    assert resp["statusCode"] == 405
    assert resp["headers"]["Allow"] == "POST"
    assert body_of(resp)["code"] == "METHOD_NOT_ALLOWED"


def test_unknown_route_404_and_exact_path_matching():
    handler = make_handler()
    for path in ("/api/v1/resources/ai/analyze/extra", "/api/v1/other/resources/ai/analyze", "/api/v1/resources/ai/unknown"):
        resp = handler.handle(make_event("POST", path, {}, claims=make_claims()))
        assert resp["statusCode"] == 404


def test_trailing_slash_and_query_string_normalized():
    handler = make_handler()
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary/?x=1", claims=make_claims()))
    assert resp["statusCode"] == 200


def test_custom_path_prefix():
    handler = make_handler(path_prefix="/api/v2")
    resp = handler.handle(make_event("GET", "/api/v2/resources/ai/summary", claims=make_claims()))
    assert resp["statusCode"] == 200
    resp2 = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
    assert resp2["statusCode"] == 404


# ------------------------------------------------------------------ body
@pytest.mark.parametrize(
    "raw_body,is_base64,expected_status,expected_code",
    [
        ("{bad json", False, 400, "INVALID_JSON"),
        ("", False, 422, "VALIDATION_ERROR"),
        ("[]", False, 422, "VALIDATION_ERROR"),
        ('"string"', False, 422, "VALIDATION_ERROR"),
        ("!!!notbase64", True, 400, "BAD_REQUEST"),
    ],
)
def test_body_errors(raw_body, is_base64, expected_status, expected_code):
    handler = make_handler()
    event = make_event("POST", "/api/v1/resources/ai/analyze", claims=make_claims(), raw_body=raw_body)
    event["isBase64Encoded"] = is_base64
    resp = handler.handle(event)
    assert resp["statusCode"] == expected_status
    assert body_of(resp)["code"] == expected_code


def test_base64_body_decoded():
    handler = make_handler()
    payload = {"resource_requests": []}
    event = make_event("POST", "/api/v1/resources/ai/analyze", claims=make_claims())
    event["body"] = base64.b64encode(json.dumps(payload).encode()).decode()
    event["isBase64Encoded"] = True
    resp = handler.handle(event)
    assert resp["statusCode"] == 200


def test_oversized_body_413():
    handler = make_handler(max_body_bytes=100)
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/analyze", claims=make_claims(), raw_body=json.dumps({"x": "a" * 500})))
    assert resp["statusCode"] == 413
    assert body_of(resp)["code"] == "PAYLOAD_TOO_LARGE"


def test_dataset_wrong_type_422_with_details():
    handler = make_handler()
    resp = handler.handle(
        make_event("POST", "/api/v1/resources/ai/analyze", {"inventory": "not-a-list"}, claims=make_claims())
    )
    assert resp["statusCode"] == 422
    body = body_of(resp)
    assert body["details"] == [{"field": "inventory", "issue": "expected array"}]


def test_metadata_wrong_type_422():
    handler = make_handler()
    resp = handler.handle(
        make_event("POST", "/api/v1/resources/ai/analyze", {"metadata": "x"}, claims=make_claims())
    )
    assert resp["statusCode"] == 422


# ------------------------------------------------------------------ CORS
def test_cors_default_disabled():
    handler = make_handler()
    resp = handler.handle(
        make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(), headers={"origin": "https://evil.example"})
    )
    assert resp["statusCode"] == 200
    assert "Access-Control-Allow-Origin" not in resp["headers"]


def test_cors_configured_allow_list():
    handler = make_handler(cors_allowed_origins=("https://aegis.example.gov.in",))
    ok = handler.handle(
        make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(), headers={"origin": "https://aegis.example.gov.in"})
    )
    assert ok["headers"]["Access-Control-Allow-Origin"] == "https://aegis.example.gov.in"
    bad = handler.handle(
        make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims(), headers={"origin": "https://evil.example"})
    )
    assert "Access-Control-Allow-Origin" not in bad["headers"]
    pre_ok = handler.handle(make_event("OPTIONS", "/api/v1/resources/ai/summary", headers={"origin": "https://aegis.example.gov.in"}))
    assert pre_ok["statusCode"] == 204
    assert pre_ok["headers"]["Access-Control-Allow-Origin"] == "https://aegis.example.gov.in"
    pre_bad = handler.handle(make_event("OPTIONS", "/api/v1/resources/ai/summary", headers={"origin": "https://evil.example"}))
    assert pre_bad["statusCode"] == 403
    assert body_of(pre_bad)["code"] == "CORS_ORIGIN_DENIED"


# ------------------------------------------------------------ error safety
def test_unexpected_exception_returns_generic_500(monkeypatch):
    handler = make_handler()
    def boom(*args, **kwargs):
        raise RuntimeError("very secret internal detail")
    monkeypatch.setattr(handler.analyzer, "analyze", boom)
    resp = handler.handle(make_event("POST", "/api/v1/resources/ai/analyze", {}, claims=make_claims()))
    assert resp["statusCode"] == 500
    body = body_of(resp)
    assert body["error"] == "Internal server error"
    assert "very secret" not in resp["body"]
    assert body["code"] == "INTERNAL_ERROR"


def test_request_id_in_error_and_meta():
    handler = make_handler()
    resp = handler.handle(make_event("GET", "/api/v1/resources/ai/summary", claims=None, request_id="trace-42"))
    assert body_of(resp)["meta"]["request_id"] == "trace-42"


def test_lambda_handler_configuration_error_returns_500(monkeypatch):
    reset_default_handler()
    def bad_from_env(cls=None, environ=None):
        raise ConfigError("invalid env")
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, environ=None: (_ for _ in ()).throw(ConfigError("invalid env"))))
    try:
        resp = lambda_handler(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
        assert resp["statusCode"] == 500
        assert body_of(resp)["code"] == "CONFIGURATION_ERROR"
    finally:
        reset_default_handler()


def test_lambda_handler_caches_and_fails_closed(monkeypatch):
    reset_default_handler()
    monkeypatch.setenv("AEGIS_DATA_PROVIDER", "none")
    try:
        resp = lambda_handler(make_event("GET", "/api/v1/resources/ai/summary", claims=make_claims()))
        assert resp["statusCode"] == 503
        resp_unauth = lambda_handler(make_event("GET", "/api/v1/resources/ai/summary", claims=None))
        assert resp_unauth["statusCode"] == 401
    finally:
        reset_default_handler()
