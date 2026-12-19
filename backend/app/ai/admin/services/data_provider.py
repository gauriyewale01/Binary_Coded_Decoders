"""Authorized data-source adapters for AEGIS Administration AI.

The actual AEGIS backend source and endpoint contracts were not included
with the module, so this module never hardcodes or invents backend routes.
Adapters read only operator-configured endpoints / table names from
environment variables. If no source is configured, the API fails clearly
with 503 DATA_SOURCE_NOT_CONFIGURED instead of returning mock or empty data
as a successful response.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from app.ai.admin.config import Settings
from app.ai.admin.exceptions import ProviderError, ProviderNotConfiguredError

logger = logging.getLogger("aegis.admin_ai.provider")

ALLOWED_DATASET_KEYS = {
    "incidents",
    "sos_reports",
    "department_ai_outputs",
    "admin_records",
    "satellite_intelligence",
    "tasks",
}


def _extract_path(payload: Any, dotted: Optional[str]) -> Any:
    if not dotted:
        return payload
    current = payload
    for part in dotted.split("."):
        if not part:
            continue
        if isinstance(current, dict):
            if part not in current:
                raise ProviderError(f"Configured json_path segment '{part}' not found in backend response")
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            if index >= len(current):
                raise ProviderError("Configured json_path index out of range in backend response")
            current = current[index]
        else:
            raise ProviderError("Configured json_path does not match backend response shape")
    return current


class AdminDataProvider:
    """Protocol-like base class."""

    def load_administration_snapshot(self) -> Dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError


class AegisHttpProvider(AdminDataProvider):
    """Reads an operational snapshot from configured AEGIS backend HTTP endpoints.

    ``AEGIS_BACKEND_ENDPOINTS`` maps dataset names (incidents, sos_reports,
    department_ai_outputs, admin_records, satellite_intelligence, tasks) to
    endpoint definitions taken from the real AEGIS backend (never invented):
    a path string relative to ``AEGIS_BACKEND_BASE_URL`` or an object
    ``{"path": "...", "json_path": "data.items"}`` for wrapped responses.
    """

    def __init__(self, settings: Settings, opener: Any = None):
        self.settings = settings
        self._opener = opener or urllib.request.urlopen
        if not settings.backend_base_url:
            raise ProviderNotConfiguredError(
                "AEGIS_BACKEND_BASE_URL is not configured; cannot load authorized AEGIS backend data"
            )
        if not settings.backend_endpoints:
            raise ProviderNotConfiguredError(
                "AEGIS_BACKEND_ENDPOINTS is not configured; no backend endpoints were assumed or invented"
            )
        for key in settings.backend_endpoints:
            if key not in ALLOWED_DATASET_KEYS:
                raise ProviderNotConfiguredError(
                    f"AEGIS_BACKEND_ENDPOINTS contains unsupported dataset key '{key}'"
                )

    def _build_url(self, path: str) -> str:
        if not isinstance(path, str) or not path.strip():
            raise ProviderNotConfiguredError("Configured backend endpoint path is empty")
        if "://" in path:
            raise ProviderNotConfiguredError("Backend endpoint path must be relative to AEGIS_BACKEND_BASE_URL")
        return self.settings.backend_base_url.rstrip("/") + "/" + path.lstrip("/")

    def _get_json(self, url: str) -> Any:
        headers = {"Accept": "application/json"}
        if self.settings.backend_service_token:
            headers["Authorization"] = f"Bearer {self.settings.backend_service_token}"
        request = urllib.request.Request(url, method="GET", headers=headers)
        try:
            with self._opener(request, timeout=self.settings.backend_timeout_seconds) as response:
                status = getattr(response, "status", 200)
                raw = response.read()
        except urllib.error.HTTPError as exc:
            logger.warning("AEGIS backend endpoint returned HTTP %s", exc.code)
            raise ProviderError(f"AEGIS backend returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            logger.warning("AEGIS backend endpoint unreachable: %s", type(exc.reason).__name__)
            raise ProviderError("AEGIS backend is unreachable or timed out") from exc
        except TimeoutError as exc:
            raise ProviderError("AEGIS backend request timed out") from exc
        except OSError as exc:
            logger.warning("AEGIS backend I/O error: %s", type(exc).__name__)
            raise ProviderError("AEGIS backend I/O error") from exc
        if status and status >= 400:
            raise ProviderError(f"AEGIS backend returned HTTP {status}")
        try:
            return json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProviderError("AEGIS backend returned invalid JSON") from exc

    def load_administration_snapshot(self) -> Dict[str, Any]:
        snapshot: Dict[str, Any] = {}
        for key, definition in self.settings.backend_endpoints.items():
            if isinstance(definition, str):
                path = definition
                json_path = None
            elif isinstance(definition, dict):
                path = definition.get("path")
                json_path = definition.get("json_path")
                method = definition.get("method", "GET")
                if str(method).upper() != "GET":
                    raise ProviderNotConfiguredError(
                        f"Configured method for '{key}' is not supported by the read-only HTTP adapter"
                    )
            else:
                raise ProviderNotConfiguredError(f"Invalid endpoint definition for dataset '{key}'")
            url = self._build_url(path)  # type: ignore[arg-type]
            payload = self._get_json(url)
            extracted = _extract_path(payload, json_path if isinstance(json_path, str) else None)
            expected_type = list if key in (
                "incidents",
                "sos_reports",
                "satellite_intelligence",
                "tasks",
            ) else dict
            if not isinstance(extracted, expected_type):
                raise ProviderError(
                    f"AEGIS backend response for '{key}' has unexpected type; expected {expected_type.__name__}"
                )
            snapshot[key] = extracted
        snapshot["metadata"] = {"source": "aegis_backend_http", "is_mock": False}
        return snapshot


def _deserialize_attribute(attribute: Any) -> Any:
    if not isinstance(attribute, dict) or len(attribute) != 1:
        raise ProviderError("DynamoDB snapshot attribute has an unsupported shape")
    (kind, value), = attribute.items()
    if kind == "S":
        return value
    if kind == "N":
        try:
            number = float(value)
            return int(number) if number.is_integer() else number
        except (TypeError, ValueError) as exc:
            raise ProviderError("DynamoDB numeric attribute is invalid") from exc
    if kind == "BOOL":
        return bool(value)
    if kind == "NULL":
        return None
    if kind == "L":
        return [_deserialize_attribute(item) for item in value]
    if kind == "M":
        return {key: _deserialize_attribute(item) for key, item in value.items()}
    raise ProviderError(f"Unsupported DynamoDB attribute type: {kind}")


class DynamoDbSnapshotProvider(AdminDataProvider):
    """Reads a pre-aggregated snapshot item from an existing DynamoDB table.

    This is a clearly defined adapter for teams whose AEGIS backend already
    stores an aggregated Administration snapshot in DynamoDB. It does not
    assume per-entity table schemas; if the existing tables differ, implement
    the read in the backend or configure an HTTP adapter endpoint instead.
    """

    def __init__(self, settings: Settings, client: Any = None):
        self.settings = settings
        self._client = client
        if not settings.dynamodb_snapshot_table:
            raise ProviderNotConfiguredError(
                "AEGIS_DYNAMODB_SNAPSHOT_TABLE is not configured; cannot load authorized AEGIS snapshot data"
            )

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("dynamodb", region_name=self.settings.aws_region)
        return self._client

    def load_administration_snapshot(self) -> Dict[str, Any]:
        client = self._get_client()
        try:
            response = client.get_item(
                TableName=self.settings.dynamodb_snapshot_table,
                Key={
                    self.settings.dynamodb_snapshot_key_name: {
                        "S": self.settings.dynamodb_snapshot_key_value
                    }
                },
            )
        except Exception as exc:  # noqa: BLE001 - converted to domain error
            logger.warning("DynamoDB snapshot read failed: %s", type(exc).__name__)
            raise ProviderError("Failed to read AEGIS snapshot from DynamoDB") from exc
        item = response.get("Item") if isinstance(response, dict) else None
        if not isinstance(item, dict) or not item:
            raise ProviderError("AEGIS snapshot item not found in DynamoDB")
        attribute = item.get(self.settings.dynamodb_snapshot_attribute)
        if attribute is None:
            raise ProviderError("DynamoDB snapshot item is missing the configured snapshot attribute")
        decoded = _deserialize_attribute(attribute)
        if isinstance(decoded, str):
            try:
                decoded = json.loads(decoded)
            except json.JSONDecodeError as exc:
                raise ProviderError("DynamoDB snapshot attribute is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ProviderError("DynamoDB snapshot payload must be a JSON object")
        snapshot = dict(decoded)
        snapshot["metadata"] = {"source": "aegis_dynamodb_snapshot", "is_mock": False}
        return snapshot


class S3SnapshotProvider(AdminDataProvider):
    """Reads a pre-aggregated snapshot JSON report object from an existing S3 bucket.

    Read-only adapter for deployments where reports/snapshots are stored in S3.
    Requires ``AEGIS_S3_SNAPSHOT_BUCKET`` and ``AEGIS_S3_SNAPSHOT_KEY``.
    """

    def __init__(self, settings: Settings, client: Any = None):
        self.settings = settings
        self._client = client
        if not settings.s3_snapshot_bucket or not settings.s3_snapshot_key:
            raise ProviderNotConfiguredError(
                "AEGIS_S3_SNAPSHOT_BUCKET and AEGIS_S3_SNAPSHOT_KEY are required for the S3 snapshot provider"
            )

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("s3", region_name=self.settings.aws_region)
        return self._client

    def load_administration_snapshot(self) -> Dict[str, Any]:
        client = self._get_client()
        try:
            response = client.get_object(
                Bucket=self.settings.s3_snapshot_bucket,
                Key=self.settings.s3_snapshot_key,
            )
            body = response["Body"].read()
        except Exception as exc:  # noqa: BLE001 - converted to domain error
            logger.warning("S3 snapshot read failed: %s", type(exc).__name__)
            raise ProviderError("Failed to read AEGIS snapshot from S3") from exc
        try:
            text = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
            decoded = json.loads(text)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProviderError("S3 snapshot object is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ProviderError("S3 snapshot payload must be a JSON object")
        snapshot = dict(decoded)
        snapshot["metadata"] = {"source": "aegis_s3_snapshot", "is_mock": False}
        return snapshot


def build_provider(settings: Settings) -> AdminDataProvider:
    if settings.data_provider == "none":
        raise ProviderNotConfiguredError(
            "No authorized AEGIS data source is configured (AEGIS_DATA_PROVIDER=none). "
            "The Administration AI module does not fall back to mock or empty sample data."
        )
    if settings.data_provider == "http":
        return AegisHttpProvider(settings)
    if settings.data_provider == "dynamodb":
        return DynamoDbSnapshotProvider(settings)
    if settings.data_provider == "s3":
        return S3SnapshotProvider(settings)
    raise ProviderNotConfiguredError(f"Unsupported data provider: {settings.data_provider}")
