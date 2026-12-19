import copy
import json
import os
import sys
from datetime import datetime, timezone

import pytest

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.ai.admin.config import Settings  # noqa: E402
from tests.ai.admin.helpers import make_claims, make_event  # noqa: E402,F401

FIXED_NOW = datetime(2026, 12, 18, 11, 15, tzinfo=timezone.utc)
VALID_EXP = 4102444800  # 2100-01-01 UTC


@pytest.fixture
def now_dt():
    return FIXED_NOW


@pytest.fixture
def fixed_now():
    return FIXED_NOW


@pytest.fixture
def settings():
    return Settings.from_env({})


@pytest.fixture
def sample_payload():
    path = os.path.join(BACKEND_ROOT, "app", "ai", "admin", "fixtures", "sample_input.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture
def deep_copy():
    return lambda value: copy.deepcopy(value)
