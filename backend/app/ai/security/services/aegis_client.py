"""Adapter to the existing AEGIS backend (read-only).

The AEGIS backend source was NOT supplied, so NO endpoint path is hard-coded. Each source is enabled by
setting its path env var. A source that is not configured is reported as `not_configured` — never as
a successful empty result. Requests are plain GETs that forward the caller's own Authorization header, so the
AEGIS backend applies its own department permissions (Security AI never uses a privileged service identity).

Replace the assumptions here (HTTP method, pagination, response envelope) with the real contracts.
"""
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from app.ai.security.services.auth import HttpError

# payload key -> (env var holding the path, required)
SOURCES = {
    "victim_reports": ("AEGIS_INCIDENTS_PATH", True),
    "security_updates": ("AEGIS_SECURITY_TASKS_PATH", False),
    "evacuation_notices": ("AEGIS_EVACUATION_PATH", False),
    "satellite_intelligence": ("AEGIS_SATELLITE_PATH", False),
    "department_updates": ("AEGIS_DEPT_UPDATES_PATH", False),
}


class AegisClient:
    def __init__(self, base_url: str, timeout: float = 5.0, max_bytes: int = 5_000_000):
        if urllib.parse.urlparse(base_url).scheme not in ("http", "https"):
            raise ValueError("AEGIS_API_BASE_URL must be http(s)")
        self.base, self.timeout, self.max_bytes = base_url.rstrip("/"), timeout, max_bytes
        self.list_keys = [k.strip() for k in os.getenv("AEGIS_RESPONSE_LIST_KEYS", "data,items,results").split(",") if k.strip()]

    @classmethod
    def from_env(cls) -> Optional["AegisClient"]:
        base = os.getenv("AEGIS_API_BASE_URL", "").strip()
        return cls(base, float(os.getenv("AEGIS_TIMEOUT_SECONDS", "5"))) if base else None

    def _get(self, path: str, auth_header: str) -> Any:
        req = urllib.request.Request(self.base + "/" + path.lstrip("/"), method="GET",
                                     headers={"Authorization": auth_header, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - scheme validated
                raw = resp.read(self.max_bytes + 1)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise HttpError(403, "AEGIS backend denied access for this user") from None
            raise HttpError(502, "AEGIS backend returned an error") from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
            raise HttpError(502, "AEGIS backend unavailable") from None
        if len(raw) > self.max_bytes:
            raise HttpError(502, "AEGIS backend response too large")
        try:
            return json.loads(raw)
        except ValueError:
            raise HttpError(502, "AEGIS backend returned invalid JSON") from None

    def _unwrap(self, data: Any) -> List[Any]:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in self.list_keys:
                if isinstance(data.get(k), list):
                    return data[k]
        raise HttpError(502, "Unexpected AEGIS response shape")

    def fetch_all(self, auth_header: str) -> Tuple[Dict[str, List[Any]], Dict[str, Any]]:
        payload: Dict[str, List[Any]] = {}
        status: Dict[str, Any] = {}
        for key, (env, required) in SOURCES.items():
            path = os.getenv(env, "").strip()
            if not path:
                if required:
                    raise HttpError(503, f"Security AI integration not configured: set {env}")
                status[key] = {"status": "not_configured", "env": env}
                continue
            try:
                items = self._unwrap(self._get(path, auth_header))
            except HttpError as e:
                if required or e.status == 403:
                    raise
                status[key] = {"status": "error", "detail": e.message}
                continue
            payload[key] = items
            status[key] = {"status": "ok" if items else "empty", "count": len(items)}
        return payload, status
