"""Runtime configuration for the AEGIS Administration AI module.

All configuration comes from environment variables (API Gateway / Lambda
environment in AWS). No secrets are stored here and nothing is hardcoded
that should be deploy-time configurable.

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


DEFAULT_PRIORITY_WEIGHTS: Dict[str, int] = {
    "trapped_persons": 35,
    "immediate_danger": 30,
    "injuries": 20,
    "vulnerable_persons": 15,
    "urgent_language": 10,
    "recent_report": 8,
    "reported_severity_critical": 55,
    "reported_severity_high": 30,
    "reported_severity_medium": 12,
    "high_risk_hazard": 10,
    "corroborating_sources": 6,
}


def _csv(value: Optional[str], default: Tuple[str, ...]) -> Tuple[str, ...]:
    if value is None:
        return default
    items = tuple(part.strip() for part in value.split(",") if part.strip())
    return items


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
    bedrock_max_tokens: int = 320
    bedrock_temperature: float = 0.1
    bedrock_timeout_seconds: float = 8.0

    # API / HTTP limits
    path_prefix: str = "/api/v1"
    max_body_bytes: int = 1_000_000
    cors_allowed_origins: Tuple[str, ...] = ()
    log_level: str = "INFO"

    # Freshness / monitoring thresholds
    stale_after_minutes: int = 120
    task_delay_after_minutes: int = 60
    grouping_window_minutes: int = 360
    duplicate_similarity_threshold: float = 0.55
    recent_report_minutes: int = 60

    # Privacy
    expose_victim_pii: bool = False
    pii_permissions: Tuple[str, ...] = ("admin_ai:pii",)

    # Authentication / authorization (claim names configurable because the
    # exact AEGIS Cognito schema was not supplied with the module)
    auth_clock_skew_seconds: int = 60
    cognito_client_id: str = ""
    allowed_admin_roles: Tuple[str, ...] = (
        "admin",
        "administrator",
        "admin_head",
        "district_collector",
        "incident_commander",
    )
    allowed_admin_departments: Tuple[str, ...] = ("administration", "admin")
    allowed_admin_department_roles: Tuple[str, ...] = (
        "admin",
        "administrator",
        "admin_head",
        "district_collector",
        "incident_commander",
        "admin_officer",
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
    ai_access_permissions: Tuple[str, ...] = ("admin_ai:access", "admin_ai:*")

    # Priority scoring (configurable criteria)
    priority_weights: Mapping[str, int] = field(default_factory=lambda: dict(DEFAULT_PRIORITY_WEIGHTS))
    priority_critical_threshold: int = 80
    priority_high_threshold: int = 55
    priority_medium_threshold: int = 25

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
        weights = dict(DEFAULT_PRIORITY_WEIGHTS)
        for key, value in dict(self.priority_weights).items():
            if key not in weights:
                raise ConfigError(f"Unknown priority weight key: {key}")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise ConfigError(f"Priority weight {key} must be a non-negative number")
            weights[key] = int(value)
        object.__setattr__(self, "priority_weights", weights)
        if not (
            self.priority_critical_threshold
            >= self.priority_high_threshold
            >= self.priority_medium_threshold
            >= 0
        ):
            raise ConfigError(
                "Priority thresholds must satisfy critical >= high >= medium >= 0"
            )
        if self.data_provider not in ("none", "http", "dynamodb", "s3"):
            raise ConfigError("AEGIS_DATA_PROVIDER must be one of: none, http, dynamodb, s3")
        prefix = self.path_prefix.strip()
        if not prefix.startswith("/"):
            raise ConfigError("AEGIS_PATH_PREFIX must start with '/'")
        object.__setattr__(self, "path_prefix", prefix.rstrip("/") or "/api/v1")

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "Settings":
        env = os.environ if environ is None else environ

        weights = dict(DEFAULT_PRIORITY_WEIGHTS)
        weights.update(_json_dict(env.get("AEGIS_PRIORITY_WEIGHTS"), "AEGIS_PRIORITY_WEIGHTS"))

        return cls(
            environment=env.get("AEGIS_ENV", "production").strip() or "production",
            aws_region=env.get("AWS_REGION", "ap-south-1").strip() or "ap-south-1",
            use_bedrock=_bool(env.get("AEGIS_USE_BEDROCK"), False, "AEGIS_USE_BEDROCK"),
            bedrock_model_id=(
                env.get("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0").strip()
                or "anthropic.claude-3-haiku-20240307-v1:0"
            ),
            bedrock_max_tokens=_int(env.get("AEGIS_BEDROCK_MAX_TOKENS"), 320, "AEGIS_BEDROCK_MAX_TOKENS", 1, 4096),
            bedrock_temperature=_float(env.get("AEGIS_BEDROCK_TEMPERATURE"), 0.1, "AEGIS_BEDROCK_TEMPERATURE", 0.0, 1.0),
            bedrock_timeout_seconds=_float(env.get("AEGIS_BEDROCK_TIMEOUT_SECONDS"), 8.0, "AEGIS_BEDROCK_TIMEOUT_SECONDS", 0.5, 60.0),
            path_prefix=env.get("AEGIS_PATH_PREFIX", "/api/v1").strip() or "/api/v1",
            max_body_bytes=_int(env.get("AEGIS_MAX_BODY_BYTES"), 1_000_000, "AEGIS_MAX_BODY_BYTES", 1, 10_000_000),
            cors_allowed_origins=_csv(env.get("AEGIS_CORS_ALLOWED_ORIGINS"), ()),
            log_level=env.get("AEGIS_LOG_LEVEL", "INFO").strip().upper() or "INFO",
            stale_after_minutes=_int(env.get("AEGIS_STALE_AFTER_MINUTES"), 120, "AEGIS_STALE_AFTER_MINUTES", 1, 100_000),
            task_delay_after_minutes=_int(env.get("AEGIS_TASK_DELAY_AFTER_MINUTES"), 60, "AEGIS_TASK_DELAY_AFTER_MINUTES", 1, 100_000),
            grouping_window_minutes=_int(env.get("AEGIS_GROUPING_WINDOW_MINUTES"), 360, "AEGIS_GROUPING_WINDOW_MINUTES", 1, 100_000),
            duplicate_similarity_threshold=_float(env.get("AEGIS_DUPLICATE_SIMILARITY_THRESHOLD"), 0.55, "AEGIS_DUPLICATE_SIMILARITY_THRESHOLD", 0.0, 1.0),
            recent_report_minutes=_int(env.get("AEGIS_RECENT_REPORT_MINUTES"), 60, "AEGIS_RECENT_REPORT_MINUTES", 1, 100_000),
            expose_victim_pii=_bool(env.get("AEGIS_EXPOSE_VICTIM_PII"), False, "AEGIS_EXPOSE_VICTIM_PII"),
            pii_permissions=_csv(env.get("AEGIS_PII_PERMISSIONS"), ("admin_ai:pii",)),
            auth_clock_skew_seconds=_int(env.get("AEGIS_AUTH_CLOCK_SKEW_SECONDS"), 60, "AEGIS_AUTH_CLOCK_SKEW_SECONDS", 0, 3600),
            cognito_client_id=env.get("AEGIS_COGNITO_CLIENT_ID", "").strip(),
            allowed_admin_roles=_csv(env.get("AEGIS_ADMIN_ROLES"), cls.__dataclass_fields__["allowed_admin_roles"].default),
            allowed_admin_departments=_csv(env.get("AEGIS_ADMIN_DEPARTMENTS"), cls.__dataclass_fields__["allowed_admin_departments"].default),
            allowed_admin_department_roles=_csv(env.get("AEGIS_ADMIN_DEPARTMENT_ROLES"), cls.__dataclass_fields__["allowed_admin_department_roles"].default),
            role_claims=_csv(env.get("AEGIS_ROLE_CLAIMS"), cls.__dataclass_fields__["role_claims"].default),
            department_claims=_csv(env.get("AEGIS_DEPARTMENT_CLAIMS"), cls.__dataclass_fields__["department_claims"].default),
            department_role_claims=_csv(env.get("AEGIS_DEPARTMENT_ROLE_CLAIMS"), cls.__dataclass_fields__["department_role_claims"].default),
            permission_claims=_csv(env.get("AEGIS_PERMISSION_CLAIMS"), cls.__dataclass_fields__["permission_claims"].default),
            ai_access_permissions=_csv(env.get("AEGIS_AI_ACCESS_PERMISSIONS"), cls.__dataclass_fields__["ai_access_permissions"].default),
            priority_weights=weights,
            priority_critical_threshold=_int(env.get("AEGIS_PRIORITY_CRITICAL_THRESHOLD"), 80, "AEGIS_PRIORITY_CRITICAL_THRESHOLD", 0, 100),
            priority_high_threshold=_int(env.get("AEGIS_PRIORITY_HIGH_THRESHOLD"), 55, "AEGIS_PRIORITY_HIGH_THRESHOLD", 0, 100),
            priority_medium_threshold=_int(env.get("AEGIS_PRIORITY_MEDIUM_THRESHOLD"), 25, "AEGIS_PRIORITY_MEDIUM_THRESHOLD", 0, 100),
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
