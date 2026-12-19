import json, time
import pytest
from tests.ai.security.conftest import claims, event, report
from app.ai.security.handlers.api_handler import lambda_handler
from app.ai.security.services.auth import authorize, HttpError

ANALYZE = "/api/v1/security/ai/analyze"
BODY = {"victim_reports": [report()]}


def call(**kw):
    r = lambda_handler(event(**kw))
    return r["statusCode"], json.loads(r["body"])


@pytest.mark.parametrize("c", [None, {}, "str", []])
def test_missing_claims_fail_closed(c):
    e = event("POST", ANALYZE, c=None, body=BODY)
    if c is not None:
        e["requestContext"]["authorizer"] = {"claims": c}
    assert lambda_handler(e)["statusCode"] == 401


def test_no_request_context_and_bad_event():
    assert lambda_handler({"httpMethod": "GET", "path": "/api/v1/security/ai/summary"})["statusCode"] == 401
    assert lambda_handler({})["statusCode"] == 401
    assert lambda_handler(None)["statusCode"] == 400
    assert lambda_handler("x")["statusCode"] == 400


@pytest.mark.parametrize("ctx", ["x", 5, [], {"authorizer": "x"}, {"authorizer": {"claims": "x"}}, {"authorizer": {"jwt": "x"}}])
def test_malformed_request_context_is_401(ctx):
    assert lambda_handler({"httpMethod": "GET", "path": "/api/v1/security/ai/summary", "requestContext": ctx})["statusCode"] == 401


def test_expired_and_invalid_token_claims():
    assert call(method="POST", path=ANALYZE, c=claims(exp=str(int(time.time()) - 10)), body=BODY)[0] == 401
    assert call(method="POST", path=ANALYZE, c=claims(exp="garbage"), body=BODY)[0] == 401
    assert call(method="POST", path=ANALYZE, c=claims(token_use="refresh"), body=BODY)[0] == 401
    assert call(method="POST", path=ANALYZE, c=claims(sub=""), body=BODY)[0] == 401
    assert call(method="POST", path=ANALYZE, c=claims(exp=str(int(time.time()) + 600)), body=BODY)[0] == 200


@pytest.mark.parametrize("dept,role", [("citizen", "officer"), ("medical", "head"), ("", "officer"), ("security", ""),
                                       (None, None), (["security"], "officer"), ("administration", "head")])
def test_wrong_department_or_role_denied(dept, role):
    c = {"sub": "u", "custom:department": dept, "custom:departmentRole": role}
    assert call(method="POST", path=ANALYZE, c=c, body=BODY)[0] == 403


def test_victim_role_claim_without_department_denied():
    assert call(method="POST", path=ANALYZE, c={"sub": "u", "custom:role": "security_officer"}, body=BODY)[0] == 403


def test_allowed_roles_and_departments_configurable(monkeypatch):
    monkeypatch.setenv("SECURITY_AI_ALLOWED_ROLES", "head,officer")
    assert call(method="POST", path=ANALYZE, c=claims(role="Head"), body=BODY)[0] == 200
    assert call(method="POST", path=ANALYZE, c=claims(role="volunteer"), body=BODY)[0] == 403
    monkeypatch.setenv("SECURITY_AI_ALLOWED_DEPARTMENTS", "security,administration")
    assert call(method="POST", path=ANALYZE, c=claims(dept="Administration"), body=BODY)[0] == 200
    monkeypatch.setenv("AUTH_DEPARTMENT_CLAIM", "dept"); monkeypatch.setenv("AUTH_ROLE_CLAIM", "departmentRole")
    assert call(method="POST", path=ANALYZE, c={"sub": "u", "dept": "security", "departmentRole": "head"}, body=BODY)[0] == 200


def test_http_api_v2_claims_shape():
    e = event("POST", ANALYZE, c=None, body=BODY)
    e["requestContext"]["authorizer"] = {"jwt": {"claims": claims()}}
    assert lambda_handler(e)["statusCode"] == 200


def test_authorization_precedes_routing_and_body_parsing():
    assert call(method="POST", path="/api/v1/other", c=None, body="{bad")[0] == 401
    assert call(method="POST", path=ANALYZE, c=claims(dept="citizen"), body="{bad")[0] == 403


@pytest.mark.parametrize("body,status", [(None, 400), ("", 400), ("{bad", 400), ("[1]", 400), ('"str"', 400), ("null", 400), ("123", 400)])
def test_malformed_bodies_are_4xx_not_500(body, status):
    e = event("POST", ANALYZE, c=claims())
    if body is not None:
        e["body"] = body
    assert lambda_handler(e)["statusCode"] == status


def test_oversized_and_base64_bodies():
    import base64
    e = event("POST", ANALYZE, c=claims(), body={"victim_reports": [{}] * 5001})
    assert lambda_handler(e)["statusCode"] == 413
    e = event("POST", ANALYZE, c=claims(), body="x" * 1_000_001)
    assert lambda_handler(e)["statusCode"] == 413
    e = event("POST", ANALYZE, c=claims()); e["body"] = base64.b64encode(json.dumps(BODY).encode()).decode(); e["isBase64Encoded"] = True
    assert lambda_handler(e)["statusCode"] == 200
    e["body"] = "!!!"; assert lambda_handler(e)["statusCode"] == 400


def test_hostile_values_inside_valid_json_do_not_500():
    body = {"victim_reports": [{"incident_id": {"a": 1}, "description": {"x": 1}, "latitude": "x", "timestamp": [1], "severity": 5, "status": 7}]}
    code, b = call(method="POST", path=ANALYZE, c=claims(), body=body)
    assert code == 200 and b["success"]


def test_routes_and_methods():
    assert call(method="GET", path=ANALYZE, c=claims())[0] == 405
    assert call(method="POST", path="/api/v1/security/ai/summary", c=claims(), body=BODY)[0] == 405
    assert call(method="GET", path="/api/v1/security/ai/nope", c=claims())[0] == 404


def test_analyze_response_shape_and_labels():
    code, b = call(method="POST", path=ANALYZE, c=claims(), body=BODY)
    i = b["intelligence"]
    assert code == 200 and i["input_source"] == "client_supplied" and i["ai_generated"] and b["requestId"] == "req-1"
    assert "Input was client-supplied" in i["situation_report"]


def test_summary_requires_config_and_token(monkeypatch):
    assert call(c=claims())[0] == 503  # nothing configured -> explicit, not a fake zero result
    monkeypatch.setenv("AEGIS_API_BASE_URL", "http://127.0.0.1:1")
    assert call(c=claims(), headers={})[0] == 401
    assert call(c=claims())[0] == 503  # base set, incidents path not set


def test_unexpected_exception_returns_generic_500(monkeypatch):
    import app.ai.security.handlers.api_handler as h
    monkeypatch.setattr(h.SecurityAIAnalyzer, "analyze", lambda *a, **k: 1 / 0)
    code, b = call(method="POST", path=ANALYZE, c=claims(), body=BODY)
    assert code == 500 and b["error"] == "Internal error" and "division" not in json.dumps(b)


def test_cors_header_only_when_configured(monkeypatch):
    r = lambda_handler(event("POST", ANALYZE, c=claims(), body=BODY))
    assert "Access-Control-Allow-Origin" not in r["headers"]
    monkeypatch.setenv("ALLOWED_ORIGIN", "https://aegis.example")
    assert lambda_handler(event("POST", ANALYZE, c=claims(), body=BODY))["headers"]["Access-Control-Allow-Origin"] == "https://aegis.example"
    monkeypatch.setenv("ALLOWED_ORIGIN", "*")
    assert "Access-Control-Allow-Origin" not in lambda_handler(event("POST", ANALYZE, c=claims(), body=BODY))["headers"]
