"""Deterministic situation report built only from the analysis summary (no LLM)."""

def build_report(s):
    o, cap = s["overview"], s["capacity"]
    L = [f"AEGIS Medical situation report - generated {s['generated_at']}",
         "Decision support only; officers confirm every action. Source tags: [V]=victim-reported, [S]=system-recorded, [AI]=rule flag for review.", ""]
    L.append(f"DEMAND [V/AI]: {o['open_flagged_requests']} open request(s) flagged for medical review "
             f"({o['by_review_level'].get('urgent_review', 0)} urgent-review, {o['by_review_level'].get('priority_review', 0)} priority-review, "
             f"{o['by_review_level'].get('routine_review', 0)} routine-review). {o['pending_medical_acknowledgement']} have no recorded medical action; "
             f"{o['delayed']} are past the response-time threshold.")
    if s["requirements"]["by_category"]:
        L.append("Reported needs: " + ", ".join(f"{k} ({v})" for k, v in sorted(s["requirements"]["by_category"].items())) + ".")
    h, a = cap["hospitals"], cap["ambulances"]
    L += ["", "CAPACITY [S]:"]
    L.append(f"- Hospitals: {h['registered']} registered, {h['with_fresh_report']} with a fresh report. " +
             (f"Beds reported available (fresh only): {h['fresh_beds_available_reported']}." if h["fresh_beds_available_reported"] is not None else "Bed availability unknown (no fresh report)."))
    L.append(f"- Ambulances: {a['registered']} registered; status counts {a['by_status'] or 'none'}; {a['available_fresh']} Available with a fresh status.")
    L.append(f"- Resources: {cap['resources']['registered']} stock line(s); {len(cap['resources']['shortages'])} shortage flag(s).")
    L.append(f"- Transfers: {o['pending_transfers']} pending, {o['stalled_transfers']} without update beyond threshold.")
    if cap["gaps"]:
        L += ["", "POTENTIAL GAPS (verify):"] + [f"- {g['text']}" for g in cap["gaps"]]
    if s["priorities"]:
        L += ["", "COORDINATION PRIORITIES FOR OFFICER REVIEW:"] + [f"{p['rank']}. {p['text']}" for p in s["priorities"][:8]]
    if s["data_quality"]:
        L += ["", "DATA GAPS:"] + [f"- {d}" for d in s["data_quality"]]
    L += ["", "Dispatch or medical-team deployment is stated only where a backend record confirms it; none is implied here."]
    return "\n".join(L)
