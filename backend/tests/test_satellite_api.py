"""Satellite API tests: validation (422), job persistence/pass-through and honesty."""
import json

import pytest

pytestmark = pytest.mark.usefixtures("clean_db")

ADMIN_EMAIL = "admin@aegis.test"
ADMIN_PASSWORD = "AdminPass123!"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(client):
    res = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return _bearer(res.json()["token"])


@pytest.fixture
def citizen_headers(client):
    res = client.post("/api/v1/auth/register", json={
        "name": "Satellite Citizen", "email": "satcit@example.com",
        "phone": "+91 98765 43210", "password": "Passw0rd!234", "accountType": "citizen",
    })
    assert res.status_code == 201, res.text
    return _bearer(res.json()["token"])


VALID_DATES = {
    "before_from": "2024-08-10", "before_to": "2024-08-20",
    "after_from": "2024-08-24", "after_to": "2024-08-30",
}


def _valid_payload(**overrides):
    payload = {
        "mode": "auto",
        "disaster_type": "wildfire",
        "region_name": "California test AOI",
        "aoi": {"type": "bbox", "bbox": [-121.0, 38.0, -120.0, 39.0]},
        "dates": dict(VALID_DATES),
    }
    payload.update(overrides)
    return payload


def test_satellite_requires_staff(client, admin_headers, citizen_headers):
    assert client.get("/api/v1/satellite/status").status_code == 401
    assert client.get("/api/v1/satellite/status", headers=citizen_headers).status_code == 403
    assert client.post("/api/v1/satellite/analyses", json=_valid_payload(), headers=citizen_headers).status_code == 403
    assert client.get("/api/v1/satellite/status", headers=admin_headers).status_code == 200


@pytest.mark.parametrize("payload", [
    _valid_payload(aoi={"bbox": [73.9, 19.9, 73.7, 20.1]}),
    _valid_payload(aoi={"bbox": [73.7, 20.1, 73.9, 19.9]}),
    _valid_payload(aoi={"bbox": [190.0, 10.0, 191.0, 11.0]}),
    _valid_payload(aoi={"bbox": [10.0, -95.0, 11.0, -94.0]}),
    _valid_payload(aoi={"bbox": [1, 2, 3]}),
    _valid_payload(aoi={"lat": 20.0}),
    _valid_payload(aoi={"lat": 20.0, "lon": 73.0, "radius_km": 0}),
    _valid_payload(aoi={"lat": 20.0, "lon": 73.0, "radius_km": 5000}),
    _valid_payload(aoi={"lat": 95.0, "lon": 73.0}),
    _valid_payload(aoi={"lat": 20.0, "lon": 200.0}),
    _valid_payload(aoi={"polygon": [[73.7, 19.9], [73.9, 19.9]]}),
    _valid_payload(aoi={"geojson": {"type": "Point", "coordinates": [73.8, 20.0]}, "bbox": [73, 19, 74, 20]}),
    _valid_payload(aoi={"geojson": {"type": "Circle", "coordinates": []}}),
    _valid_payload(aoi={}),
    _valid_payload(dates=None, rolling=None),
    _valid_payload(rolling={"recent_days": 7}),
    _valid_payload(dates={"before_from": "2024-08-20", "before_to": "2024-08-10",
                          "after_from": "2024-08-24", "after_to": "2024-08-30"}),
    _valid_payload(dates={"before_from": "2024-08-10", "before_to": "2024-08-25",
                          "after_from": "2024-08-24", "after_to": "2024-08-30"}),
    _valid_payload(dates={"before_from": "2024-08-10", "before_to": "2024-08-20",
                          "after_from": "2024-08-24", "after_to": "2099-01-01"}),
    _valid_payload(dates={"before_from": "2020-01-01", "before_to": "2021-12-31",
                          "after_from": "2024-08-24", "after_to": "2024-08-30"}),
    _valid_payload(disaster_type="meteor"),
    _valid_payload(mode="radar"),
    _valid_payload(rolling={"recent_days": 0}),
    _valid_payload(rolling={"reference_date": "2099-01-01"}),
])
def test_analysis_validation_returns_422(client, admin_headers, payload):
    res = client.post("/api/v1/satellite/analyses", json=payload, headers=admin_headers)
    assert res.status_code == 422, res.text
    assert "detail" in res.json()


def test_missing_credentials_returns_400(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.satellite._credentials_configured", lambda: False)
    res = client.post("/api/v1/satellite/analyses", json=_valid_payload(), headers=admin_headers)
    assert res.status_code == 400
    assert "credentials" in res.json()["detail"].lower()


def test_job_persistence_and_pipeline_command(client, admin_headers, monkeypatch, tmp_path):
    import app.satellite as sat

    captured = []

    def fake_run_job(job_id, request):
        captured.append((job_id, request))
        with sat.get_connection() as conn:
            conn.execute(
                "UPDATE satellite_analysis_jobs SET status='completed', result_json=%s::jsonb, completed_at=NOW() WHERE job_id=%s",
                (json.dumps({"sensor_used": "sentinel-2", "disaster_type": request["disaster_type"]}), job_id),
            )

    monkeypatch.setattr(sat, "_credentials_configured", lambda: True)
    monkeypatch.setattr(sat, "_run_job", fake_run_job)
    monkeypatch.setattr(sat, "JOBS_DIR", tmp_path / "jobs")

    res = client.post("/api/v1/satellite/analyses", json=_valid_payload(), headers=admin_headers)
    assert res.status_code == 202, res.text
    job = res.json()["job"]
    assert job["region_name"] == "California test AOI"
    assert job["disaster_type"] == "wildfire"
    assert job["aoi_json"]["bbox"] == [-121.0, 38.0, -120.0, 39.0]
    assert job["dates_json"]["after_to"] == "2024-08-30"
    assert job["rolling"] is False
    assert captured and captured[0][0] == job["job_id"]
    request = captured[0][1]
    assert request["aoi"]["type"] == "bbox" and request["dates"]["before_from"] == "2024-08-10"

    command = sat.build_pipeline_command(job["job_id"], request)
    assert "--disaster" in command and "wildfire" in command
    assert "--region-name" in command and "California test AOI" in command
    assert "--mode" in command and "auto" in command
    assert "--before-from" in command and "2024-08-10" in command
    assert "--bbox" in command and "-121.0,38.0,-120.0,39.0" in command

    listed = client.get("/api/v1/satellite/analyses", headers=admin_headers).json()["jobs"]
    assert listed[0]["job_id"] == job["job_id"]
    assert listed[0]["disaster_type"] == "wildfire"
    detail = client.get(f"/api/v1/satellite/analyses/{job['job_id']}", headers=admin_headers).json()["job"]
    assert detail["region_name"] == "California test AOI"
    assert detail["result_json"]["sensor_used"] == "sentinel-2"

    # Point + rolling job passes through with computed windows and rolling flag
    point_payload = _valid_payload(
        disaster_type="drought", region_name=None,
        aoi={"type": "point", "lat": 34.1, "lon": -118.3, "radius_km": 15},
        dates=None, rolling={"recent_days": 5, "baseline_days": 14, "gap_days": 2},
    )
    res2 = client.post("/api/v1/satellite/analyses", json=point_payload, headers=admin_headers)
    assert res2.status_code == 202, res2.text
    job2 = res2.json()["job"]
    assert job2["rolling"] is True
    assert job2["disaster_type"] == "drought"
    assert job2["region_name"].startswith("Custom AOI")
    assert job2["aoi_json"]["type"] == "point"
    assert job2["dates_json"]["before_from"] < job2["dates_json"]["before_to"] < job2["dates_json"]["after_from"]
    request2 = captured[1][1]
    cmd2 = sat.build_pipeline_command(job2["job_id"], request2)
    assert "--rolling" in cmd2 and "--lat" in cmd2 and "--radius-km" in cmd2
    assert "--disaster" in cmd2 and "drought" in cmd2

    # Polygon job writes a GeoJSON file and passes --aoi-file
    poly_payload = _valid_payload(
        aoi={"type": "polygon", "polygon": [[73.7, 19.9], [73.9, 19.9], [73.9, 20.1], [73.7, 20.1]]},
    )
    res3 = client.post("/api/v1/satellite/analyses", json=poly_payload, headers=admin_headers)
    assert res3.status_code == 202, res3.text
    job3 = res3.json()["job"]
    cmd3 = sat.build_pipeline_command(job3["job_id"], captured[2][1])
    assert "--aoi-file" in cmd3
    aoi_file = cmd3[cmd3.index("--aoi-file") + 1]
    geojson = json.loads(open(aoi_file, encoding="utf-8").read())
    assert geojson["geometry"]["type"] == "Polygon"


def test_active_job_conflict(client, admin_headers, monkeypatch):
    import app.satellite as sat

    def noop_run_job(job_id, request):
        return None

    monkeypatch.setattr(sat, "_credentials_configured", lambda: True)
    monkeypatch.setattr(sat, "_run_job", noop_run_job)
    first = client.post("/api/v1/satellite/analyses", json=_valid_payload(), headers=admin_headers)
    assert first.status_code == 202
    second = client.post("/api/v1/satellite/analyses", json=_valid_payload(), headers=admin_headers)
    assert second.status_code == 409


def test_status_has_no_hardcoded_location_or_sample(client, admin_headers, monkeypatch):
    res = client.get("/api/v1/satellite/status", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert "Nashik" not in json.dumps(body)
    assert "sample_preview_available" not in body
    for disaster in ("flood", "wildfire", "drought", "landslide", "cyclone"):
        assert disaster in body["supported_disasters"]
    assert body["supported_modes"] == ["auto", "sentinel2", "sentinel1"]
    # Unknown/sample assets are not served as current output
    assert client.get("/api/v1/satellite/imagery/not_a_file.png", headers=admin_headers).status_code == 404
    assert client.get("/api/v1/satellite/imagery/change_map.png", headers=admin_headers).status_code in (200, 404)
