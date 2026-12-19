"""Response contracts for the AEGIS Food & Resources AI module.

The original Gemini-generated contract fields are preserved so existing
clients do not break; new fields are additive (schema 2.0).

Verification basis terms used throughout the response:

- ``reported``: supplied by victim/citizen reports, departments or resource
  organisations; not independently confirmed.
- ``verified``: explicitly marked confirmed/field-verified in the source data.
- ``estimated``: approximate quantity from text ("about 10") or derived.

Inventory stock is never assumed physically available unless the source
marks it verified; every item carries an ``availability_status``.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

# "water" means drinking/potable water. Water-rescue needs are NOT supply
# categories; they are reported separately in ``water_rescue_indicators``.
RESOURCE_CATEGORIES = ("food", "water", "clothing", "blankets", "medicines", "other")

CATEGORY_ALIASES = {
    "drinking_water": "water",
    "drinking water": "water",
    "drinking-water": "water",
    "potable_water": "water",
    "potable water": "water",
    "water_rescue": None,
    "water rescue": None,
    "water-rescue": None,
    "foods": "food",
    "meals": "food",
    "ration": "food",
    "medicine": "medicines",
    "medical": "medicines",
    "medical supplies": "medicines",
    "medication": "medicines",
    "medications": "medicines",
    "blanket": "blankets",
    "clothes": "clothing",
    "cloths": "clothing",
    "essentials": "other",
    "other essentials": "other",
}

# Actual AEGIS delivery pipeline stages stated in the task brief.
DELIVERY_STAGES = (
    "requested",
    "approved",
    "assigned",
    "dispatched",
    "delivered",
    "partially_delivered",
)

# Condition values that are not pipeline stages; kept as flags.
DELIVERY_CONDITIONS = ("delayed", "blocked", "cancelled", "incomplete")

DELIVERY_STATUS_ALIASES = {
    "requested": "requested",
    "pending": "requested",
    "new": "requested",
    "raised": "requested",
    "approved": "approved",
    "preparing": "approved",
    "ready for dispatch": "approved",
    "ready_for_dispatch": "approved",
    "ready": "approved",
    "assigned": "assigned",
    "dispatched": "dispatched",
    "in transit": "dispatched",
    "in_transit": "dispatched",
    "out for delivery": "dispatched",
    "delivered": "delivered",
    "completed": "delivered",
    "partially delivered": "partially_delivered",
    "partially_delivered": "partially_delivered",
    "partial": "partially_delivered",
    "partial delivery": "partially_delivered",
    # condition values -> stage unknown, flag set separately
    "delayed": None,
    "late": None,
    "blocked": None,
    "on hold": None,
    "on_hold": None,
    "cancelled": None,
    "canceled": None,
    "incomplete": None,
}

VERIFICATION_LEVELS = ("reported", "verified", "estimated")

SCHEMA_VERSION = "2.0"

DISCLAIMER = (
    "AI decision support only. Authorised Food & Resources officers retain all "
    "control: nothing in this output approves, dispatches, allocates or updates "
    "stock or delivery records. Reported stock is not confirmed physically "
    "available, and every suggested allocation requires officer approval."
)

DATA_STATUSES = ("ok", "partial", "no_data")


@dataclass
class AnalysisOutput:
    # Original contract fields (preserved)
    generated_at: str
    stale_inventory_hours_threshold: int
    expiry_warning_days: int
    total_reported_demand: Dict[str, float]
    resource_demand_summary: List[Dict[str, Any]]
    location_demand_summary: List[Dict[str, Any]]
    available_inventory: List[Dict[str, Any]]
    shortages_and_surplus: List[Dict[str, Any]]
    high_priority_unmet: List[Dict[str, Any]]
    suggested_allocations: List[Dict[str, Any]]
    pending_distribution_requests: List[Dict[str, Any]]
    dispatch_vs_delivery_status: Dict[str, int]
    delayed_or_incomplete_deliveries: List[Dict[str, Any]]
    expiry_warnings: List[Dict[str, Any]]
    stale_inventory_warnings: List[Dict[str, Any]]
    cross_department_requirements: List[Dict[str, Any]]
    situation_report: str
    is_mock_ai: bool = False
    disclaimer: str = DISCLAIMER

    # Additive schema 2.0 fields
    schema_version: str = SCHEMA_VERSION
    data_status: str = "ok"
    data_source: str = "supplied_payload"
    sitrep_source: str = "deterministic"
    sensitivity_redacted: bool = False
    total_reported_demand_by_basis: Dict[str, Dict[str, float]] = field(default_factory=dict)
    incident_demand_summary: List[Dict[str, Any]] = field(default_factory=list)
    requirement_extractions: List[Dict[str, Any]] = field(default_factory=list)
    unquantified_requirements: List[Dict[str, Any]] = field(default_factory=list)
    negated_mentions: List[Dict[str, Any]] = field(default_factory=list)
    water_rescue_indicators: List[Dict[str, Any]] = field(default_factory=list)
    duplicate_requests: List[Dict[str, Any]] = field(default_factory=list)
    suspected_duplicate_requests: List[Dict[str, Any]] = field(default_factory=list)
    duplicate_victim_reports: List[Dict[str, Any]] = field(default_factory=list)
    input_issues: List[Dict[str, Any]] = field(default_factory=list)
    data_gaps: List[Dict[str, Any]] = field(default_factory=list)
    ignored_input_fields: List[str] = field(default_factory=list)
    high_demand_location_flags: List[Dict[str, Any]] = field(default_factory=list)
    unavailable_inventory_items: List[Dict[str, Any]] = field(default_factory=list)
    inventory_verification_summary: Dict[str, Any] = field(default_factory=dict)
    organisation_summary: List[Dict[str, Any]] = field(default_factory=list)
    supply_gaps_and_dependencies: Dict[str, Any] = field(default_factory=dict)
    outstanding_requirements: Dict[str, Any] = field(default_factory=dict)
    unacknowledged_assignments: List[Dict[str, Any]] = field(default_factory=list)
    delivery_status_summary: Dict[str, Any] = field(default_factory=dict)
    cancelled_deliveries: List[Dict[str, Any]] = field(default_factory=list)
    processing_summary: Dict[str, Any] = field(default_factory=dict)
    mock_data_warning: str = ""
    sitrep_fallback_reason: str = ""
    situation_report_facts: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
