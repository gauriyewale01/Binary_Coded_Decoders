import io
import json
from urllib.error import HTTPError, URLError

import pytest

from app.ai.admin.config import Settings
from app.ai.admin.exceptions import ProviderError, ProviderNotConfiguredError, ValidationError
from app.ai.admin.services.analyzer import AdministrationAIAnalyzer
from app.ai.admin.services.chatbot import AdministrationChatbot
from app.ai.admin.services.data_provider import (
    AegisHttpProvider,
    DynamoDbSnapshotProvider,
    S3SnapshotProvider,
    build_provider,
)
from tests.ai.admin.helpers import FIXED_NOW


# ---------------------------------------------------------------------------
# HTTP provider
# ---------------------------------------------------------------------------

class FakeHttpResponse:
    def __init__(self, payload, status=200):
        self._body = json.dumps(payload).encode()
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_http_provider_requires_explicit_configuration():
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(Settings.from_env({}))
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(Settings.from_env({"AEGIS_BACKEND_BASE_URL": "https://api.example"}))
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(
            Settings.from_env(
                {
                    "AEGIS_BACKEND_BASE_URL": "https://api.example",
                    "AEGIS_BACKEND_ENDPOINTS": json.dumps({"made_up_dataset": "/x"}),
                }
            )
        )
    with pytest.raises(ProviderNotConfiguredError):
        AegisHttpProvider(
            Settings.from_env(
                {
                    "AEGIS_BACKEND_BASE_URL": "https://api.example",
                    "AEGIS_BACKEND_ENDPOINTS": json.dumps({"incidents": "https://evil/absolute"}),
                }
            )
        ).load_administration_snapshot()


def test_http_provider_reads_configured_paths_and_token():
    calls = []

    def opener(request, timeout=None):
        calls.append({"url": request.full_url, "headers": dict(request.header_items()), "timeout": timeout})
        if request.full_url.endswith("/incidents"):
            return FakeHttpResponse({"data": {"items": [{"incident_id": "A-1"}]}})
        if request.full_url.endswith("/records"):
            return FakeHttpResponse({"admin_records": {"overdue_tasks": []}})
        return FakeHttpResponse([])

    settings = Settings.from_env(
        {
            "AEGIS_DATA_PROVIDER": "http",
            "AEGIS_BACKEND_BASE_URL": "https://api.example/base/",
            "AEGIS_BACKEND_ENDPOINTS": json.dumps(
                {
                    "incidents": {"path": "/incidents", "json_path": "data.items"},
                    "admin_records": {"path": "/records", "json_path": "admin_records"},
                    "sos_reports": "/sos",
                }
            ),
            "AEGIS_BACKEND_SERVICE_TOKEN": "service-token-value",
            "AEGIS_BACKEND_TIMEOUT_SECONDS": "3",
        }
    )
    provider = build_provider(settings)
    assert isinstance(provider, AegisHttpProvider)
    provider._opener = opener
    snapshot = provider.load_administration_snapshot()
    assert snapshot["incidents"] == [{"incident_id": "A-1"}]
    assert snapshot["admin_records"] == {"overdue_tasks": []}
    assert snapshot["sos_reports"] == []
    assert snapshot["metadata"]["source"] == "aegis_backend_http"
    assert snapshot["metadata"]["is_mock"] is False
    assert calls[0]["url"] == "https://api.example/base/incidents"
    assert calls[0]["headers"]["Authorization"] == "Bearer service-token-value"
    assert calls[0]["timeout"] == 3.0


def test_http_provider_error_mapping():
    settings = Settings.from_env(
        {
            "AEGIS_DATA_PROVIDER": "http",
            "AEGIS_BACKEND_BASE_URL": "https://api.example",
            "AEGIS_BACKEND_ENDPOINTS": json.dumps({"incidents": "/incidents"}),
        }
    )

    def http_error(request, timeout=None):
        raise HTTPError(request.full_url, 500, "boom", {}, io.BytesIO(b""))

    with pytest.raises(ProviderError, match="HTTP 500"):
        AegisHttpProvider(settings, opener=http_error).load_administration_snapshot()

    def network_error(request, timeout=None):
        raise URLError("unreachable")

    with pytest.raises(ProviderError, match="unreachable"):
        AegisHttpProvider(settings, opener=network_error).load_administration_snapshot()

    def bad_json(request, timeout=None):
        class BadResponse:
            status = 200

            def read(self):
                return b"not-json"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return BadResponse()

    with pytest.raises(ProviderError, match="invalid JSON"):
        AegisHttpProvider(settings, opener=bad_json).load_administration_snapshot()

    def wrong_type(request, timeout=None):
        return FakeHttpResponse({"not": "a list"})

    with pytest.raises(ProviderError, match="unexpected type"):
        AegisHttpProvider(settings, opener=wrong_type).load_administration_snapshot()

    def missing_json_path(request, timeout=None):
        return FakeHttpResponse({"other": {}})

    wrapped = Settings.from_env(
        {
            "AEGIS_DATA_PROVIDER": "http",
            "AEGIS_BACKEND_BASE_URL": "https://api.example",
            "AEGIS_BACKEND_ENDPOINTS": json.dumps({"incidents": {"path": "/incidents", "json_path": "data.items"}}),
        }
    )
    with pytest.raises(ProviderError, match="json_path"):
        AegisHttpProvider(wrapped, opener=missing_json_path).load_administration_snapshot()


def test_build_provider_none_and_invalid():
    with pytest.raises(ProviderNotConfiguredError):
        build_provider(Settings.from_env({}))
    with pytest.raises(ProviderNotConfiguredError):
        build_provider(Settings.from_env({"AEGIS_DATA_PROVIDER": "dynamodb"}))
    with pytest.raises(ProviderNotConfiguredError):
        build_provider(Settings.from_env({"AEGIS_DATA_PROVIDER": "s3"}))


# ---------------------------------------------------------------------------
# DynamoDB and S3 providers
# ---------------------------------------------------------------------------

def test_dynamodb_snapshot_provider():
    payload = {"incidents": [], "metadata": {"is_mock": False}}

    class FakeDynamo:
        def __init__(self, item):
            self.item = item

        def get_item(self, **kwargs):
            self.kwargs = kwargs
            return {"Item": self.item} if self.item is not None else {}

    settings = Settings.from_env(
        {
            "AEGIS_DATA_PROVIDER": "dynamodb",
            "AEGIS_DYNAMODB_SNAPSHOT_TABLE": "aegis-admin-snapshots",
            "AEGIS_DYNAMODB_SNAPSHOT_KEY_NAME": "pk",
            "AEGIS_DYNAMODB_SNAPSHOT_KEY_VALUE": "current",
            "AEGIS_DYNAMODB_SNAPSHOT_ATTRIBUTE": "snapshot",
        }
    )
    client = FakeDynamo({"snapshot": {"S": json.dumps(payload)}})
    provider = build_provider(settings)
    # inject fake client
    provider._client = client
    snapshot = provider.load_administration_snapshot()
    assert snapshot["incidents"] == []
    assert snapshot["metadata"]["source"] == "aegis_dynamodb_snapshot"
    assert client.kwargs == {
        "TableName": "aegis-admin-snapshots",
        "Key": {"pk": {"S": "current"}},
    }

    client_map = FakeDynamo({"snapshot": {"M": {"incidents": {"L": []}}}})
    provider2 = DynamoDbSnapshotProvider(settings, client=client_map)
    assert provider2.load_administration_snapshot()["incidents"] == []

    with pytest.raises(ProviderError, match="not found"):
        DynamoDbSnapshotProvider(settings, client=FakeDynamo(None)).load_administration_snapshot()
    with pytest.raises(ProviderError, match="missing the configured snapshot attribute"):
        DynamoDbSnapshotProvider(settings, client=FakeDynamo({"other": {"S": "x"}})).load_administration_snapshot()
    with pytest.raises(ProviderError, match="not valid JSON"):
        DynamoDbSnapshotProvider(settings, client=FakeDynamo({"snapshot": {"S": "{bad"}})).load_administration_snapshot()
    with pytest.raises(ProviderError, match="JSON object"):
        DynamoDbSnapshotProvider(settings, client=FakeDynamo({"snapshot": {"S": "[]"}})).load_administration_snapshot()

    class Boom:
        def get_item(self, **kwargs):
            raise RuntimeError("denied")

    with pytest.raises(ProviderError, match="Failed to read"):
        DynamoDbSnapshotProvider(settings, client=Boom()).load_administration_snapshot()


def test_s3_snapshot_provider():
    class FakeS3:
        def __init__(self, body=b"{}", error=None):
            self.body = body
            self.error = error
            self.kwargs = None

        def get_object(self, **kwargs):
            self.kwargs = kwargs
            if self.error:
                raise self.error
            return {"Body": io.BytesIO(self.body)}

    settings = Settings.from_env(
        {
            "AEGIS_DATA_PROVIDER": "s3",
            "AEGIS_S3_SNAPSHOT_BUCKET": "aegis-reports",
            "AEGIS_S3_SNAPSHOT_KEY": "admin/latest.json",
        }
    )
    client = FakeS3(body=json.dumps({"incidents": [{"incident_id": "S3-1"}]}).encode())
    provider = build_provider(settings)
    provider._client = client
    snapshot = provider.load_administration_snapshot()
    assert snapshot["incidents"][0]["incident_id"] == "S3-1"
    assert snapshot["metadata"]["source"] == "aegis_s3_snapshot"
    assert client.kwargs == {"Bucket": "aegis-reports", "Key": "admin/latest.json"}

    with pytest.raises(ProviderError, match="valid JSON"):
        S3SnapshotProvider(settings, client=FakeS3(body=b"bad-json")).load_administration_snapshot()
    with pytest.raises(ProviderError, match="JSON object"):
        S3SnapshotProvider(settings, client=FakeS3(body=b"[]")).load_administration_snapshot()
    with pytest.raises(ProviderError, match="Failed to read"):
        S3SnapshotProvider(settings, client=FakeS3(error=RuntimeError("no access"))).load_administration_snapshot()


# ---------------------------------------------------------------------------
# Chatbot grounding
# ---------------------------------------------------------------------------

def analyzed_sample():
    import os

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    with open(os.path.join(root, "app", "ai", "admin", "fixtures", "sample_input.json"), "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    analyzer = AdministrationAIAnalyzer(now_dt=FIXED_NOW, settings=Settings.from_env({}))
    return analyzer.analyze(payload).to_dict()


def test_chatbot_validation():
    bot = AdministrationChatbot()
    out = analyzed_sample()
    with pytest.raises(ValidationError):
        bot.answer("", out)
    with pytest.raises(ValidationError):
        bot.answer("   ", out)
    with pytest.raises(ValidationError):
        bot.answer("x" * 1001, out)
    with pytest.raises(ValidationError):
        bot.answer(None, out)


def test_chatbot_grounded_answers_and_intents():
    out = analyzed_sample()
    bot = AdministrationChatbot()

    summary = bot.answer("Give me the situation report", out)
    assert summary["intent"] == "summary"
    assert "Administration situation report" in summary["answer"]

    priority = bot.answer("What are the highest priority incidents?", out)
    assert priority["intent"] == "priority"
    assert "AEGIS-501" in priority["answer"]
    assert "officer" in priority["answer"].lower()

    unassigned = bot.answer("Which departments are recommended for unassigned incidents?", out)
    assert unassigned["intent"] == "recommendations"
    assert "AEGIS-501" in unassigned["answer"]
    assert "no department has been assigned" in unassigned["answer"].lower()

    stale = bot.answer("Which department has not updated?", out)
    assert stale["intent"] == "response_monitoring"
    assert "security" in stale["answer"]

    shortage = bot.answer("What are the resource shortages?", out)
    assert shortage["intent"] == "shortages"
    assert "Medical resource shortages: 1" in shortage["answer"]

    import copy

    out_no_medical = copy.deepcopy(out)
    out_no_medical["department_summaries"]["medical"] = {
        "status": "unavailable",
        "freshness": "unavailable",
        "data_source": "not_provided",
        "summary": None,
    }
    out_no_medical["shortages_overview"]["coverage"]["medical"] = "unavailable"
    unknown_shortage = bot.answer("What are the resource shortages?", out_no_medical)
    assert "unknown" in unknown_shortage["answer"].lower()

    satellite = bot.answer("Show satellite estimates", out)
    assert satellite["intent"] == "satellite"
    assert "estimates only" in satellite["answer"].lower()
    assert "not confirmed ground truth" in satellite["answer"].lower()

    lookup = bot.answer("Tell me about AEGIS-501", out)
    assert lookup["intent"] == "incident_lookup"
    assert "AEGIS-501" in lookup["answer"]
    assert lookup["grounded"] is True

    missing_id = bot.answer("What about AEGIS-999?", out)
    assert missing_id["intent"] == "incident_lookup"
    assert "No incident with ID AEGIS-999" in missing_id["answer"]
    assert missing_id["grounded"] is False

    locations = bot.answer("Which areas are affected?", out)
    assert locations["intent"] == "locations"
    assert "Panchavati" in locations["answer"]

    verification = bot.answer("How many incidents are field verified?", out)
    assert verification["intent"] == "verification"
    assert "field verified: 0" in verification["answer"].lower()

    gaps = bot.answer("What data is stale or missing?", out)
    assert gaps["intent"] == "data_gaps"
    assert "security" in gaps["answer"]

    help_answer = bot.answer("Hello, what can you answer?", out)
    assert help_answer["intent"] == "help"


def test_chatbot_refuses_pii_and_unknown_questions():
    out = analyzed_sample()
    bot = AdministrationChatbot()
    refusal = bot.answer("Give me the victim phone number for AEGIS-501", out)
    assert refusal["intent"] == "privacy_refusal"
    assert "protected" in refusal["answer"].lower()
    assert "9876543210" not in refusal["answer"]

    unknown = bot.answer("What is the budget for office furniture?", out)
    assert unknown["intent"] == "unknown"
    assert unknown["grounded"] is False
    assert "don't have authorised data" in unknown["answer"].lower()


def test_chatbot_no_data_is_explicit():
    analyzer = AdministrationAIAnalyzer(now_dt=FIXED_NOW, settings=Settings.from_env({}))
    out = analyzer.analyze({}).to_dict()
    bot = AdministrationChatbot()
    for question in ("summary", "high priority incidents", "shortages", "department status", "AEGIS-501"):
        result = bot.answer(question, out)
        assert "No operational data" in result["answer"] or "No operational data is currently available" in result["answer"] or "No operational data is available" in result["answer"]
        assert result["data_status"] == "no_data"


def test_chatbot_mentions_mock_warning():
    out = analyzed_sample()
    out["is_mock_ai"] = True
    out["data_source"] = "demo"
    result = AdministrationChatbot().answer("summary", out)
    assert "mock/demo" in result["answer"].lower()
    assert "WARNING" in result["answer"]
