"""Runtime configuration for the Medical AI (read from environment at call time)."""
import os
from dataclasses import dataclass


def _num(name, default, cast=float):
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return cast(raw)
    except ValueError:
        raise RuntimeError(f"{name}={raw!r} is not a valid {cast.__name__}.") from None


@dataclass(frozen=True)
class MedicalAIConfig:
    # --- data windows
    lookback_hours: float
    # --- freshness thresholds (minutes)
    stale_hospital_min: float
    stale_ambulance_min: float
    stale_resource_min: float
    # --- delay thresholds (minutes until a medical action must be RECORDED)
    ack_urgent_min: float
    ack_priority_min: float
    ack_routine_min: float
    transfer_stall_min: float
    unresolved_hours: float
    # --- geography
    grid_deg: float
    duplicate_minutes: float
    duplicate_metres: float
    # --- LLM
    llm_mode: str            # none | bedrock
    bedrock_model_id: str
    bedrock_region: str
    # --- misc
    rules_file: str
    service_token: str       # shared secret for EventBridge/SQS consumers (optional)
    max_requests: int


def get_config() -> MedicalAIConfig:
    here = os.path.dirname(__file__)
    return MedicalAIConfig(
        lookback_hours=_num("MEDICAL_AI_LOOKBACK_HOURS", 168.0),
        stale_hospital_min=_num("MEDICAL_AI_STALE_HOSPITAL_MIN", 180.0),
        stale_ambulance_min=_num("MEDICAL_AI_STALE_AMBULANCE_MIN", 60.0),
        stale_resource_min=_num("MEDICAL_AI_STALE_RESOURCE_MIN", 720.0),
        ack_urgent_min=_num("MEDICAL_AI_ACK_URGENT_MIN", 15.0),
        ack_priority_min=_num("MEDICAL_AI_ACK_PRIORITY_MIN", 30.0),
        ack_routine_min=_num("MEDICAL_AI_ACK_ROUTINE_MIN", 60.0),
        transfer_stall_min=_num("MEDICAL_AI_TRANSFER_STALL_MIN", 45.0),
        unresolved_hours=_num("MEDICAL_AI_UNRESOLVED_HOURS", 24.0),
        grid_deg=_num("MEDICAL_AI_GRID_DEG", 0.02),
        duplicate_minutes=_num("MEDICAL_AI_DUP_MINUTES", 60.0),
        duplicate_metres=_num("MEDICAL_AI_DUP_METRES", 150.0),
        llm_mode=os.getenv("MEDICAL_AI_LLM_MODE", "none").strip().lower(),
        bedrock_model_id=os.getenv("MEDICAL_AI_BEDROCK_MODEL_ID", "").strip(),
        bedrock_region=os.getenv("MEDICAL_AI_BEDROCK_REGION", os.getenv("AWS_REGION", "")).strip(),
        rules_file=os.getenv("MEDICAL_AI_RULES_FILE", os.path.join(here, "rules", "medical_rules.json")),
        service_token=os.getenv("MEDICAL_AI_SERVICE_TOKEN", "").strip(),
        max_requests=_num("MEDICAL_AI_MAX_REQUESTS", 2000, int),
    )
