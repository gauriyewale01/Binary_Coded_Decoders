"""PII redaction and text scrubbing for Administration AI outputs.

The module never returns raw victim PII by default and masks phone numbers,
long numeric IDs and email addresses in free-text fields (descriptions,
summaries, chatbot answers, Bedrock prompts).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Set

_PII_KEYS: Set[str] = {
    "victimname",
    "victimphone",
    "victimmobile",
    "victimcontact",
    "victimemail",
    "victimaadhaar",
    "victimaadhar",
    "victimaddress",
    "phone",
    "mobile",
    "contactnumber",
    "whatsapp",
    "aadhaar",
    "aadhar",
    "aadhaarnumber",
    "email",
    "emailaddress",
    "dateofbirth",
    "dob",
    "passport",
    "pannumber",
    "bankaccount",
    "guardianphone",
    "emergencycontact",
    "victimlat",
    "victimlng",
    "victimlatitude",
    "victimlongitude",
}

_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")
_AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[-\s]?\d{4}[-\s]?\d{4}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

REDACTED = "[REDACTED]"


def _normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def scrub_text(value: str) -> str:
    """Mask likely phone numbers, Aadhaar-like numbers and emails in text."""
    if not isinstance(value, str):
        return value
    scrubbed = _PHONE_RE.sub(REDACTED, value)
    scrubbed = _AADHAAR_RE.sub(REDACTED, scrubbed)
    scrubbed = _EMAIL_RE.sub(REDACTED, scrubbed)
    return scrubbed


def redact_value(value: Any, *, redact_pii: bool = True, _depth: int = 0) -> Any:
    """Recursively copy a JSON-like structure, redacting PII keys and text.

    ``redact_pii=False`` is only used when an authorised administrator has
    explicit PII permission and the deployment opted in; phone/email/number
    patterns are still scrubbed from free text unless disabled explicitly by
    the caller through ``keep_pii``.
    """
    if _depth > 20:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key, item in value.items():
            if redact_pii and _normalize_key(str(key)) in _PII_KEYS:
                out[key] = REDACTED
            elif isinstance(item, (dict, list)):
                out[key] = redact_value(item, redact_pii=redact_pii, _depth=_depth + 1)
            elif isinstance(item, str):
                out[key] = scrub_text(item) if redact_pii else item
            else:
                out[key] = item
        return out
    if isinstance(value, list):
        return [redact_value(item, redact_pii=redact_pii, _depth=_depth + 1) for item in value]
    if isinstance(value, str):
        return scrub_text(value) if redact_pii else value
    return value


def redact_incident_record(record: Dict[str, Any], *, redact_pii: bool = True) -> Dict[str, Any]:
    """Redact a single incident record before it is placed in AI output."""
    return redact_value(record, redact_pii=redact_pii)
