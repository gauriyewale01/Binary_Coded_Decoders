"""Runtime configuration for the AEGIS Food & Resources AI module.

All configuration comes from environment variables (API Gateway / Lambda
environment in AWS). No secrets are stored here and nothing that should be
deploy-time configurable is hardcoded.

Validation is strict and fail-closed: a malformed configuration raises
``ConfigError`` instead of silently falling back to a permissive value.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Tuple


class ConfigError(ValueError):
    """Raised when an environment variable is present but invalid."""


def _csv(value: Optional[str], default: Tuple[str, ...]) -> Tuple[str, ...]:
    if value is None:
        return default
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _bool(value: Optional[str], default: bool, name: str) -> bool:
    if value is None or value == "":
        return default
    lowered = value.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be a boolean (true/false), got {value!r}")


def _int(value: Optional[str], default: int, name: str, minimum: int = 0, maximum: int = 10**9) -> int:
    if value is None or value == "":
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be an integer, got {value!r}") from exc
    if parsed < minimum or parsed > maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {parsed}")
    return parsed


def _float(value: Optional[str], default: float, name: str, minimum: float = 0.0, maximum: float = 1e9) -> float:
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be a number, got {value!r}") from exc
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        raise ConfigError(f"{name} must be a finite number")
    if parsed < minimum or parsed > maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {parsed}")
    return parsed


def _json_dict(value: Optional[str], name: str) -> Dict[str, Any]:
    if value is None or value == "":
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{name} must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ConfigError(f"{name} must be a JSON object")
    return parsed


@dataclass(frozen=True)
class Settings:
    environment: str = "production"
    aws_region: str = "ap-south-1"

    # Bedrock (optional; deterministic fallback is always available)
    use_bedrock: bool = False
    bedrock_model_id: str = "anthropic.claude-3-haiku-20240307-v1:0"
    bedrock_max_tokens: int = 280
    bedrock_temperature: float = 0.1
    bedrock_timeout_seconds: float = 8.0

    # API / HTTP limits
    path_prefix: str = "/api/v1"
    max_body_bytes: int = 1_000_000
    max_question_chars: int = 1000
    cors_allowed_origins: Tuple[str, ...] = ()
    log_level: str = "INFO"

    # Inventory freshness / expiry / delivery monitoring
    stale_inventory_hours: int = 24
    expiry_warning_days: int = 7
    assignment_ack_overdue_hours: int = 2
    delivery_overdue_grace_minutes: int = 0

    # Demand aggregation / duplicate detection / anomaly thresholds
    duplicate_fuzzy_window_minutes: int = 10
    high_demand_absolute_threshold: float = 500.0
    high_demand_multiplier: float = 2.0
    high_demand_min_locations: int = 3

    # Authentication / authorization (claim names configurable because the
    # exact AEGIS Cognito schema was not supplied with the module)
    auth_clock_skew_seconds: int = 60
    cognito_client_id: str = ""
    allowed_roles: Tuple[str, ...] = (
        "admin",
        "administrator",
        "food_resources_head",
        "food_resources_officer",
        "resources_officer",
        "resources_coordinator",
    )
    allowed_departments: Tuple[str, ...] = ("food_resources", "food_and_resources")
    allowed_department_roles: Tuple[str, ...] = (
        "head",
        "department_head",
        "officer",
        "coordinator",
        "manager",
        "food_resources_head",
        "food_resources_officer",
        "resources_officer",
    )
    role_claims: Tuple[str, ...] = ("custom:role", "role", "cognito:groups")
    department_claims: Tuple[str, ...] = ("custom:department", "department")
    department_role_claims: Tuple[str, ...] = (
        "custom:departmentRole",
        "custom:department_role",
        "departmentRole",
        "department_role",
    )
    permission_claims: Tuple[str, ...] = ("custom:permissions", "permissions")
    ai_access_permissions: Tuple[str, ...] = (
        "food_resources_ai:access",
        "food_resources_ai:*",
        "resources_ai:access",
        "resources_ai:*",
    )
    sensitive_roles: Tuple[str, ...] = (
        "admin",
        "administrator",
        "food_resources_head",
        "food_resources_officer",
        "resources_officer",
        "resources_coordinator",
    )
    sensitive_department_roles: Tuple[str, ...] = (
        "head",
        "department_head",
        "officer",
        "coordinator",
        "manager",
        "food_resources_head",
        "food_resources_officer",
        "resources_officer",
    )
    sensitive_permissions: Tuple[str, ...] = (
        "food_resources_ai:inventory",
        "food_resources_ai:distribution",
        "food_resources_ai:sensitive",
        "resources_ai:inventory",
        "resources_ai:distribution",
    )

    # Data provider (no mock fallback; "none" makes summary/chat fail clearly)
    data_provider: str = "none"
    backend_base_url: str = ""
    backend_endpoints: Mapping[str, Any] = field(default_factory=dict)
    backend_service_token: str = ""
    backend_timeout_seconds: float = 5.0
    dynamodb_snapshot_table: str = ""
    dynamodb_snapshot_key_name: str = "id"
    dynamodb_snapshot_key_value: str = "current"
    dynamodb_snapshot_attribute: str = "snapshot"
    s3_snapshot_bucket: str = ""
    s3_snapshot_key: str = ""

    def __post_init__(self) -> None:
        if self.data_provider not in ("none", "http", "dynamodb", "s3"):
            raise ConfigError("AEGIS_DATA_PROVIDER must be one of: none, http, dynamodb, s3")
        prefix = self.path_prefix.strip()
        if not prefix.startswith("/"):
            raise ConfigError("AEGIS_PATH_PREFIX must start with '/'")
        object.__setattr__(self, "path_prefix", prefix.rstrip("/") or "/api/v1")
        if self.high_demand_multiplier <= 0:
            raise ConfigError("AEGIS_FR_HIGH_DEMAND_MULTIPLIER must be > 0")
        if self.high_demand_min_locations < 1:
            raise ConfigError("AEGIS_FR_HIGH_DEMAND_MIN_LOCATIONS must be >= 1")

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "Settings":
        env = os.environ if environ is None else environ
        fields = cls.__dataclass_fields__

        return cls(
            environment=env.get("AEGIS_ENV", "production").strip() or "production",
            aws_region=env.get("AWS_REGION", "ap-south-1").strip() or "ap-south-1",
            use_bedrock=_bool(env.get("AEGIS_USE_BEDROCK"), False, "AEGIS_USE_BEDROCK"),
            bedrock_model_id=(
                env.get("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0").strip()
                or "anthropic.claude-3-haiku-20240307-v1:0"
            ),
            bedrock_max_tokens=_int(env.get("AEGIS_BEDROCK_MAX_TOKENS"), 280, "AEGIS_BEDROCK_MAX_TOKENS", 1, 4096),
            bedrock_temperature=_float(env.get("AEGIS_BEDROCK_TEMPERATURE"), 0.1, "AEGIS_BEDROCK_TEMPERATURE", 0.0, 1.0),
            bedrock_timeout_seconds=_float(env.get("AEGIS_BEDROCK_TIMEOUT_SECONDS"), 8.0, "AEGIS_BEDROCK_TIMEOUT_SECONDS", 0.5, 60.0),
            path_prefix=env.get("AEGIS_PATH_PREFIX", "/api/v1").strip() or "/api/v1",
            max_body_bytes=_int(env.get("AEGIS_MAX_BODY_BYTES"), 1_000_000, "AEGIS_MAX_BODY_BYTES", 1, 10_000_000),
            max_question_chars=_int(env.get("AEGIS_FR_MAX_QUESTION_CHARS"), 1000, "AEGIS_FR_MAX_QUESTION_CHARS", 10, 10_000),
            cors_allowed_origins=_csv(env.get("AEGIS_CORS_ALLOWED_ORIGINS"), ()),
            log_level=env.get("AEGIS_LOG_LEVEL", "INFO").strip().upper() or "INFO",
            stale_inventory_hours=_int(env.get("AEGIS_FR_STALE_INVENTORY_HOURS"), 24, "AEGIS_FR_STALE_INVENTORY_HOURS", 1, 24 * 365),
            expiry_warning_days=_int(env.get("AEGIS_FR_EXPIRY_WARNING_DAYS"), 7, "AEGIS_FR_EXPIRY_WARNING_DAYS", 0, 3650),
            assignment_ack_overdue_hours=_int(env.get("AEGIS_FR_ASSIGNMENT_ACK_OVERDUE_HOURS"), 2, "AEGIS_FR_ASSIGNMENT_ACK_OVERDUE_HOURS", 0, 100_000),
            delivery_overdue_grace_minutes=_int(env.get("AEGIS_FR_DELIVERY_GRACE_MINUTES"), 0, "AEGIS_FR_DELIVERY_GRACE_MINUTES", 0, 100_000),
            duplicate_fuzzy_window_minutes=_int(env.get("AEGIS_FR_DUPLICATE_WINDOW_MINUTES"), 10, "AEGIS_FR_DUPLICATE_WINDOW_MINUTES", 0, 100_000),
            high_demand_absolute_threshold=_float(env.get("AEGIS_FR_HIGH_DEMAND_ABSOLUTE_THRESHOLD"), 500.0, "AEGIS_FR_HIGH_DEMAND_ABSOLUTE_THRESHOLD", 0.0, 1e9),
            high_demand_multiplier=_float(env.get("AEGIS_FR_HIGH_DEMAND_MULTIPLIER"), 2.0, "AEGIS_FR_HIGH_DEMAND_MULTIPLIER", 0.01, 1000.0),
            high_demand_min_locations=_int(env.get("AEGIS_FR_HIGH_DEMAND_MIN_LOCATIONS"), 3, "AEGIS_FR_HIGH_DEMAND_MIN_LOCATIONS", 1, 100_000),
            auth_clock_skew_seconds=_int(env.get("AEGIS_AUTH_CLOCK_SKEW_SECONDS"), 60, "AEGIS_AUTH_CLOCK_SKEW_SECONDS", 0, 3600),
            cognito_client_id=env.get("AEGIS_COGNITO_CLIENT_ID", "").strip(),
            allowed_roles=_csv(env.get("AEGIS_FR_ALLOWED_ROLES"), fields["allowed_roles"].default),
            allowed_departments=_csv(env.get("AEGIS_FR_ALLOWED_DEPARTMENTS"), fields["allowed_departments"].default),
            allowed_department_roles=_csv(env.get("AEGIS_FR_ALLOWED_DEPARTMENT_ROLES"), fields["allowed_department_roles"].default),
            role_claims=_csv(env.get("AEGIS_ROLE_CLAIMS"), fields["role_claims"].default),
            department_claims=_csv(env.get("AEGIS_DEPARTMENT_CLAIMS"), fields["department_claims"].default),
            department_role_claims=_csv(env.get("AEGIS_DEPARTMENT_ROLE_CLAIMS"), fields["department_role_claims"].default),
            permission_claims=_csv(env.get("AEGIS_PERMISSION_CLAIMS"), fields["permission_claims"].default),
            ai_access_permissions=_csv(env.get("AEGIS_FR_AI_ACCESS_PERMISSIONS"), fields["ai_access_permissions"].default),
            sensitive_roles=_csv(env.get("AEGIS_FR_SENSITIVE_ROLES"), fields["sensitive_roles"].default),
            sensitive_department_roles=_csv(env.get("AEGIS_FR_SENSITIVE_DEPARTMENT_ROLES"), fields["sensitive_department_roles"].default),
            sensitive_permissions=_csv(env.get("AEGIS_FR_SENSITIVE_PERMISSIONS"), fields["sensitive_permissions"].default),
            data_provider=env.get("AEGIS_DATA_PROVIDER", "none").strip().lower() or "none",
            backend_base_url=env.get("AEGIS_BACKEND_BASE_URL", "").strip(),
            backend_endpoints=_json_dict(env.get("AEGIS_BACKEND_ENDPOINTS"), "AEGIS_BACKEND_ENDPOINTS"),
            backend_service_token=env.get("AEGIS_BACKEND_SERVICE_TOKEN", "").strip(),
            backend_timeout_seconds=_float(env.get("AEGIS_BACKEND_TIMEOUT_SECONDS"), 5.0, "AEGIS_BACKEND_TIMEOUT_SECONDS", 0.2, 60.0),
            dynamodb_snapshot_table=env.get("AEGIS_DYNAMODB_SNAPSHOT_TABLE", "").strip(),
            dynamodb_snapshot_key_name=env.get("AEGIS_DYNAMODB_SNAPSHOT_KEY_NAME", "id").strip() or "id",
            dynamodb_snapshot_key_value=env.get("AEGIS_DYNAMODB_SNAPSHOT_KEY_VALUE", "current").strip() or "current",
            dynamodb_snapshot_attribute=env.get("AEGIS_DYNAMODB_SNAPSHOT_ATTRIBUTE", "snapshot").strip() or "snapshot",
            s3_snapshot_bucket=env.get("AEGIS_S3_SNAPSHOT_BUCKET", "").strip(),
            s3_snapshot_key=env.get("AEGIS_S3_SNAPSHOT_KEY", "").strip(),
        )
