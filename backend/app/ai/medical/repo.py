"""Database access for Medical AI (psycopg, dict rows)."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ...db import get_connection


def new_id(prefix):
    return f"{prefix}-{uuid4().hex[:10].upper()}"


def ensure_medical_schema():
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "sql", "medical_schema.sql")
    with open(path, encoding="utf-8") as fh:
        sql = fh.read()
    with get_connection() as conn:
        conn.execute(sql)


def load_inputs(conn, cfg, now):
    since = now - timedelta(hours=cfg.lookback_hours)
    q = lambda sql, *a: conn.execute(sql, a).fetchall()
    lim = cfg.max_requests
    return {
        "incidents": q("SELECT * FROM incidents WHERE created_at >= %s ORDER BY created_at DESC LIMIT %s", since, lim),
        "sos": q("SELECT * FROM sos_requests WHERE created_at >= %s ORDER BY created_at DESC LIMIT %s", since, lim),
        "hospitals": q("SELECT * FROM medical_hospitals ORDER BY name"),
        "availability": q("SELECT DISTINCT ON (hospital_id) * FROM medical_hospital_availability ORDER BY hospital_id, reported_at DESC"),
        "ambulances": q("SELECT * FROM medical_ambulances ORDER BY callsign"),
        "resources": q("SELECT * FROM medical_resources ORDER BY name"),
        "transfers": q("SELECT * FROM medical_transfers WHERE status NOT IN ('Completed','Cancelled') OR updated_at >= %s", since),
        "field_updates": q("SELECT * FROM medical_field_updates WHERE created_at >= %s", since),
        "coordination": q("SELECT * FROM medical_coordination_requests WHERE status IN ('Open','Acknowledged','In Progress') OR created_at >= %s", since),
        "reviews": q("SELECT DISTINCT ON (request_ref) * FROM medical_ai_reviews ORDER BY request_ref, reviewed_at DESC"),
    }


def audit(conn, p, action, resource=None, detail=None):
    conn.execute("INSERT INTO medical_audit_log (user_id,user_role,action,resource,detail) VALUES (%s,%s,%s,%s,%s)",
                 (p.user_id, p.department_role or p.role, action, resource, json.dumps(detail or {})))


def latest_snapshot(conn):
    return conn.execute("SELECT * FROM medical_ai_snapshots ORDER BY generated_at DESC LIMIT 1").fetchone()
