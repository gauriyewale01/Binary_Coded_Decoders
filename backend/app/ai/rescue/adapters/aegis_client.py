"""HTTP adapter for the existing AEGIS backend (/api/v1/...)."""
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


class AegisBackendError(RuntimeError):
    """Raised when the upstream AEGIS backend cannot be reached or returns invalid data."""
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class AegisBackendClient:
    def __init__(self, base_url: Optional[str] = None, timeout: int = 10):
        self.base_url = (base_url or os.getenv("AEGIS_API_BASE_URL", "")).rstrip("/")
        self.timeout = timeout

    def fetch_incidents(self, auth_header: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Fetch real incidents from GET /api/v1/incidents."""
        warnings: List[str] = []
        if not self.base_url:
            raise AegisBackendError("AEGIS_API_BASE_URL is not configured.", status_code=503)

        url = f"{self.base_url}/api/v1/incidents"
        headers = {"Accept": "application/json"}
        if auth_header:
            headers["Authorization"] = auth_header

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise AegisBackendError("Upstream AEGIS backend rejected authentication.", status_code=exc.code)
            raise AegisBackendError(f"Upstream AEGIS backend error (HTTP {exc.code}).", status_code=502)
        except urllib.error.URLError as exc:
            raise AegisBackendError(f"Cannot reach AEGIS backend at {self.base_url}: {exc.reason}", status_code=503)
        except json.JSONDecodeError:
            raise AegisBackendError("Upstream AEGIS backend returned invalid JSON.", status_code=502)

        if not isinstance(data, dict) or data.get("success") is False or not isinstance(data.get("incidents"), list):
            raise AegisBackendError("Upstream AEGIS backend response missing 'incidents' list.", status_code=502)

        # Documented pending backend integrations
        warnings.append("AEGIS v1 backend does not yet expose GET /api/v1/rescue/teams; team availability requires integration.")
        warnings.append("AEGIS v1 backend does not yet expose GET /api/v1/rescue/updates; operational updates require integration.")
        return data["incidents"], warnings
