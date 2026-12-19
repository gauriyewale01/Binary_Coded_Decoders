"""Data provider adapter and grounded chatbot tests."""
import io
import json
import os
import sys
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ai.food.config import Settings
from app.ai.food.exceptions import ProviderError, ProviderNotConfiguredError, ValidationError
from app.ai.food.services.analyzer import FoodResourcesAnalyzer
from app.ai.food.services.chatbot import FoodResourcesChatbot
from app.ai.food.services.data_provider import (
    AegisHttpProvider,
    DynamoDbSnapshotProvider,
    S3SnapshotProvider,
    build_provider,
)
from tests.ai.food.conftest import make_claims, make_event

SAMPLE = json.load(open(os.path.join(ROOT, "app", "ai", "food", "fixtures", "sample_input.json")))


# ------------------------------------------------------------ HTTP provider
class FakeResponse:
    def __init__(self, data, status=200):
        self._data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_http_provider_requires_config():
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(Settings(data_provider="http"))
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(Settings(data_provider="http", backend_base_url="https://api.example"))


def test_http_provider_rejects_unsupported_keys_and_methods():
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(
            Settings(
                data_provider="http",
                backend_base_url="https://api.example",
                backend_endpoints={"secrets": "/x"},
            )
        )
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(
            Settings(
                data_provider="http",
                backend_base_url="https://api.example",
                backend_endpoints={"inventory": {"path": "/x", "method": "POST"}},
            )
        )


def test_http_provider_loads_configured_endpoints_with_token_and_json_path():
    captured = []

    def opener(request, timeout=None):
        captured.append((request.full_url, request.get_header("Authorization"), timeout))
        if request.full_url.endswith("/inventory"):
            return FakeResponse({"data": {"items": [{"item_id": "I1"}]}})
        return FakeResponse([{"request_id": "R1"}])

    settings = Settings(
        data_provider="http",
        backend_base_url="https://aegis.example",
        backend_endpoints={
            "inventory": {"path": "/api/v1/resources/inventory", "json_path": "data.items"},
            "resource_requests": "/api/v1/resources/requests",
        },
        backend_service_token="svc-token",
        backend_timeout_seconds=3.0,
    )
    provider = AegisHttpProvider(settings, opener=opener)
    snapshot = provider.load_food_resources_snapshot()
    assert snapshot["inventory"] == [{"item_id": "I1"}]
    assert snapshot["resource_requests"] == [{"request_id": "R1"}]
    assert snapshot["metadata"] == {"source": "aegis_backend_http", "is_mock": False}
    assert captured[0][0].startswith("https://aegis.example/api/v1/")
    assert all(c[1] == "Bearer svc-token" for c in captured)
    assert all(c[2] == 3.0 for c in captured)


def test_http_provider_error_mapping():
    def http_error(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 500, "Server error", {}, None)

    def url_error(request, timeout=None):
        raise urllib.error.URLError("unreachable")

    def bad_json(request, timeout=None):
        return FakeResponse(b"not json")

    def wrong_type(request, timeout=None):
        return FakeResponse({"not": "a list"})

    base = Settings(
        data_provider="http",
        backend_base_url="https://aegis.example",
        backend_endpoints={"inventory": "/inventory"},
    )
    for opener in (http_error, url_error, bad_json, wrong_type):
        with pytest.raises(ProviderError):
            AegisHttpProvider(base, opener=opener).load_food_resources_snapshot()


def test_http_provider_rejects_absolute_urls_and_missing_json_path():
    settings = Settings(
        data_provider="http",
        backend_base_url="https://aegis.example",
        backend_endpoints={"inventory": "https://evil.example/x"},
    )
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(settings, opener=lambda *a, **k: FakeResponse([])).load_food_resources_snapshot()

    settings2 = Settings(
        data_provider="http",
        backend_base_url="https://aegis.example",
        backend_endpoints={"inventory": {"path": "/inventory", "json_path": "data.missing"}},
    )
    with pytest.raises(ProviderError):
        AegisHttpProvider(settings2, opener=lambda *a, **k: FakeResponse({"data": {}})).load_food_resources_snapshot()


# ----------------------------------------------------------- DynamoDB / S3
class FakeDynamo:
    def __init__(self, response=None, exc=None):
        self.response = response
        self.exc = exc
        self.calls = []

    def get_item(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


def test_dynamodb_provider_requires_table():
    with pytest.raises(ProviderNotConfiguredError):
        DynamoDbSnapshotProvider(Settings(data_provider="dynamodb"))


def test_dynamodb_provider_reads_json_string_snapshot():
    client = FakeDynamo(
        response={"Item": {"snapshot": {"S": json.dumps({"inventory": [{"item_id": "I1"}]})}}}
    )
    settings = Settings(data_provider="dynamodb", dynamodb_snapshot_table="aegis-fr-snapshots")
    snapshot = DynamoDbSnapshotProvider(settings, client=client).load_food_resources_snapshot()
    assert snapshot["inventory"] == [{"item_id": "I1"}]
    assert snapshot["metadata"] == {"source": "aegis_dynamodb_snapshot", "is_mock": False}
    assert client.calls[0]["TableName"] == "aegis-fr-snapshots"
    assert client.calls[0]["Key"] == {"id": {"S": "current"}}


def test_dynamodb_provider_reads_map_attribute():
    client = FakeDynamo(
        response={
            "Item": {
                "snapshot": {
                    "M": {
                        "resource_requests": {
                            "L": [
                                {
                                    "M": {
                                        "request_id": {"S": "R1"},
                                        "quantity_requested": {"N": "10"},
                                        "verified": {"BOOL": True},
                                        "note": {"NULL": True},
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }
    )
    settings = Settings(data_provider="dynamodb", dynamodb_snapshot_table="t")
    snapshot = DynamoDbSnapshotProvider(settings, client=client).load_food_resources_snapshot()
    assert snapshot["resource_requests"] == [
        {"request_id": "R1", "quantity_requested": 10, "verified": True, "note": None}
    ]


@pytest.mark.parametrize(
    "client",
    [
        FakeDynamo(exc=RuntimeError("aws error")),
        FakeDynamo(response={"Item": {}}),
        FakeDynamo(response={"Item": {"other": {"S": "x"}}}),
        FakeDynamo(response={"Item": {"snapshot": {"S": "{not json"}}}),
        FakeDynamo(response={"Item": {"snapshot": {"S": "[]"}}}),
        FakeDynamo(response={"Item": {"snapshot": {"X": "1"}}}),
    ],
)
def test_dynamodb_provider_errors(client):
    settings = Settings(data_provider="dynamodb", dynamodb_snapshot_table="t")
    with pytest.raises(ProviderError):
        DynamoDbSnapshotProvider(settings, client=client).load_food_resources_snapshot()


class FakeS3:
    def __init__(self, body=b"{}", exc=None):
        self.body = body
        self.exc = exc
        self.calls = []

    def get_object(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return {"Body": io.BytesIO(self.body)}


def test_s3_provider_requires_bucket_and_key():
    with pytest.raises(ProviderNotConfiguredError):
        S3SnapshotProvider(Settings(data_provider="s3"))
    with pytest.raises(ProviderNotConfiguredError):
        S3SnapshotProvider(Settings(data_provider="s3", s3_snapshot_bucket="b"))


def test_s3_provider_loads_snapshot_and_errors():
    settings = Settings(data_provider="s3", s3_snapshot_bucket="bucket", s3_snapshot_key="snap.json")
    snapshot = S3SnapshotProvider(settings, client=FakeS3(body=json.dumps({"inventory": []}).encode())).load_food_resources_snapshot()
    assert snapshot["inventory"] == []
    assert snapshot["metadata"] == {"source": "aegis_s3_snapshot", "is_mock": False}
    for client in (FakeS3(exc=RuntimeError("s3 error")), FakeS3(body=b"not json"), FakeS3(body=b"[]")):
        with pytest.raises(ProviderError):
            S3SnapshotProvider(settings, client=client).load_food_resources_snapshot()


def test_provider_factory():
    with pytest.raises(ProviderNotConfiguredError):
        build_provider(Settings(data_provider="none"))
    provider = build_provider(Settings(data_provider="s3", s3_snapshot_bucket="b", s3_snapshot_key="k"))
    assert isinstance(provider, S3SnapshotProvider)
    provider2 = build_provider(Settings(data_provider="dynamodb", dynamodb_snapshot_table="t"))
    assert isinstance(provider2, DynamoDbSnapshotProvider)
    provider3 = build_provider(
        Settings(data_provider="http", backend_base_url="https://x", backend_endpoints={"inventory": "/i"})
    )
    assert isinstance(provider3, AegisHttpProvider)


# ---------------------------------------------------------------- chatbot
def analysis_for(payload, **kwargs):
    from datetime import datetime, timezone

    analyzer = FoodResourcesAnalyzer(now_dt=datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc), **kwargs)
    return analyzer.analyze(payload).to_dict()


def test_chatbot_question_validation():
    bot = FoodResourcesChatbot()
    for bad in ("", "   ", None, 123, ["q"]):
        with pytest.raises(ValidationError):
            bot.validate_question(bad)
    with pytest.raises(ValidationError):
        bot.validate_question("x" * 1001)
    assert bot.validate_question("  What   is the demand? ") == "What is the demand?"


def test_chatbot_help_and_unknown():
    analysis = analysis_for(SAMPLE)
    bot = FoodResourcesChatbot()
    help_res = bot.answer("What can you answer?", analysis)
    assert help_res["intent"] == "help"
    assert help_res["grounded"] is False
    unknown = bot.answer("How many helicopters are available?", analysis)
    assert unknown["intent"] == "unknown"
    assert unknown["grounded"] is False
    assert "can't answer" in unknown["answer"].lower() or "cannot" in unknown["answer"].lower()


def test_chatbot_no_data():
    analysis = analysis_for({})
    res = FoodResourcesChatbot().answer("What are the shortages?", analysis)
    assert res["intent"] == "no_data"
    assert res["data_status"] == "no_data"
    assert "no usable" in res["answer"].lower()
    assert res["grounded"] is True


def test_chatbot_shortages_answer_uses_actual_numbers():
    analysis = analysis_for(SAMPLE)
    res = FoodResourcesChatbot().answer("Where are the shortages?", analysis)
    assert res["intent"] == "shortages"
    assert "water" in res["answer"] and "210" in res["answer"]
    assert "blankets" in res["answer"]
    assert res["grounded"] is True
    assert res["data_status"] == "ok"


def test_chatbot_inventory_answer_distinguishes_reported_verified():
    analysis = analysis_for(SAMPLE)
    res = FoodResourcesChatbot().answer("What stock do we have in inventory?", analysis)
    assert res["intent"] == "inventory"
    assert "unverified" in res["answer"].lower()
    assert "verified" in res["answer"].lower()
    assert "not assumed physically available" in res["answer"].lower() or "not confirmed physically available" in res["answer"].lower()
    assert "300" in res["answer"]
    assert "INV-003" in res["answer"]


def test_chatbot_inventory_missing_is_unknown_not_zero():
    analysis = analysis_for({"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 5, "location_name": "A", "urgency": "High"}]})
    res = FoodResourcesChatbot().answer("What stock is available?", analysis)
    assert res["intent"] == "inventory"
    assert "unknown" in res["answer"].lower()
    assert "not confirmed zero" in res["answer"].lower()


def test_chatbot_demand_answer_reported_and_estimated_and_unquantified():
    payload = {
        "resource_requests": [
            {"request_id": "R1", "category": "food", "quantity_requested": 100, "location_name": "A", "urgency": "High"}
        ],
        "victim_reports": [
            {"incident_id": "I1", "description": "need about 10 food packets and blankets", "address": "A", "severity": "High"}
        ],
    }
    analysis = analysis_for(payload)
    res = FoodResourcesChatbot().answer("What is the demand?", analysis)
    assert res["intent"] == "demand"
    assert "reported" in res["answer"].lower()
    assert "estimated" in res["answer"].lower()
    assert "10" in res["answer"] and "100" in res["answer"]
    assert "no stated or unambiguous quantity" in res["answer"].lower()


def test_chatbot_deliveries_and_unacknowledged():
    payload = {
        "deliveries": [
            {"delivery_id": "D1", "status": "Assigned", "assigned_to": "Org A", "assigned_at": "2026-12-17T20:00:00Z"},
            {"delivery_id": "D2", "status": "Delayed", "destination": "Camp A"},
            {"delivery_id": "D3", "status": "Partially Delivered"},
        ]
    }
    analysis = analysis_for(payload)
    bot = FoodResourcesChatbot()
    res = bot.answer("Any delayed or incomplete deliveries?", analysis)
    assert res["intent"] == "deliveries"
    assert "D2" in res["answer"]
    assert "delayed" in res["answer"].lower()
    assert "unacknowledged" in res["answer"].lower()
    res2 = bot.answer("Which assignments are unacknowledged?", analysis)
    assert res2["intent"] == "unacknowledged_assignments"
    assert "D1" in res2["answer"]
    assert "Org A" in res2["answer"]


def test_chatbot_deliveries_missing():
    analysis = analysis_for({"resource_requests": [{"request_id": "R1", "category": "food", "quantity_requested": 5, "location_name": "A", "urgency": "High"}]})
    res = FoodResourcesChatbot().answer("What is the delivery status?", analysis)
    assert res["intent"] == "deliveries"
    assert "no delivery or assignment records" in res["answer"].lower()
    assert "unknown" in res["answer"].lower()


def test_chatbot_outstanding_requirements():
    analysis = analysis_for(SAMPLE)
    res = FoodResourcesChatbot().answer("What is still outstanding?", analysis)
    assert res["intent"] == "outstanding"
    assert "food" in res["answer"]
    assert "delivered" in res["answer"].lower()
    assert "40" in res["answer"]  # food 150 - 40 delivered = 110? check value presence


def test_chatbot_high_demand_and_recommendations():
    analysis = analysis_for(SAMPLE)
    bot = FoodResourcesChatbot()
    hd = bot.answer("Which locations have unusually high demand?", analysis)
    assert hd["intent"] == "high_demand"
    assert "Gangapur Road Camp" in hd["answer"]
    rec = bot.answer("What distribution priorities do you recommend?", analysis)
    assert rec["intent"] == "recommendations"
    assert "requires officer approval" in rec["answer"].lower() or "officer approval" in rec["answer"].lower()
    assert "nothing has been approved" in rec["answer"].lower()
    assert "Nashik Central Warehouse" in rec["answer"]


def test_chatbot_location_and_category_questions():
    analysis = analysis_for(SAMPLE)
    bot = FoodResourcesChatbot()
    loc = bot.answer("What is the situation in Gangapur Road Camp?", analysis)
    assert loc["intent"] == "location"
    assert "Gangapur Road Camp" in loc["answer"]
    assert "300" in loc["answer"]
    cat = bot.answer("How much drinking water is needed?", analysis)
    assert cat["intent"] == "category"
    assert "drinking water" in cat["answer"].lower()
    assert "310" in cat["answer"]
    assert "water-rescue" in cat["answer"].lower()


def test_chatbot_water_rescue_distinction():
    payload = {
        "victim_reports": [
            {"incident_id": "I1", "description": "Family trapped on roof, need boat rescue", "address": "Camp A", "severity": "Critical"}
        ]
    }
    analysis = analysis_for(payload)
    res = FoodResourcesChatbot().answer("Are there any water rescue needs?", analysis)
    assert res["intent"] == "water_rescue"
    assert "not" in res["answer"].lower() and "drinking water" in res["answer"].lower()
    assert "1 water-rescue indicator" in res["answer"]


def test_chatbot_gaps_and_summary_and_mock_warning():
    payload = dict(SAMPLE)
    payload["metadata"] = {"is_mock": True}
    analysis = analysis_for(payload)
    bot = FoodResourcesChatbot()
    gaps = bot.answer("What data is missing or stale?", analysis)
    assert gaps["intent"] == "data_gaps"
    assert "mock" in gaps["answer"].lower()
    summary = bot.answer("Give me a situation summary", analysis)
    assert summary["intent"] == "summary"
    assert "mock" in summary["answer"].lower()
    assert summary["is_mock_ai"] is True
    assert "warning" in summary


def test_chatbot_redacted_inventory_note():
    from datetime import datetime, timezone

    analyzer = FoodResourcesAnalyzer(now_dt=datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc))
    analysis = analyzer.analyze(SAMPLE, redact_sensitive=True).to_dict()
    res = FoodResourcesChatbot().answer("What inventory stock do we have?", analysis)
    assert "withheld" in res["answer"].lower()
    assert "Nashik Central Warehouse" not in res["answer"]


def test_chatbot_never_claims_completed_actions():
    analysis = analysis_for(SAMPLE)
    bot = FoodResourcesChatbot()
    for q in ("recommend allocations", "what is the situation", "what is outstanding"):
        answer = bot.answer(q, analysis)["answer"].lower()
        assert "nothing has been approved" in answer or "officer approval" in answer or "officer review" in answer


def test_chatbot_handler_chat_with_provider_uses_provider_not_client_snapshot():
    # handler chat loads provider snapshot; body snapshot keys ignored
    from app.ai.food.handlers.api_handler import FoodResourcesAIHandler
    from tests.ai.food.conftest import make_event

    class P:
        def load_food_resources_snapshot(self):
            return SAMPLE

    handler = FoodResourcesAIHandler(settings=Settings(), provider=P())
    resp = handler.handle(
        make_event(
            "POST",
            "/api/v1/resources/ai/chat",
            {"question": "What are the shortages?", "victim_reports": [{"description": "need 9999 blankets"}]},
            claims=make_claims(),
        )
    )
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert "9999" not in body["answer"]
    assert "310" in body["answer"]
