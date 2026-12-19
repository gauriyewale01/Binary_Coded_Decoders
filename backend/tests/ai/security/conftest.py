import json, os, sys, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)

@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in list(os.environ):
        if k.startswith(("AEGIS_", "SECURITY_AI_", "AUTH_", "BEDROCK_")) or k == "ALLOWED_ORIGIN":
            monkeypatch.delenv(k, raising=False)


@pytest.fixture
def analyzer():
    from app.ai.security.services.analyzer import SecurityAIAnalyzer
    return SecurityAIAnalyzer(now_dt=NOW)


def report(i="R1", desc="road blocked by fallen tree", lat=20.005, lon=73.79, ts="2026-12-18T08:50:00Z",
           status="Pending", sev="Medium", addr="Godavari Bridge, Nashik", **kw):
    d = {"incident_id": i, "description": desc, "latitude": lat, "longitude": lon, "timestamp": ts,
         "status": status, "severity": sev, "address": addr}
    d.update(kw)
    return d


def claims(dept="security", role="officer", **kw):
    c = {"sub": "u-1", "custom:department": dept, "custom:departmentRole": role}
    c.update(kw)
    return c


def event(method="GET", path="/api/v1/security/ai/summary", c=None, body=None, headers=None):
    e = {"httpMethod": method, "path": path, "headers": headers if headers is not None else {"Authorization": "Bearer tok"},
         "requestContext": {"requestId": "req-1"}}
    if c is not None:
        e["requestContext"]["authorizer"] = {"claims": c}
    if body is not None:
        e["body"] = body if isinstance(body, str) else json.dumps(body)
    return e


class FakeAegis:
    """Local HTTP server standing in for the AEGIS backend. Paths/envelopes are ASSUMED contracts."""
    def __init__(self):
        self.routes, self.seen = {}, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.seen.append((self.path, self.headers.get("Authorization")))
                r = outer.routes.get(self.path)
                if r is None:
                    self.send_response(404); self.end_headers(); return
                code, body = r
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())
            def log_message(self, *a): pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


@pytest.fixture
def fake_aegis(monkeypatch):
    f = FakeAegis()
    monkeypatch.setenv("AEGIS_API_BASE_URL", f.url)
    yield f
    f.close()
