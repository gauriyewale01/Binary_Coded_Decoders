"""Orchestration: load -> analyse -> snapshot when data changed."""
import json
from datetime import datetime, timezone

from . import engine, repo
from .config import get_config
from .extraction import load_rules
from .report import build_report


def run_analysis(conn, now=None):
    cfg = get_config()
    now = now or datetime.now(timezone.utc)
    rules = load_rules(cfg.rules_file)
    data = repo.load_inputs(conn, cfg, now)
    res = engine.analyze(data, now, cfg, rules)
    res["fingerprint"] = engine.fingerprint(data)
    res["report_text"] = build_report(res["summary"])
    return res


def refresh(conn, trigger, who=None):
    """Compute analysis; persist a snapshot only if the underlying data changed."""
    res = run_analysis(conn)
    last = repo.latest_snapshot(conn)
    saved = False
    if not last or last["fingerprint"] != res["fingerprint"]:
        conn.execute(
            "INSERT INTO medical_ai_snapshots (trigger,fingerprint,summary,report_text,narrative_source,generated_by) "
            "VALUES (%s,%s,%s,%s,'deterministic',%s)",
            (trigger, res["fingerprint"], json.dumps(res["summary"], default=str), res["report_text"], who))
        saved = True
    res["snapshot_saved"] = saved
    return res


def refresh_quietly(trigger):
    """Used by background hooks; never raises."""
    try:
        from ...db import get_connection
        with get_connection() as conn:
            refresh(conn, trigger)
    except Exception:
        pass
