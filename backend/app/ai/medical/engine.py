"""Deterministic analysis engine for the Medical AI.

Pure functions: given plain data (lists of dicts) it returns a structured summary.
No database, no network, no randomness, no clinical judgement. Everything it says
is derived from records it was given, and each fact carries a source tag.
"""
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .extraction import extract, load_rules, LEVEL_ORDER

SRC_VICTIM = "victim_reported"
SRC_SYSTEM = "system_recorded"
SRC_VERIFIED = "medically_verified"
SRC_INFERRED = "ai_rule_flag"

DISCLAIMER = ("Decision support only. Flags are keyword-rule matches for HUMAN review; they are not "
              "diagnoses, triage categories or treatment advice. Medical professionals remain responsible "
              "for every clinical and dispatch decision.")

ACK_TYPES = {"acknowledged", "operation_started", "care_provided", "ambulance_dispatched",
             "transfer_requested", "camp_established", "blocked", "completed"}
CLOSED_STATUS = {"resolved", "closed", "completed", "cancelled", "canceled", "done"}
REVIEWING_STATUS = {"under review", "under_review", "reviewing", "in review"}
ASSIGNED_STATUS = {"response assigned", "response_assigned", "assigned", "in progress", "in_progress", "dispatched"}
OPEN_TRANSFER = ("Requested", "Accepted", "Ambulance Assigned", "In Transit", "Arrived")
EARLY_TRANSFER = ("Requested", "Accepted", "Ambulance Assigned")
DISPATCH_TRANSFER = ("Ambulance Assigned", "In Transit", "Arrived", "Completed")
OPEN_COORD = ("Open", "Acknowledged", "In Progress")
SUPPLY_MAP = {  # request category -> resource categories that could serve it
    "bleeding": ("First aid", "Consumable"), "injury": ("First aid", "Consumable"),
    "burns": ("First aid", "Consumable"), "fracture": ("Equipment", "Stretcher", "First aid"),
    "breathing": ("Oxygen",), "life_support": ("Oxygen", "Equipment"), "medicine": ("Medicine",),
}
COORD_MAP = {
    "trapped": ("Rescue", "Extrication / rescue support"),
    "access_blocked": ("Rescue", "Access or route clearance"),
    "supply_food": ("Food & Resources", "Food supply"),
    "supply_water": ("Food & Resources", "Drinking water supply"),
    "security_concern": ("Security", "Security presence"),
}
NEEDS_TRANSPORT = {"medical_evacuation"}
ICU_HINT = {"breathing", "life_support", "consciousness"}


# ---------------------------------------------------------------- helpers
def to_dt(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def iso(value):
    d = to_dt(value)
    return d.isoformat() if d else None


def minutes_between(now, then):
    t = to_dt(then)
    return None if t is None else max(0.0, (now - t).total_seconds() / 60.0)


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


def cell_of(lat, lon, grid):
    i, j = math.floor(lat / grid), math.floor(lon / grid)
    return {"cell_id": f"{i}:{j}", "lat": round((i + 0.5) * grid, 5), "lon": round((j + 0.5) * grid, 5),
            "approximate": True, "cell_size_deg": grid}


def status_group(raw):
    s = (raw or "").strip().lower()
    if s in CLOSED_STATUS:
        return "closed"
    if s in REVIEWING_STATUS:
        return "reviewing"
    if s in ASSIGNED_STATUS:
        return "assigned"
    if s in {"new", "received", "reported", "open", "pending"}:
        return "new"
    return "unknown"


def fingerprint(data):
    blob = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


# ---------------------------------------------------------------- requests
def _build_requests(data, now, cfg, rules):
    cutoff = cfg.lookback_hours * 60.0
    updates, transfers, reviews = defaultdict(list), defaultdict(list), {}
    for u in data.get("field_updates", []):
        if u.get("request_ref"):
            updates[u["request_ref"]].append(u)
    for t in data.get("transfers", []):
        if t.get("request_ref"):
            transfers[t["request_ref"]].append(t)
    for r in data.get("reviews", []):  # already newest-first per ref -> keep first seen
        reviews.setdefault(r["request_ref"], r)

    raw = []
    for i in data.get("incidents", []):
        raw.append(dict(ref=i["incident_id"], source_type="incident", created_at=i.get("created_at"),
                        lat=i.get("latitude"), lon=i.get("longitude"), status_raw=i.get("status"),
                        reporter=i.get("reporter_id"), title=i.get("title"), text=i.get("description"),
                        category_hint=" ".join(filter(None, [i.get("category"), i.get("hazard_type")])),
                        severity=i.get("severity"), address=i.get("address"),
                        assigned_department=i.get("assigned_department"), sos=("sos" in (i.get("description") or "").lower())))
    for s in data.get("sos", []):
        raw.append(dict(ref=s["request_id"], source_type="sos", created_at=s.get("created_at"),
                        lat=s.get("latitude"), lon=s.get("longitude"), status_raw=s.get("status"),
                        reporter=s.get("reporter_id"), title=None, text=s.get("description"),
                        category_hint=s.get("emergency_type") or "", severity=None, address=None,
                        assigned_department=None, sos=True))

    out, excluded = [], 0
    for r in raw:
        age = minutes_between(now, r["created_at"])
        if age is None or age > cutoff:
            continue
        text = ((r["title"] or "") + ". " + (r["text"] or ""))[:4000]
        ex = extract(text, rules)
        active, ctx = ex["active"], ex["context"]
        hint = (r["category_hint"] or "").lower()
        hint_medical = any(k in hint for k in ("medical", "health", "injur", "ambulance"))
        reasoning = [{"rule_id": a["rule_id"], "category": a["category"], "label": a["label"],
                      "rationale": a["rationale"], "level": a["level"], "source": SRC_VICTIM,
                      "_snippet": a["matched_text"]} for a in active]
        cats = {a["category"] for a in active}
        level = None
        if active:
            level = {3: "urgent_review", 2: "priority_review", 1: "routine_review"}[
                max(LEVEL_ORDER[a["level"]] for a in active)]
        trapped = any(c["category"] == "trapped" for c in ctx)
        injury_cats = {"bleeding", "injury", "fracture", "burns", "breathing", "consciousness",
                       "chest", "seizure", "drowning", "envenomation", "exposure"}
        if trapped and (cats & injury_cats):
            reasoning.append({"rule_id": "COMBO-TRAPPED-INJURY", "category": "combination",
                              "label": "Trapped person with a possible injury",
                              "rationale": "Victim text mentions being trapped AND an injury-related term; "
                                           "extrication and medical response may both be needed.",
                              "level": "urgent", "source": SRC_VICTIM, "_snippet": None})
            level = "urgent_review"
        if hint_medical and not active:
            reasoning.append({"rule_id": "HINT-CATEGORY", "category": "reporter_category",
                              "label": "Reporter chose a medical-related category",
                              "rationale": f"Category/emergency type reads '{r['category_hint'].strip()}'. No specific medical term was found in the text.",
                              "level": "routine", "source": SRC_VICTIM, "_snippet": None})
            level = "routine_review"
        if level is None:
            if ex["word_count"] < 4:
                level = "insufficient_information" if r["sos"] else "no_medical_indicator"
            else:
                level = "no_medical_indicator"
        if level in ("no_medical_indicator", "insufficient_information"):
            excluded += 1
            continue

        refs = r["ref"]
        ups = sorted(updates.get(refs, []), key=lambda u: to_dt(u["created_at"]))
        trs = transfers.get(refs, [])
        ack_updates = [u for u in ups if u["update_type"] in ACK_TYPES]
        ack_at = to_dt(ack_updates[0]["created_at"]) if ack_updates else None
        if trs and (ack_at is None or to_dt(min(t["requested_at"] for t in trs)) < ack_at):
            ack_at = to_dt(min(t["requested_at"] for t in trs))
        completed = any(u["update_type"] == "completed" for u in ups) or any(t["status"] == "Completed" for t in trs)
        group = status_group(r["status_raw"])
        closed = group == "closed" or completed
        dispatch_recorded = (any(u["update_type"] == "ambulance_dispatched" for u in ups)
                             or any(t["status"] in DISPATCH_TRANSFER for t in trs))
        threshold = {"urgent_review": cfg.ack_urgent_min, "priority_review": cfg.ack_priority_min}.get(level, cfg.ack_routine_min)
        acknowledged = ack_at is not None
        delayed = (not closed) and (not acknowledged) and age > threshold
        unresolved_long = (not closed) and age > cfg.unresolved_hours * 60.0
        rev = reviews.get(refs)
        out.append({
            "ref": refs, "source_type": r["source_type"], "created_at": iso(r["created_at"]),
            "age_minutes": round(age, 1), "review_level": level,
            "categories": sorted(cats | ({"reporter_category"} if hint_medical and not active else set())),
            "reasoning": reasoning, "context": [{"rule_id": c["rule_id"], "category": c["category"], "label": c["label"],
                                                 "source": SRC_VICTIM} for c in ctx],
            "people_count_reported": ex["people_count"],
            "status_group": group, "closed": closed,
            "medical_acknowledged": acknowledged, "medical_acknowledged_at": iso(ack_at),
            "ambulance_dispatch_recorded": dispatch_recorded,
            "delayed": delayed, "delay_threshold_minutes": threshold, "unresolved_long": unresolved_long,
            "negated_terms": [n["label"] for n in ex["negated"]],
            "assigned_department": r["assigned_department"],
            "verification": {
                "victim_reported": True,
                "officer_review": rev["decision"] if rev else None,
                "clinically_verified": bool(rev and rev["clinically_verified"] and rev["decision"] == "confirm_flag"),
                "reviewed_by_role": rev.get("reviewer_role") if rev else None,
                "reviewed_at": iso(rev["reviewed_at"]) if rev else None,
            },
            "possible_duplicate_of": None,
            "location_known": r["lat"] is not None and r["lon"] is not None,
            "cell": cell_of(r["lat"], r["lon"], cfg.grid_deg) if r["lat"] is not None and r["lon"] is not None else None,
            "missing_info": [m for m in (
                "no location" if r["lat"] is None else None,
                "no people count" if ex["people_count"] is None else None) if m],
            "_detail": {"title": r["title"], "text": (r["text"] or "")[:2000], "address": r["address"],
                        "latitude": r["lat"], "longitude": r["lon"], "reporter_id": r["reporter"],
                        "status_raw": r["status_raw"], "severity_reported": r["severity"]},
        })
    # duplicates: same reporter, close in time and space -> later ones point at the earliest
    by_rep = defaultdict(list)
    for q in out:
        if q["_detail"]["reporter_id"]:
            by_rep[q["_detail"]["reporter_id"]].append(q)
    for items in by_rep.values():
        items.sort(key=lambda q: to_dt(q["created_at"]))
        for idx, q in enumerate(items):
            for prev in items[:idx]:
                dt = (to_dt(q["created_at"]) - to_dt(prev["created_at"])).total_seconds() / 60.0
                a, b = q["_detail"], prev["_detail"]
                if (dt <= cfg.duplicate_minutes and a["latitude"] is not None and b["latitude"] is not None and
                        haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) * 1000 <= cfg.duplicate_metres):
                    q["possible_duplicate_of"] = prev["ref"]
                    break
    out.sort(key=lambda q: (-LEVEL_ORDER.get({"urgent_review": "urgent", "priority_review": "priority"}.get(q["review_level"], "routine"), 1),
                            -q["age_minutes"]))
    return out, excluded


# ---------------------------------------------------------------- views
def coarse_request(q):
    """Privacy-limited projection: no free text, address, reporter id, exact coordinates."""
    keep = {k: v for k, v in q.items() if not k.startswith("_")}
    keep["reasoning"] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in q["reasoning"]]
    return keep


def detail_request(q):
    d = coarse_request(q)
    det = q["_detail"]
    d["reasoning"] = [{**{k: v for k, v in r.items() if not k.startswith("_")}, "victim_text_excerpt": r["_snippet"]}
                      for r in q["reasoning"]]
    d["detail"] = {"title": det["title"], "victim_text": det["text"], "address": det["address"],
                   "latitude": det["latitude"], "longitude": det["longitude"], "reporter_id": det["reporter_id"],
                   "status_as_recorded": det["status_raw"], "severity_as_reported": det["severity_reported"],
                   "source": SRC_VICTIM}
    return d


# ---------------------------------------------------------------- capacity
def _fresh(minutes, limit):
    return minutes is not None and minutes <= limit


def _capacity(data, requests, now, cfg):
    open_reqs = [q for q in requests if not q["closed"]]
    # hospitals
    avail = {a["hospital_id"]: a for a in data.get("availability", [])}
    hospitals, fresh_beds, fresh_icu, fresh_vent, fresh_n, no_report = [], 0, 0, 0, 0, 0
    issues = []
    for h in data.get("hospitals", []):
        a = avail.get(h["hospital_id"])
        row = {"hospital_id": h["hospital_id"], "name": h["name"], "district": h.get("district"),
               "type": h.get("hospital_type"), "registered_verified": bool(h.get("verified")),
               "latitude": h.get("latitude"), "longitude": h.get("longitude"),
               "status": None, "beds_available": None, "icu_available": None, "ventilators_available": None,
               "oxygen_available": None, "reported_at": None, "age_minutes": None, "fresh": False,
               "verified_report": False, "source": SRC_SYSTEM}
        if a is None:
            no_report += 1
            row["note"] = "No availability report on record."
        else:
            age = minutes_between(now, a["reported_at"])
            fresh = _fresh(age, cfg.stale_hospital_min)
            row.update(status=a["status"], beds_available=a.get("beds_available"), icu_available=a.get("icu_available"),
                       ventilators_available=a.get("ventilators_available"), oxygen_available=a.get("oxygen_available"),
                       reported_at=iso(a["reported_at"]), age_minutes=round(age, 1), fresh=fresh,
                       verified_report=bool(a.get("verified")))
            if a.get("verified"):
                row["source"] = SRC_VERIFIED
            if not fresh:
                row["note"] = f"Report is older than {int(cfg.stale_hospital_min)} min; treat as outdated."
            elif a["status"] in ("Full", "Unavailable"):
                if (a.get("beds_available") or 0) > 0:
                    issues.append(f"{h['name']}: status '{a['status']}' but {a['beds_available']} beds listed; inconsistent record.")
            else:
                fresh_n += 1
                fresh_beds += a.get("beds_available") or 0
                fresh_icu += a.get("icu_available") or 0
                fresh_vent += a.get("ventilators_available") or 0
        hospitals.append(row)
    # ambulances
    amb_counts, amb_rows, fresh_available = Counter(), [], []
    for a in data.get("ambulances", []):
        age = minutes_between(now, a["status_reported_at"])
        fresh = _fresh(age, cfg.stale_ambulance_min)
        amb_counts[a["status"]] += 1
        row = {"ambulance_id": a["ambulance_id"], "callsign": a["callsign"], "vehicle_type": a["vehicle_type"],
               "status": a["status"], "status_reported_at": iso(a["status_reported_at"]),
               "age_minutes": round(age, 1), "fresh": fresh, "has_position": a.get("latitude") is not None,
               "source": SRC_SYSTEM}
        amb_rows.append(row)
        if a["status"] == "Available" and fresh:
            fresh_available.append(a)
    stale_amb = [r for r in amb_rows if not r["fresh"] and r["status"] in ("Available", "Assigned", "On Duty", "Returning")]
    # resources
    shortages, resources = [], []
    res_by_cat = defaultdict(float)
    for r in data.get("resources", []):
        age = minutes_between(now, r["reported_at"])
        fresh = _fresh(age, cfg.stale_resource_min)
        qty, mn = float(r["quantity_available"]), r.get("minimum_required")
        row = {"resource_id": r["resource_id"], "name": r["name"], "category": r["category"], "unit": r["unit"],
               "quantity_available": qty, "minimum_required": float(mn) if mn is not None else None,
               "location_label": r.get("location_label"), "fresh": fresh, "reported_at": iso(r["reported_at"]),
               "verified": bool(r.get("verified")), "source": SRC_VERIFIED if r.get("verified") else SRC_SYSTEM}
        resources.append(row)
        if fresh:
            res_by_cat[r["category"]] += qty
        kind = "out_of_stock" if qty == 0 else ("below_minimum" if mn is not None and qty < float(mn) else None)
        if kind:
            shortages.append({"kind": kind, "resource_id": r["resource_id"], "name": r["name"], "category": r["category"],
                              "quantity_available": qty, "minimum_required": row["minimum_required"], "unit": r["unit"],
                              "fresh": fresh, "source": SRC_SYSTEM,
                              "text": f"{r['name']}: {'none recorded' if kind == 'out_of_stock' else f'{qty:g} {r['unit']} against a minimum of {float(mn):g}'}"
                                      + ("" if fresh else " (record is outdated)")})
    demand_cats = Counter(c for q in open_reqs for c in q["categories"])
    for cat, kinds in SUPPLY_MAP.items():
        if demand_cats.get(cat) and not any(res_by_cat.get(k, 0) > 0 for k in kinds):
            shortages.append({"kind": "no_stock_recorded", "category": "/".join(kinds), "name": None, "fresh": None,
                              "source": SRC_INFERRED,
                              "text": f"{demand_cats[cat]} open request(s) mention '{cat}' but no current stock is recorded under {'/'.join(kinds)}. "
                                      "This may be a recording gap rather than a real shortage; verify."})
    # transfers
    pending, stalled = [], []
    for t in data.get("transfers", []):
        if t["status"] not in OPEN_TRANSFER:
            continue
        age = minutes_between(now, t["updated_at"])
        item = {"transfer_id": t["transfer_id"], "status": t["status"], "request_ref": t.get("request_ref"),
                "from_label": t.get("from_label"), "to_label": t.get("to_label"), "ambulance_id": t.get("ambulance_id"),
                "since_last_update_minutes": round(age, 1), "source": SRC_SYSTEM}
        pending.append(item)
        if t["status"] in EARLY_TRANSFER and age > cfg.transfer_stall_min:
            stalled.append(item)
    # --- gaps (always phrased as potential)
    gaps = []
    transport_reqs = [q for q in open_reqs if "medical_evacuation" in q["categories"] and not q["ambulance_dispatch_recorded"]]
    unack = [q for q in open_reqs if not q["medical_acknowledged"]]
    persons = sum(q["people_count_reported"] or 1 for q in transport_reqs)
    if transport_reqs:
        if not data.get("ambulances"):
            gaps.append({"kind": "ambulance_data_missing", "text": f"{len(transport_reqs)} open request(s) ask for an ambulance/hospital transfer, but no ambulances are registered in the system, so capacity cannot be assessed."})
        elif len(fresh_available) == 0:
            gaps.append({"kind": "ambulance_gap", "text": f"{len(transport_reqs)} open transport request(s) with no ambulance currently recorded as Available (fresh status)."})
        elif len(transport_reqs) > len(fresh_available):
            gaps.append({"kind": "ambulance_gap", "text": f"Potential ambulance gap: {len(transport_reqs)} open transport request(s) vs {len(fresh_available)} ambulance(s) recorded Available."})
        if not data.get("hospitals"):
            gaps.append({"kind": "hospital_data_missing", "text": "No hospitals are registered, so receiving capacity cannot be assessed."})
        elif fresh_n == 0:
            gaps.append({"kind": "hospital_capacity_unknown", "text": "No hospital has a fresh availability report; receiving capacity is unknown."})
        elif persons > fresh_beds:
            gaps.append({"kind": "bed_gap", "text": f"Potential bed gap: at least {persons} person(s) in open transport requests (minimum estimate; 1 per request when no count was given) vs {fresh_beds} beds in fresh hospital reports. Reported beds are not verified."})
    icu_reqs = [q for q in open_reqs if set(q["categories"]) & ICU_HINT]
    if icu_reqs and fresh_n and (fresh_icu + fresh_vent) == 0:
        gaps.append({"kind": "critical_care_gap", "text": f"{len(icu_reqs)} open request(s) mention breathing/consciousness/life-support terms, while fresh reports show no ICU beds or ventilators available."})
    if unack and not data.get("hospitals") and not data.get("ambulances"):
        gaps.append({"kind": "no_capacity_data", "text": "Open medical requests exist but no hospital or ambulance records are in the system."})
    return {
        "hospitals": {"registered": len(hospitals), "with_fresh_report": sum(1 for h in hospitals if h["fresh"]),
                      "without_any_report": no_report, "fresh_beds_available_reported": fresh_beds if fresh_n else None,
                      "fresh_icu_available_reported": fresh_icu if fresh_n else None,
                      "fresh_ventilators_available_reported": fresh_vent if fresh_n else None, "items": hospitals},
        "ambulances": {"registered": len(amb_rows), "by_status": dict(amb_counts),
                       "available_fresh": len(fresh_available), "stale_status_count": len(stale_amb), "items": amb_rows},
        "resources": {"registered": len(resources), "items": resources, "shortages": shortages},
        "gaps": gaps, "_fresh_available_ambulances": fresh_available, "_issues": issues,
        "transfers": {"pending": pending, "stalled": stalled},
    }


# ---------------------------------------------------------------- demand
def _demand(requests, cap, cfg):
    cells = {}
    for q in requests:
        if q["closed"] or not q["cell"]:
            continue
        c = cells.setdefault(q["cell"]["cell_id"], {"cell": q["cell"], "open_requests": 0, "urgent_review": 0,
                              "priority_review": 0, "routine_review": 0, "unacknowledged": 0, "delayed": 0,
                              "people_reported": 0, "categories": Counter(), "_refs": []})
        c["open_requests"] += 1
        c[q["review_level"]] = c.get(q["review_level"], 0) + 1
        c["unacknowledged"] += 0 if q["medical_acknowledged"] else 1
        c["delayed"] += 1 if q["delayed"] else 0
        c["people_reported"] += q["people_count_reported"] or 0
        c["categories"].update(q["categories"])
        c["_refs"].append(q["ref"])
    out = []
    for c in cells.values():
        amb = None
        pos = [a for a in cap["_fresh_available_ambulances"] if a.get("latitude") is not None]
        if pos:
            best = min(pos, key=lambda a: haversine_km(c["cell"]["lat"], c["cell"]["lon"], a["latitude"], a["longitude"]))
            amb = {"ambulance_id": best["ambulance_id"], "callsign": best["callsign"],
                   "straight_line_km": round(haversine_km(c["cell"]["lat"], c["cell"]["lon"], best["latitude"], best["longitude"]), 1),
                   "note": "Straight-line distance to cell centre; not a route or an ETA."}
        c["categories"] = dict(c["categories"])
        c["nearest_available_ambulance"] = amb
        c["request_refs"] = c.pop("_refs")
        out.append(c)
    out.sort(key=lambda c: (-c["urgent_review"], -c["open_requests"]))
    return out


# ---------------------------------------------------------------- coordination
def _coordination(data, requests):
    open_reqs = [q for q in requests if not q["closed"]]
    open_coord = [c for c in data.get("coordination", []) if c["status"] in OPEN_COORD]
    covered = defaultdict(set)
    for c in open_coord:
        if c.get("related_request_ref"):
            covered[c["to_department"]].add(c["related_request_ref"])
    groups = defaultdict(list)
    for q in open_reqs:
        for ctx in q["context"]:
            if ctx["category"] in COORD_MAP:
                groups[ctx["category"]].append(q)
    sugg = []
    for cat, qs in groups.items():
        dept, need = COORD_MAP[cat]
        refs = [q["ref"] for q in qs]
        uncovered = [r for r in refs if r not in covered[dept]]
        sugg.append({"department": dept, "need_type": need, "context_category": cat, "request_count": len(refs),
                     "uncovered_count": len(uncovered), "request_refs": refs[:50],
                     "already_requested": len(uncovered) == 0, "source": SRC_INFERRED,
                     "text": f"{len(refs)} open medical request(s) mention '{cat.replace('_', ' ')}' (victim-reported); "
                             + ("an open coordination request already covers them." if not uncovered else
                                f"{len(uncovered)} not yet covered by a coordination request to {dept}. Officer decides whether to ask.")})
    sugg.sort(key=lambda s: (s["already_requested"], -s["uncovered_count"]))
    other = Counter(q["assigned_department"] for q in open_reqs if q["assigned_department"] and q["assigned_department"].lower() != "medical")
    return {"suggestions": sugg, "open_requests": len(open_coord),
            "open_requests_by_department": dict(Counter(c["to_department"] for c in open_coord)),
            "awaiting_response": sum(1 for c in open_coord if c["status"] == "Open")}, other


# ---------------------------------------------------------------- main
def analyze(data, now, cfg, rules):
    requests, excluded = _build_requests(data, now, cfg, rules)
    open_reqs = [q for q in requests if not q["closed"]]
    cap = _capacity(data, requests, now, cfg)
    demand = _demand(requests, cap, cfg)
    coord, other_dept = _coordination(data, requests)
    delayed = [q for q in open_reqs if q["delayed"]]
    unresolved = [q for q in open_reqs if q["unresolved_long"]]
    unack = [q for q in open_reqs if not q["medical_acknowledged"]]
    by_cat = Counter(c for q in open_reqs for c in q["categories"])
    by_level = Counter(q["review_level"] for q in open_reqs)
    dup = [q for q in open_reqs if q["possible_duplicate_of"]]
    unreviewed_urgent = [q for q in open_reqs if q["review_level"] == "urgent_review" and not q["verification"]["officer_review"]]

    # data quality
    dq = []
    h, a, r = cap["hospitals"], cap["ambulances"], cap["resources"]
    if not h["registered"]:
        dq.append("No hospitals are registered in the system.")
    elif h["with_fresh_report"] == 0:
        dq.append("No hospital has a fresh availability report.")
    elif h["without_any_report"]:
        dq.append(f"{h['without_any_report']} hospital(s) have never reported availability.")
    if not a["registered"]:
        dq.append("No ambulances are registered in the system.")
    elif a["stale_status_count"]:
        dq.append(f"{a['stale_status_count']} ambulance status record(s) are outdated.")
    if not r["registered"]:
        dq.append("No medical resource stock is recorded.")
    dq.extend(cap["_issues"])
    if dup:
        dq.append(f"{len(dup)} open request(s) look like possible duplicates from the same reporter.")
    nl = [q for q in open_reqs if not q["location_known"]]
    if nl:
        dq.append(f"{len(nl)} open request(s) have no usable location.")
    if rules["approval_status"].upper().startswith("DRAFT"):
        dq.append("Flagging rules are a draft awaiting clinical governance approval.")

    # ranked priorities for officer review
    pri = []
    def add(score, kind, text, refs=None):
        pri.append({"score": score, "kind": kind, "text": text, "request_refs": (refs or [])[:25]})
    du = [q for q in delayed if q["review_level"] == "urgent_review"]
    if du:
        add(100, "delayed_urgent_flag", f"{len(du)} urgent-review request(s) have no recorded medical action past {int(cfg.ack_urgent_min)} min.", [q["ref"] for q in du])
    uu = [q for q in unreviewed_urgent if not q["delayed"]]
    if uu:
        add(90, "urgent_flag_unreviewed", f"{len(uu)} urgent-review flag(s) are awaiting officer review.", [q["ref"] for q in uu])
    for g in cap["gaps"]:
        add(80, g["kind"], g["text"])
    if cap["transfers"]["stalled"]:
        s = cap["transfers"]["stalled"]
        add(75, "stalled_transfer", f"{len(s)} transfer(s) have had no status update for over {int(cfg.transfer_stall_min)} min.")
    dp = [q for q in delayed if q["review_level"] != "urgent_review"]
    if dp:
        add(60, "delayed_request", f"{len(dp)} non-urgent request(s) have no recorded medical action past their threshold.", [q["ref"] for q in dp])
    for s in r["shortages"]:
        add(50 if s["kind"] != "no_stock_recorded" else 45, "resource_shortage", s["text"])
    for s in coord["suggestions"]:
        if not s["already_requested"]:
            add(40, "coordination_suggestion", f"Consider coordinating with {s['department']}: {s['text']}", s["request_refs"])
    if unresolved:
        add(30, "unresolved_long", f"{len(unresolved)} request(s) have been open longer than {cfg.unresolved_hours:g} h.", [q["ref"] for q in unresolved])
    pri.sort(key=lambda p: -p["score"])
    for i, p in enumerate(pri, 1):
        p["rank"] = i
        p["label"] = "For officer review"

    _strip = ("_fresh_available_ambulances", "_issues")
    cap_out = {k: v for k, v in cap.items() if k not in _strip}
    summary = {
        "generated_at": iso(now),
        "rules": {"version": rules["version"], "approval_status": rules["approval_status"]},
        "disclaimer": DISCLAIMER,
        "overview": {
            "open_flagged_requests": len(open_reqs), "by_review_level": dict(by_level),
            "pending_medical_acknowledgement": len(unack), "delayed": len(delayed),
            "unresolved_over_threshold": len(unresolved), "possible_duplicates": len(dup),
            "closed_flagged_requests": len(requests) - len(open_reqs), "requests_without_medical_indicator": excluded,
            "urgent_flags_awaiting_officer_review": len(unreviewed_urgent),
            "clinically_verified_flags": sum(1 for q in requests if q["verification"]["clinically_verified"]),
            "pending_transfers": len(cap["transfers"]["pending"]), "stalled_transfers": len(cap["transfers"]["stalled"]),
            "open_coordination_requests": coord["open_requests"],
            "people_reported_in_open_requests": sum(q["people_count_reported"] or 0 for q in open_reqs),
        },
        "requirements": {"by_category": dict(by_cat), "source": SRC_VICTIM},
        "demand": {"cells": demand, "cell_size_deg": cfg.grid_deg,
                   "note": "Locations are generalised to a grid cell. Exact positions need detail access."},
        "capacity": cap_out,
        "delayed_requests": [coarse_request(q) for q in delayed][:100],
        "unresolved_requests": [coarse_request(q) for q in unresolved][:100],
        "coordination": coord,
        "cross_department_inputs": {
            "rescue": {"connected": False, "note": "No rescue operational feed exists in this backend; trapped/access signals come only from victim text."},
            "food_resources": {"connected": False, "note": "No food/resources feed is connected."},
            "security": {"connected": False, "note": "No security feed is connected."},
            "medical_requests_assigned_to_other_departments": dict(other_dept)},
        "priorities": pri[:30],
        "data_quality": dq,
        "verification_legend": {SRC_VICTIM: "Stated by the reporter; unconfirmed.",
                                SRC_SYSTEM: "Entered in AEGIS records by an authorised user; not independently verified.",
                                SRC_VERIFIED: "Marked verified by an authorised officer.",
                                SRC_INFERRED: "Derived by approved keyword rules; needs human review."},
    }
    return {"summary": summary, "requests": requests}
