from datetime import datetime, timezone

import json

FIXED_NOW = datetime(2026, 12, 18, 11, 15, tzinfo=timezone.utc)
VALID_EXP = 4102444800  # 2100-01-01 UTC


def make_claims(**overrides):
    claims = {
        "sub": "user-admin-1",
        "username": "admin_officer",
        "token_use": "access",
        "exp": VALID_EXP,
        "iat": 1700000000,
        "custom:role": "admin",
        "custom:department": "administration",
        "custom:departmentRole": "admin_head",
    }
    claims.update(overrides)
    return claims


def make_event(
    method="GET",
    path="/api/v1/admin/ai/summary",
    *,
    claims=None,
    body=None,
    raw_body=None,
    is_base64=False,
    headers=None,
    request_id="req-test-1",
    v2=False,
    authorizer_present=True,
):
    event = {}
    if v2:
        event["rawPath"] = path
        event["requestContext"] = {"requestId": request_id, "http": {"method": method}}
    else:
        event["httpMethod"] = method
        event["path"] = path
        event["requestContext"] = {"requestId": request_id}
    if authorizer_present:
        if claims is None:
            claims = make_claims()
        event["requestContext"]["authorizer"] = {"claims": claims}
    if body is not None:
        event["body"] = json.dumps(body)
    if raw_body is not None:
        event["body"] = raw_body
    if is_base64:
        event["isBase64Encoded"] = True
    if headers:
        event["headers"] = headers
    return event
