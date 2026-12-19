"""Adapter tests against a local fake AEGIS server.

The paths/envelopes below are ASSUMED test fixtures, not the real AEGIS contract (which was not supplied).
"""
import json
import pytest
from tests.ai.security.conftest import claims, event, report
from app.ai.security.handlers.api_handler import lambda_handler

INC, TASKS, EVAC, SAT = "/incidents", "/security/tasks", "/evac", "/sat"


def configure(monkeypatch, **extra):
    monkeypatch.setenv("AEGIS_INCIDENTS_PATH", INC)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)


def call():
    r = lambda_handler(event(c=claims()))
    return r["statusCode"], json.loads(r["body"])


def test_live_summary_uses_backend_data_and_forwards_caller_token(fake_aegis, monkeypatch):
    configure(monkeypatch, AEGIS_SECURITY_TASKS_PATH=TASKS, AEGIS_EVACUATION_PATH=EVAC, AEGIS_SATELLITE_PATH=SAT)
    fake_aegis.routes[INC] = (200, {"data": [report("A", desc="people trapped need evacuation", sev="High")]})
    fake_aegis.routes[TASKS] = (200, [{"task_id": "T1", "status": "delayed"}])
    fake_aegis.routes[EVAC] = (200, {"items": []})
    fake_aegis.routes[SAT] = (200, {"results": [{"bbox_wgs84": [73.7, 19.9, 73.9, 20.1], "confidence": 0.9, "observed_at": "2026-12-18T06:00:00Z"}]})
    code, b = call()
    i = b["intelligence"]
    assert code == 200 and i["input_source"] == "aegis_backend" and i["total_incidents_analyzed"] == 1
    assert i["sources"]["victim_reports"] == {"status": "ok", "count": 1}
    assert i["sources"]["evacuation_notices"]["status"] == "empty" and i["sources"]["department_updates"]["status"] == "not_configured"
    assert any(d["type"] == "delayed_security_task" for d in i["delayed_requests"])
    assert all(a == "Bearer tok" for _, a in fake_aegis.seen) and len(fake_aegis.seen) == 4
    assert "client-supplied" not in i["situation_report"]


def test_empty_incident_list_is_reported_as_empty_not_safe(fake_aegis, monkeypatch):
    configure(monkeypatch)
    fake_aegis.routes[INC] = (200, [])
    code, b = call()
    assert code == 200 and b["intelligence"]["sources"]["victim_reports"]["status"] == "empty"
    assert "not indicate that conditions are safe" in b["intelligence"]["situation_report"]


def test_backend_errors_map_to_502_and_403(fake_aegis, monkeypatch):
    configure(monkeypatch)
    fake_aegis.routes[INC] = (500, {"err": "boom secret-stack"})
    code, b = call(); assert code == 502 and "secret" not in json.dumps(b)
    fake_aegis.routes[INC] = (403, {})
    assert call()[0] == 403
    fake_aegis.routes[INC] = (401, {})
    assert call()[0] == 403
    fake_aegis.routes[INC] = (200, b"<html>not json")
    assert call()[0] == 502
    fake_aegis.routes[INC] = (200, {"unexpected": 1})
    assert call()[0] == 502
    fake_aegis.routes[INC] = (200, "just a string")
    assert call()[0] == 502


def test_backend_unreachable_is_502(monkeypatch):
    configure(monkeypatch, AEGIS_API_BASE_URL="http://127.0.0.1:1", AEGIS_TIMEOUT_SECONDS="1")
    assert call()[0] == 502


def test_optional_source_failure_degrades_with_visible_status(fake_aegis, monkeypatch):
    configure(monkeypatch, AEGIS_EVACUATION_PATH=EVAC)
    fake_aegis.routes[INC] = (200, [report()])
    fake_aegis.routes[EVAC] = (500, {})
    code, b = call()
    assert code == 200 and b["intelligence"]["sources"]["evacuation_notices"]["status"] == "error"


def test_optional_source_forbidden_fails_whole_request(fake_aegis, monkeypatch):
    configure(monkeypatch, AEGIS_EVACUATION_PATH=EVAC)
    fake_aegis.routes[INC] = (200, [report()])
    fake_aegis.routes[EVAC] = (403, {})
    assert call()[0] == 403


def test_malformed_records_from_backend_do_not_crash(fake_aegis, monkeypatch):
    configure(monkeypatch)
    fake_aegis.routes[INC] = (200, [None, 5, {"incident_id": "X", "description": None, "latitude": "bad"}, report("OK")])
    code, b = call()
    assert code == 200 and b["intelligence"]["total_incidents_analyzed"] == 2 and b["intelligence"]["data_quality"]


def test_invalid_base_url_scheme_rejected(monkeypatch):
    monkeypatch.setenv("AEGIS_API_BASE_URL", "file:///etc/passwd"); configure(monkeypatch)
    code, _ = call()
    assert code == 500  # misconfiguration is an internal error, never fetched


def test_custom_response_envelope_keys(fake_aegis, monkeypatch):
    configure(monkeypatch, AEGIS_RESPONSE_LIST_KEYS="incidents")
    fake_aegis.routes[INC] = (200, {"incidents": [report()]})
    assert call()[1]["intelligence"]["total_incidents_analyzed"] == 1
