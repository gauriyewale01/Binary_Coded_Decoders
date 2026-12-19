"""Grounded deterministic chatbot for AEGIS Food & Resources AI.

Answers authorised officers' questions using ONLY the structured analysis
produced from actual AEGIS data (never fabricated stock, deliveries or
actions). Every answer reports its grounding basis and distinguishes
reported, verified and estimated information. The chatbot is read-only and
never approves, allocates or dispatches anything.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.food.exceptions import ValidationError
from app.ai.food.models.contracts import DISCLAIMER, RESOURCE_CATEGORIES

_CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "water": ("drinking water", "potable water", "water bottles", "water"),
    "food": ("food", "meal", "meals", "ration", "rations", "rice", "grain", "biscuit"),
    "medicines": ("medicine", "medicines", "medication", "tablet", "tablets", "ors", "first aid", "medical supplies"),
    "clothing": ("clothing", "clothes", "garments", "shirts", "saree"),
    "blankets": ("blanket", "blankets", "quilt", "quilts", "bedsheet"),
    "other": ("other essentials", "hygiene", "tarpaulin", "tent", "torch", "utensil", "utensils", "sanitary"),
}

_HELP_INTENT_RE = re.compile(
    r"\b(help|what can you (?:answer|do|tell)|how can you help|capabilities|what questions|who are you|hello|hi)\b",
    re.IGNORECASE,
)
_RESCUE_RE = re.compile(r"\b(water\s+rescue|rescue|trapped|stranded|marooned|evacuat\w*|drowning|boat)\b", re.IGNORECASE)


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        rounded = round(float(value), 2)
        if rounded == int(rounded):
            return str(int(rounded))
        return f"{rounded:.2f}".rstrip("0").rstrip(".")
    return str(value)


def _fmt_map(data: Optional[Dict[str, Any]]) -> str:
    if not data:
        return "none"
    return ", ".join(f"{_fmt(k)}={_fmt(v)}" for k, v in sorted(data.items()))


class FoodResourcesChatbot:
    def validate_question(self, question: Any, max_chars: int = 1000) -> str:
        if not isinstance(question, str) or not question.strip():
            raise ValidationError(
                "Field 'question' is required and must be a non-empty string",
                details=[{"field": "question", "issue": "must be a non-empty string"}],
            )
        cleaned = " ".join(question.split())
        if len(cleaned) > max_chars:
            raise ValidationError(
                f"Field 'question' must be at most {max_chars} characters",
                details=[{"field": "question", "issue": f"exceeds {max_chars} characters"}],
            )
        return cleaned

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _summary_for_category(analysis: Dict[str, Any], category: str) -> Optional[Dict[str, Any]]:
        for row in analysis.get("resource_demand_summary", []) or []:
            if row.get("category") == category:
                return row
        return None

    @staticmethod
    def _detect_category(question_lower: str) -> Optional[str]:
        for category, keywords in _CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", question_lower):
                    return category
        return None

    @staticmethod
    def _detect_location(question_lower: str, analysis: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        best: Optional[Tuple[int, Dict[str, Any]]] = None
        for loc in analysis.get("location_demand_summary", []) or []:
            name = str(loc.get("location") or "").strip()
            if not name or name.lower() == "unspecified location":
                continue
            candidates = [name]
            short = name.split(",")[0].strip()
            if len(short) >= 5 and short.lower() != name.lower():
                candidates.append(short)
            for cand in candidates:
                if re.search(rf"\b{re.escape(cand.lower())}\b", question_lower):
                    if best is None or len(cand) > best[0]:
                        best = (len(cand), loc)
                    break
        return best[1] if best else None

    def _base(
        self,
        answer: str,
        intent: str,
        analysis: Dict[str, Any],
        *,
        grounded: bool = True,
        sources: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        result = {
            "answer": answer.strip(),
            "intent": intent,
            "grounded": grounded,
            "data_status": analysis.get("data_status", "unknown"),
            "generated_at": analysis.get("generated_at"),
            "is_mock_ai": bool(analysis.get("is_mock_ai", False)),
            "sources": sources or [],
            "disclaimer": DISCLAIMER,
        }
        if analysis.get("is_mock_ai"):
            result["warning"] = analysis.get("mock_data_warning") or "Input was marked as mock/sample data; not live."
        if analysis.get("sensitivity_redacted"):
            result["sensitivity_redacted"] = True
        return result

    # ---------------------------------------------------------------- answer
    def answer(self, question: Any, analysis: Any, *, max_chars: int = 1000) -> Dict[str, Any]:
        cleaned = self.validate_question(question, max_chars=max_chars)
        if not isinstance(analysis, dict):
            raise ValidationError("Analysis data is unavailable")
        q = cleaned.lower()

        if _HELP_INTENT_RE.search(q) and len(cleaned) <= 60 and not re.search(
            r"\b(shortage|stock|inventory|demand|deliver|delivery|recommend|allocation|priority)\b", q
        ):
            return self._base(
                "I answer only from the current AEGIS Food & Resources data. You can ask about: demand by category or "
                "location, inventory/stock (reported, verified, stale, expired), shortages and surplus, deliveries "
                "(delayed, blocked, incomplete, unacknowledged assignments), outstanding requirements, high-demand "
                "locations, suggested distribution priorities (suggestions only — officer approval required), "
                "water-rescue indicators, and data freshness/gaps.",
                "help",
                analysis,
                grounded=False,
                sources=[],
            )

        if analysis.get("data_status") == "no_data":
            return self._base(
                "No usable AEGIS Food & Resources data is currently available, so I cannot report demand, stock, "
                "shortages, deliveries or suggestions. No figures have been inferred. All decisions require "
                "authorised Food & Resources officer review.",
                "no_data",
                analysis,
                grounded=True,
                sources=["data_status", "data_gaps"],
            )

        # Water rescue is always distinguished from drinking water
        if _RESCUE_RE.search(q):
            return self._answer_water_rescue(analysis)

        # Location-specific questions
        location = self._detect_location(q, analysis)
        if location is not None:
            category = self._detect_category(q)
            return self._answer_location(analysis, location, category)

        category = self._detect_category(q)
        if category is not None:
            return self._answer_category(analysis, category, q)

        # English keyword intents (ordered: most specific first)
        if re.search(r"\b(unacknowledged|acknowledg\w*|awaiting acknowledgement|not accepted)\b", q):
            return self._answer_unacknowledged(analysis)
        if re.search(r"\b(delayed|late|incomplete|blocked|delivery|deliveries|delivered|dispatched|dispatch|in transit)\b", q):
            return self._answer_deliveries(analysis)
        if re.search(r"\b(outstanding|unmet|pending|remaining|not yet delivered|still needed)\b", q):
            return self._answer_outstanding(analysis)
        if re.search(r"\b(shortage|shortages|short|deficit|surplus|gap|gaps)\b", q):
            return self._answer_shortages(analysis)
        if re.search(r"\b(inventory|stock|warehouse|warehouses|expired|expiry|stale stock)\b", q):
            return self._answer_inventory(analysis)
        if re.search(r"\b(high demand|hotspot|hotspots|spike|unusual|unusually high|most demand|highest demand)\b", q):
            return self._answer_high_demand(analysis)
        if re.search(r"\b(recommend\w*|suggest\w*|allocation|allocations|priority|priorities|distribute|distribution priority)\b", q):
            return self._answer_recommendations(analysis)
        if re.search(r"\b(freshness|data gaps?|missing data|stale|data quality|sources?)\b", q):
            return self._answer_gaps(analysis)
        if re.search(r"\b(demand|requirement|requirements|requested|how much|need|needs|needed)\b", q):
            return self._answer_demand(analysis)
        if re.search(r"\b(situation|summary|report|overview|brief|status)\b", q):
            return self._answer_summary(analysis)

        return self._base(
            "I can't answer that from the current AEGIS Food & Resources data. I can cover demand, inventory/stock, "
            "shortages, deliveries, unacknowledged assignments, high-demand locations, suggested distribution "
            "priorities, water-rescue indicators and data gaps.",
            "unknown",
            analysis,
            grounded=False,
            sources=[],
        )

    # ------------------------------------------------------------ answers
    def _answer_water_rescue(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        indicators = analysis.get("water_rescue_indicators") or []
        if not indicators:
            return self._base(
                "No water-rescue indicators (trapped/stranded/rescue/flood-water situations) were detected in the "
                "supplied victim reports. Water-rescue needs are never counted as drinking water demand.",
                "water_rescue",
                analysis,
                sources=["water_rescue_indicators"],
            )
        refs = []
        for item in indicators[:10]:
            where = item.get("location") or "unknown location"
            inc = item.get("incident_id") or item.get("source_ref") or "report"
            refs.append(f"{inc} at {where} ({item.get('phrase')})")
        pop_total = sum(
            int(i.get("affected_population") or 0) for i in indicators if isinstance(i.get("affected_population"), (int, float))
        )
        answer = (
            f"{len(indicators)} water-rescue indicator(s) detected in victim reports: {'; '.join(refs)}. "
        )
        if pop_total:
            answer += f"Reported affected population across these indicators: {pop_total} (reported, unverified). "
        answer += (
            "These indicate a rescue need and are referred to the Rescue department for officer decision; they are NOT "
            "counted as drinking water demand. Drinking water requests are tracked separately."
        )
        return self._base(answer, "water_rescue", analysis, sources=["water_rescue_indicators"])

    def _answer_location(self, analysis: Dict[str, Any], location: Dict[str, Any], category: Optional[str]) -> Dict[str, Any]:
        name = location.get("location")
        basis = location.get("categories_by_basis") or {}
        parts = [
            f"Location: {name}. Highest reported urgency: {location.get('max_urgency')}; "
            f"quantified reported demand: {_fmt(location.get('total_requested'))} units "
            f"({_fmt_map(location.get('categories'))})."
        ]
        if category:
            cat_qty = (location.get("categories") or {}).get(category)
            parts.append(
                f"{category}: reported demand at this location = {_fmt(cat_qty) if cat_qty is not None else '0'} units."
            )
        if location.get("unquantified_requirement_count"):
            parts.append(
                f"{location['unquantified_requirement_count']} requirement(s) here had no stated quantity."
            )
        if location.get("high_demand"):
            parts.append(f"Flagged as high-demand: {'; '.join(location.get('high_demand_reasons') or [])}.")
        if location.get("affected_population_max") is not None:
            parts.append(f"Reported affected population: {_fmt(location['affected_population_max'])}.")
        parts.append(
            f"Reported delivered quantities linked to this location: {_fmt_map(location.get('delivered_reported'))}; "
            f"outstanding after reported deliveries: {_fmt(location.get('outstanding_after_reported_deliveries'))} units."
        )
        allocs = [a for a in (analysis.get("suggested_allocations") or []) if a.get("destination") == name]
        if allocs:
            alloc_text = []
            for a in allocs[:8]:
                source = a.get("source_warehouse") or a.get("source_organisation") or "no usable stock reported"
                alloc_text.append(f"{_fmt(a.get('suggested_quantity'))} {a.get('category')} from {source}")
            parts.append(
                "Suggested allocations (suggestions only, require officer approval): " + "; ".join(alloc_text) + "."
            )
        else:
            parts.append("No distribution suggestions are recorded for this location.")
        if category and basis.get(category):
            parts.append(f"Demand basis for {category}: reported={_fmt(basis[category].get('reported'))}, estimated={_fmt(basis[category].get('estimated'))}.")
        answer = " ".join(parts) + " Reported figures are unverified unless marked verified; authorised officer approval is required before any action."
        return self._base(answer, "location", analysis, sources=["location_demand_summary", "suggested_allocations"])

    def _answer_category(self, analysis: Dict[str, Any], category: str, q: str) -> Dict[str, Any]:
        row = self._summary_for_category(analysis, category)
        label = "drinking water" if category == "water" else category
        if row is None:
            return self._base(
                f"No {label} demand, stock or delivery records were found in the supplied AEGIS data.",
                "category",
                analysis,
                sources=["resource_demand_summary"],
            )
        parts = [
            f"{label.capitalize()} (reported figures, unverified unless marked verified): "
            f"requested {_fmt(row.get('requested'))} units "
            f"(reported {_fmt(row.get('reported_requested'))}, estimated {_fmt(row.get('estimated_requested'))}); "
            f"unquantified requirements: {_fmt(row.get('unquantified_requirement_count'))}; "
            f"usable reported stock {_fmt(row.get('available_usable'))} units "
            f"(verified {_fmt(row.get('available_verified'))}, unverified {_fmt(row.get('available_reported_unverified'))}, "
            f"fresh {_fmt(row.get('available_fresh'))}); status {row.get('status')} "
            f"(net gap {_fmt(row.get('net_gap'))}). "
            f"Reported allocations/dispatched/delivered: {_fmt(row.get('allocated'))}/{_fmt(row.get('dispatched'))}/{_fmt(row.get('delivered'))}."
        ]
        if not row.get("inventory_data_available"):
            parts.append("No inventory records were supplied; stock is unknown (not confirmed zero).")
        if category == "water":
            rescue_count = len(analysis.get("water_rescue_indicators") or [])
            parts.append(
                f"Drinking water is tracked separately from water-rescue needs ({rescue_count} water-rescue indicator(s) reported)."
            )
        if re.search(r"\b(shortage|short|deficit|surplus)\b", q):
            parts.append(
                f"Shortage/surplus result: {row.get('status')} "
                f"(shortage {_fmt(row.get('shortage_quantity'))}, surplus {_fmt(row.get('surplus_quantity'))})."
            )
        if re.search(r"\b(stock|inventory|available|warehouse)\b", q):
            items = [i for i in (analysis.get("available_inventory") or []) if i.get("category") == category]
            stale = [i for i in items if i.get("stale")]
            parts.append(
                f"Usable reported stock records for {label}: {len(items)} item(s), {len(stale)} stale; "
                "reported stock is not confirmed physically available unless marked verified."
            )
            if analysis.get("sensitivity_redacted"):
                parts.append("Warehouse/organisation details are withheld for your access level.")
        parts.append("Suggestions only; authorised officer approval is required before any allocation or dispatch.")
        return self._base(" ".join(parts), "category", analysis, sources=["resource_demand_summary", "available_inventory"])

    def _answer_shortages(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        rows = analysis.get("shortages_and_surplus") or []
        shortages = [r for r in rows if r.get("status") == "SHORTAGE"]
        surpluses = [r for r in rows if r.get("status") == "SURPLUS"]
        if not rows:
            return self._base(
                "No demand or stock figures are available to compare, so no shortage or surplus can be reported.",
                "shortages",
                analysis,
                sources=["shortages_and_surplus"],
            )
        parts = []
        if shortages:
            parts.append(
                "Shortages (reported usable stock vs quantified reported demand): "
                + "; ".join(
                    f"{r['category']}: requested {_fmt(r.get('requested'))}, usable reported {_fmt(r.get('available_usable'))}, "
                    f"short by {_fmt(r.get('shortage_quantity'))}"
                    for r in shortages
                )
                + "."
            )
        else:
            parts.append("No shortages were identified in the supplied data.")
        if surpluses:
            parts.append(
                "Surplus: "
                + "; ".join(
                    f"{r['category']} +{_fmt(r.get('surplus_quantity'))}" for r in surpluses
                )
                + "."
            )
        inv_status = analysis.get("inventory_verification_summary") or {}
        if inv_status:
            parts.append(
                f"Stock basis: {_fmt(inv_status.get('usable_quantity_total'))} usable reported units "
                f"({_fmt(inv_status.get('verified_usable_quantity_total'))} verified, "
                f"{_fmt(inv_status.get('reported_unverified_usable_quantity_total'))} unverified); "
                f"{_fmt(inv_status.get('expired_items_excluded'))} expired item(s) excluded; "
                f"{_fmt(inv_status.get('stale_usable_items'))} stale record(s) flagged."
            )
        if any(not r.get("inventory_data_available") for r in rows if r.get("requested", 0) > 0):
            parts.append("Note: inventory data was not supplied for some categories; stock is unknown, not confirmed zero.")
        parts.append("Reported stock is not assumed physically available; officer re-confirmation may be required.")
        return self._base(" ".join(parts), "shortages", analysis, sources=["shortages_and_surplus", "inventory_verification_summary"])

    def _answer_inventory(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        summary = analysis.get("inventory_verification_summary") or {}
        items = analysis.get("available_inventory") or []
        gaps = analysis.get("data_gaps") or []
        if not items and any(g.get("code") == "inventory_missing" for g in gaps):
            return self._base(
                "No inventory records were supplied, so stock availability is unknown (not confirmed zero).",
                "inventory",
                analysis,
                sources=["data_gaps", "inventory_verification_summary"],
            )
        stale = analysis.get("stale_inventory_warnings") or []
        expired = [w for w in (analysis.get("expiry_warnings") or []) if w.get("status") == "EXPIRED_DO_NOT_ALLOCATE"]
        by_cat: Dict[str, float] = {}
        verified_by_cat: Dict[str, float] = {}
        for item in items:
            cat = item.get("category", "other")
            by_cat[cat] = by_cat.get(cat, 0.0) + float(item.get("quantity_available") or 0.0)
            if item.get("availability_status") == "verified":
                verified_by_cat[cat] = verified_by_cat.get(cat, 0.0) + float(item.get("quantity_available") or 0.0)
        parts = [
            f"Reported usable stock by category: {_fmt_map(by_cat)} units "
            f"({_fmt(summary.get('verified_usable_items'))} verified item(s), "
            f"{_fmt(summary.get('reported_unverified_usable_items'))} unverified item(s))."
        ]
        if verified_by_cat:
            parts.append(f"Verified stock by category: {_fmt_map(verified_by_cat)} units.")
        parts.append(
            f"Usable reported total: {_fmt(summary.get('usable_quantity_total'))} units; fresh total: "
            f"{_fmt(summary.get('fresh_usable_quantity_total'))}; stale records: {len(stale)}; "
            f"expired items excluded: {len(expired)}; zero-stock items: {_fmt(summary.get('zero_stock_items'))}."
        )
        if stale:
            parts.append(
                "Stale records: "
                + "; ".join(f"{w.get('item_id')} ({w.get('category')}, {w.get('reason')})" for w in stale[:8])
                + "."
            )
        if expired:
            parts.append(
                "Expired/excluded: "
                + "; ".join(f"{w.get('item_id')} ({w.get('category')}, qty {_fmt(w.get('quantity'))})" for w in expired[:8])
                + "."
            )
        if analysis.get("sensitivity_redacted"):
            parts.append("Warehouse and organisation details are withheld for your access level.")
        parts.append(
            "Reported stock is NOT assumed physically available; only items marked verified are confirmed. "
            "Every allocation suggestion requires officer approval."
        )
        return self._base(" ".join(parts), "inventory", analysis, sources=["available_inventory", "inventory_verification_summary", "stale_inventory_warnings"])

    def _answer_deliveries(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        summary = analysis.get("delivery_status_summary") or {}
        if not summary.get("total_deliveries") and not summary.get("total_assignments"):
            has_dist = bool((analysis.get("outstanding_requirements") or {}).get("by_category"))
            msg = "No delivery or assignment records were supplied, so delivery progress is unknown (not zero)."
            if has_dist:
                msg += " Reported distribution quantities are: " + "; ".join(
                    f"{r['category']} delivered/reported {_fmt(r.get('delivered_reported'))} of {_fmt(r.get('requested'))} requested"
                    for r in analysis["outstanding_requirements"]["by_category"]
                ) + "."
            return self._base(msg, "deliveries", analysis, sources=["delivery_status_summary", "data_gaps"])
        by_stage = summary.get("by_stage") or {}
        parts = [
            f"Delivery records ({_fmt(summary.get('total_deliveries'))} total; reported pipeline statuses): "
            f"requested {_fmt(by_stage.get('requested'))}, approved {_fmt(by_stage.get('approved'))}, "
            f"assigned {_fmt(by_stage.get('assigned'))}, dispatched {_fmt(by_stage.get('dispatched'))}, "
            f"delivered {_fmt(by_stage.get('delivered'))}, partially delivered {_fmt(by_stage.get('partially_delivered'))}."
        ]
        parts.append(
            f"Condition flags: delayed {_fmt(summary.get('delayed'))}, blocked {_fmt(summary.get('blocked'))}, "
            f"incomplete {_fmt(summary.get('incomplete'))}, cancelled {_fmt(summary.get('cancelled'))}, "
            f"overdue {_fmt(summary.get('overdue'))}; unacknowledged assignments: {_fmt(summary.get('unacknowledged_assignments'))}."
        )
        flagged = analysis.get("delayed_or_incomplete_deliveries") or []
        if flagged:
            details = []
            for d in flagged[:10]:
                flags = d.get("flags") or {}
                flag_text = ", ".join(k for k, v in flags.items() if v) or "flagged"
                details.append(f"{d.get('delivery_id')} ({d.get('reported_status') or d.get('status')}; {flag_text})")
            parts.append("Delayed/blocked/incomplete: " + "; ".join(details) + ".")
        if summary.get("deliveries_missing_quantity"):
            parts.append(
                f"{summary['deliveries_missing_quantity']} delivery record(s) have no quantity and cannot be subtracted from outstanding demand."
            )
        parts.append("Delivery statuses are reported by AEGIS records and are not independently confirmed by AI.")
        return self._base(" ".join(parts), "deliveries", analysis, sources=["delivery_status_summary", "delayed_or_incomplete_deliveries"])

    def _answer_unacknowledged(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        entries = analysis.get("unacknowledged_assignments") or []
        if not entries:
            summary = analysis.get("delivery_status_summary") or {}
            if not summary.get("total_deliveries") and not summary.get("total_assignments"):
                msg = "No delivery or assignment records were supplied, so unacknowledged assignments cannot be determined."
            else:
                msg = "No unacknowledged assignments were found in the supplied delivery/assignment records."
            return self._base(msg, "unacknowledged_assignments", analysis, sources=["unacknowledged_assignments"])
        details = []
        for e in entries[:10]:
            assigned = f" assigned to {e.get('assigned_to')}" if e.get("assigned_to") else " (assignee not recorded)"
            age = f", age {_fmt(e.get('age_hours'))}h" if e.get("age_hours") is not None else ", assignment time not recorded"
            overdue = "; acknowledgement overdue" if e.get("acknowledgement_overdue") else ""
            details.append(f"{e.get('record_type')} {e.get('record_id')}{assigned}{age}{overdue}")
        answer = (
            f"{len(entries)} unacknowledged assignment(s) found: {'; '.join(details)}. "
            "These are reported assignment records awaiting acknowledgement; officer follow-up is recommended."
        )
        return self._base(answer, "unacknowledged_assignments", analysis, sources=["unacknowledged_assignments"])

    def _answer_outstanding(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        outstanding = analysis.get("outstanding_requirements") or {}
        rows = outstanding.get("by_category") or []
        if not rows:
            return self._base(
                "No demand records are available to compute outstanding requirements.",
                "outstanding",
                analysis,
                sources=["outstanding_requirements"],
            )
        parts = [
            "Outstanding requirements (reported demand minus reported delivered quantities): "
            + "; ".join(
                f"{r['category']}: requested {_fmt(r.get('requested'))}, delivered(reported) {_fmt(r.get('delivered_reported'))}, "
                f"outstanding {_fmt(r.get('outstanding'))}"
                + (f", {r['unquantified_requirement_count']} unquantified" if r.get("unquantified_requirement_count") else "")
                for r in rows
            )
            + "."
        ]
        parts.append(
            f"Unacknowledged assignments: {_fmt(outstanding.get('unacknowledged_assignments_count'))}; "
            f"incomplete deliveries: {_fmt(outstanding.get('incomplete_deliveries_count'))}; "
            f"delayed or blocked deliveries: {_fmt(outstanding.get('delayed_or_blocked_deliveries_count'))}."
        )
        if outstanding.get("high_priority_unmet_locations"):
            parts.append(
                "High-priority locations with unmet demand: " + ", ".join(outstanding["high_priority_unmet_locations"]) + "."
            )
        parts.append(
            "Delivered quantities are reported records; deliveries without quantities cannot be subtracted. "
            "Authorised officer review is required."
        )
        return self._base(" ".join(parts), "outstanding", analysis, sources=["outstanding_requirements"])

    def _answer_high_demand(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        flags = analysis.get("high_demand_location_flags") or []
        if not flags:
            locs = analysis.get("location_demand_summary") or []
            return self._base(
                f"No locations were flagged as unusually high demand under the configured thresholds "
                f"({len(locs)} location(s) with recorded data).",
                "high_demand",
                analysis,
                sources=["high_demand_location_flags"],
            )
        details = [
            f"{f.get('location')} (total {_fmt(f.get('total_requested'))}, urgency {f.get('max_urgency')}: {'; '.join(f.get('reasons') or [])})"
            for f in flags[:10]
        ]
        return self._base(
            f"{len(flags)} high-demand location(s) flagged: " + "; ".join(details) + ".",
            "high_demand",
            analysis,
            sources=["high_demand_location_flags"],
        )

    def _answer_recommendations(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        allocations = analysis.get("suggested_allocations") or []
        if not allocations:
            return self._base(
                "No distribution suggestions are available from the supplied data.",
                "recommendations",
                analysis,
                sources=["suggested_allocations"],
            )
        positive = [a for a in allocations if float(a.get("suggested_quantity") or 0) > 0]
        gaps = [a for a in allocations if float(a.get("suggested_quantity") or 0) == 0]
        parts = []
        if positive:
            parts.append(
                "Suggested distribution priorities (ordered by urgency and demand; every entry requires officer approval): "
                + "; ".join(
                    f"{a.get('destination')} — {_fmt(a.get('suggested_quantity'))} {a.get('category')} suggested from "
                    f"{a.get('source_warehouse') or a.get('source_organisation') or 'source withheld'} "
                    f"(priority {a.get('priority')}, availability {a.get('source_availability_status') or 'reported'})"
                    for a in positive[:10]
                )
                + "."
            )
        else:
            parts.append("No positive allocation suggestions could be made from reported usable stock.")
        if gaps:
            parts.append(
                f"{len(gaps)} location/category need(s) have no usable reported stock or remaining stock; see supply gaps for escalation."
            )
        supply = (analysis.get("supply_gaps_and_dependencies") or {}).get("supply_gaps") or []
        if supply:
            parts.append(
                "Supply gaps: " + "; ".join(f"{g.get('category')} short {_fmt(g.get('gap'))}" for g in supply[:8]) + "."
            )
        parts.append(
            "These are decision-support suggestions only. Nothing has been approved, allocated or dispatched; "
            "authorised Food & Resources officers retain all control."
        )
        return self._base(" ".join(parts), "recommendations", analysis, sources=["suggested_allocations", "supply_gaps_and_dependencies"])

    def _answer_demand(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        totals = analysis.get("total_reported_demand") or {}
        basis = analysis.get("total_reported_demand_by_basis") or {}
        unquant = analysis.get("unquantified_requirements") or []
        locations = analysis.get("location_demand_summary") or []
        if not totals and not unquant:
            return self._base(
                "No quantified demand was reported in the supplied AEGIS data.",
                "demand",
                analysis,
                sources=["total_reported_demand"],
            )
        reported = {k: (v or {}).get("reported", 0.0) for k, v in basis.items()}
        estimated = {k: (v or {}).get("estimated", 0.0) for k, v in basis.items()}
        parts = [
            f"Quantified reported demand by category: {_fmt_map(totals)} units. "
            f"Reported basis: {_fmt_map(reported)}; estimated basis: {_fmt_map(estimated)}."
        ]
        if unquant:
            parts.append(
                f"{len(unquant)} requirement(s) had no stated or unambiguous quantity and are excluded from totals."
            )
        if locations:
            top = sorted(locations, key=lambda x: -float(x.get("total_requested") or 0))[:5]
            parts.append(
                "Top demand locations: "
                + "; ".join(
                    f"{l.get('location')} ({_fmt(l.get('total_requested'))} units, urgency {l.get('max_urgency')})"
                    for l in top
                )
                + "."
            )
        rescue = len(analysis.get("water_rescue_indicators") or [])
        if rescue:
            parts.append(f"{rescue} water-rescue indicator(s) are tracked separately and not counted as drinking water demand.")
        parts.append("Figures are reported/unverified unless marked verified.")
        return self._base(" ".join(parts), "demand", analysis, sources=["total_reported_demand", "location_demand_summary"])

    def _answer_gaps(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        gaps = analysis.get("data_gaps") or []
        stale = analysis.get("stale_inventory_warnings") or []
        issues = analysis.get("input_issues") or []
        parts = [f"Data status: {analysis.get('data_status', 'unknown')}; source: {analysis.get('data_source')}."]
        if gaps:
            parts.append("Data gaps: " + "; ".join(g.get("message", "") for g in gaps[:10]) + ".")
        else:
            parts.append("No data gaps were flagged.")
        if stale:
            parts.append(
                f"Stale inventory records ({len(stale)}): "
                + "; ".join(f"{w.get('item_id')} ({w.get('category')}, last updated {w.get('last_updated') or 'unknown'})" for w in stale[:8])
                + "."
            )
        if issues:
            parts.append(f"{len(issues)} input validation issue(s) were recorded; affected records were flagged or skipped.")
        parts.append("Missing data is reported as unknown, never assumed zero or fabricated.")
        return self._base(" ".join(parts), "data_gaps", analysis, sources=["data_gaps", "stale_inventory_warnings", "input_issues"])

    def _answer_summary(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        answer = analysis.get("situation_report") or "No situation report is available."
        prefix = ""
        if analysis.get("is_mock_ai"):
            prefix = "Warning: input was marked as mock/sample data, not live AEGIS data. "
        return self._base(
            prefix + answer,
            "summary",
            analysis,
            sources=["situation_report", "situation_report_facts"],
        )
