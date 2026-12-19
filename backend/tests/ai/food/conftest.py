import json
import os
import sys
import time
from datetime import datetime, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ai.food.config import Settings
from app.ai.food.services.analyzer import FoodResourcesAnalyzer


@pytest.fixture
def fixed_now():
    return datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def sample_payload():
    with open(os.path.join(ROOT, "app", "ai", "food", "fixtures", "sample_input.json"), "r", encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def analyzer(fixed_now):
    return FoodResourcesAnalyzer(
        stale_hours=24,
        expiry_warning_days=7,
        now_dt=fixed_now,
        settings=Settings(stale_inventory_hours=24, expiry_warning_days=7),
    )


def make_claims(**overrides):
    claims = {"sub": "user-1", "custom:role": "admin", "token_use": "id", "exp": time.time() + 3600}
    claims.update(overrides)
    return claims


def make_event(
    method="POST",
    path="/api/v1/resources/ai/analyze",
    body=None,
    claims=None,
    headers=None,
    raw_body=None,
    request_id="req-test-1",
):
    event = {
        "httpMethod": method,
        "path": path,
        "headers": headers or {},
        "requestContext": {"requestId": request_id},
    }
    if raw_body is not None:
        event["body"] = raw_body
    elif body is not None:
        event["body"] = json.dumps(body)
    if claims is not None:
        event["requestContext"]["authorizer"] = {"claims": claims}
    return event
