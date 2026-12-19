"""Satellite monitoring API — any AOI, any dates, any supported disaster type.

Each job carries its own AOI (bbox, point+radius_km, polygon or GeoJSON),
date windows (fixed before/after or rolling 'recent' anchored at today) and
disaster type. The pipeline subprocess receives those as CLI arguments; no
location or date is hardcoded in the backend.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from .auth import Principal, assert_staff, current_principal
from .db import get_connection

router = APIRouter(prefix="/api/v1/satellite", tags=["Satellite monitoring"])
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SATELLITE_ROOT = PROJECT_ROOT / "satellite"
PIPELINE = SATELLITE_ROOT / "run_pipeline.py"
OUTPUTS = SATELLITE_ROOT / "outputs"
JOBS_DIR = OUTPUTS / "jobs"

SUPPORTED_DISASTERS = ("flood", "wildfire", "drought", "landslide", "cyclone")
SUPPORTED_MODES = ("auto", "sentinel2", "sentinel1")
MAX_WINDOW_SPAN_DAYS = 366
SUPPORTED_GEOMETRY_TYPES = (
    "Point", "MultiPoint", "LineString", "MultiLineString",
    "Polygon", "MultiPolygon",
)
ALLOWED_ASSETS = {
    "change_map.png", "metadata.json", "before_preview.png", "after_preview.png",
    "potential_new_flood.tif", "potential_new_water.tif",
    "s1_change_db.tif", "s1_before_vv_db.tif", "s1_after_vv_db.tif",
    "ndwi_before.tif", "ndwi_after.tif", "ndwi_change.tif",
    "dnbr_change.tif", "potential_burn.tif",
    "ndvi_change.tif", "potential_drought_stress.tif",
    "potential_landslide.tif", "potential_cyclone_impact.tif",
}


# ---------------------------------------------------------------------------
# validation helpers
# ---------------------------------------------------------------------------
def _validate_lon(value: Any, label: str = "longitude") -> float:
    try:
        lon = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number in [-180, 180].") from None
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"{label}={value!r} is outside [-180, 180].")
    return lon


def _validate_lat(value: Any, label: str = "latitude") -> float:
    try:
        lat = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number in [-90, 90].") from None
    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise ValueError(f"{label}={value!r} is outside [-90, 90].")
    return lat


def _validate_bbox(parts) -> List[float]:
    if not isinstance(parts, (list, tuple)) or len(parts) != 4:
        raise ValueError("bbox must be four numbers: [west, south, east, north].")
    west = _validate_lon(parts[0], "west")
    south = _validate_lat(parts[1], "south")
    east = _validate_lon(parts[2], "east")
    north = _validate_lat(parts[3], "north")
    if not west < east:
        raise ValueError("bbox must satisfy west < east.")
    if not south < north:
        raise ValueError("bbox must satisfy south < north.")
    return [west, south, east, north]


def _validate_polygon(points) -> List[List[float]]:
    if not isinstance(points, (list, tuple)) or len(points) < 3:
        raise ValueError("polygon needs at least 3 [longitude, latitude] vertices.")
    cleaned: List[List[float]] = []
    for index, point in enumerate(points):
        if isinstance(point, dict):
            point = [point.get("lon", point.get("lng")), point.get("lat")]
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ValueError(f"polygon vertex {index} must be [longitude, latitude].")
        cleaned.append([
            _validate_lon(point[0], f"polygon vertex {index} longitude"),
            _validate_lat(point[1], f"polygon vertex {index} latitude"),
        ])
    return cleaned


def _extract_geojson_coords(geom: Any) -> List[List[float]]:
    if not isinstance(geom, dict):
        raise ValueError("GeoJSON geometry must be an object.")
    gtype = geom.get("type")
    coords = geom.get("coordinates", [])
    if gtype == "Point":
        pts = [coords]
    elif gtype in ("LineString", "MultiPoint"):
        pts = list(coords)
    elif gtype in ("Polygon", "MultiLineString"):
        pts = [pt for ring in coords for pt in ring]
    elif gtype == "MultiPolygon":
        pts = [pt for poly in coords for ring in poly for pt in ring]
    else:
        raise ValueError(
            f"Unsupported GeoJSON geometry type {gtype!r}; use one of: {', '.join(SUPPORTED_GEOMETRY_TYPES)}."
        )
    if not pts:
        raise ValueError("GeoJSON geometry contains no coordinates.")
    return pts


def _validate_geojson_bbox(data: Any) -> List[float]:
    if not isinstance(data, dict):
        raise ValueError("GeoJSON must be a JSON object.")
    dtype = data.get("type")
    if dtype == "FeatureCollection":
        features = data.get("features") or []
        if not isinstance(features, list) or not features:
            raise ValueError("GeoJSON FeatureCollection has no features.")
        pts: List[Any] = []
        for feature in features:
            if not isinstance(feature, dict) or not feature.get("geometry"):
                raise ValueError("Every GeoJSON feature must have a geometry.")
            pts.extend(_extract_geojson_coords(feature["geometry"]))
    elif dtype == "Feature":
        if not data.get("geometry"):
            raise ValueError("GeoJSON Feature has no geometry.")
        pts = _extract_geojson_coords(data["geometry"])
    else:
        pts = _extract_geojson_coords(data)
    lons, lats = [], []
    for point in pts:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ValueError("GeoJSON coordinates must be [longitude, latitude] pairs.")
        lons.append(_validate_lon(point[0]))
        lats.append(_validate_lat(point[1]))
    return _validate_bbox([min(lons), min(lats), max(lons), max(lats)])


def _parse_date(name: str, value: Any) -> date:
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        raise ValueError(f"{name}={value!r} is not a valid YYYY-MM-DD date.") from None


def _validate_windows(before_from: str, before_to: str, after_from: str, after_to: str) -> Dict[str, str]:
    parsed = {
        "BEFORE_FROM": _parse_date("before_from", before_from),
        "BEFORE_TO": _parse_date("before_to", before_to),
        "AFTER_FROM": _parse_date("after_from", after_from),
        "AFTER_TO": _parse_date("after_to", after_to),
    }
    if parsed["BEFORE_FROM"] > parsed["BEFORE_TO"]:
        raise ValueError("before_from must be on or before before_to.")
    if parsed["AFTER_FROM"] > parsed["AFTER_TO"]:
        raise ValueError("after_from must be on or before after_to.")
    if parsed["BEFORE_TO"] >= parsed["AFTER_FROM"]:
        raise ValueError(
            "The pre-event window must end before the post-event window starts "
            f"(before_to={parsed['BEFORE_TO']}, after_from={parsed['AFTER_FROM']})."
        )
    today = date.today()
    if parsed["AFTER_TO"] > today:
        raise ValueError(f"after_to ({parsed['AFTER_TO']}) is in the future (today is {today}).")
    before_span = (parsed["BEFORE_TO"] - parsed["BEFORE_FROM"]).days + 1
    after_span = (parsed["AFTER_TO"] - parsed["AFTER_FROM"]).days + 1
    if before_span > MAX_WINDOW_SPAN_DAYS:
        raise ValueError(
            f"Pre-event window spans {before_span} days; the maximum is {MAX_WINDOW_SPAN_DAYS} days."
        )
    if after_span > MAX_WINDOW_SPAN_DAYS:
        raise ValueError(
            f"Post-event window spans {after_span} days; the maximum is {MAX_WINDOW_SPAN_DAYS} days."
        )
    return {key.lower(): parsed[key].isoformat() for key in parsed}


# ---------------------------------------------------------------------------
# request schema
# ---------------------------------------------------------------------------
class AoiInput(BaseModel):
    type: Optional[str] = Field(default=None, description="bbox | point | polygon | geojson")
    bbox: Optional[List[float]] = Field(default=None, description="[west, south, east, north] in WGS84 degrees")
    lat: Optional[float] = None
    lon: Optional[float] = None
    radius_km: Optional[float] = None
    polygon: Optional[List[List[float]]] = Field(default=None, description="[[lon, lat], ...] vertices")
    geojson: Optional[Dict[str, Any]] = Field(default=None, description="GeoJSON geometry, Feature or FeatureCollection")
    normalized: Optional[Dict[str, Any]] = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _validate(self):
        kinds = []
        if self.bbox is not None:
            kinds.append("bbox")
        if self.lat is not None or self.lon is not None:
            kinds.append("point")
        if self.polygon is not None:
            kinds.append("polygon")
        if self.geojson is not None:
            kinds.append("geojson")
        if len(kinds) != 1:
            raise ValueError(
                "aoi must contain exactly one of: bbox, lat+lon (optional radius_km), polygon, or geojson."
            )
        kind = kinds[0]
        if self.type and self.type.lower() != kind:
            raise ValueError(f"aoi.type={self.type!r} does not match the supplied {kind} fields.")
        if kind == "bbox":
            bbox = _validate_bbox(self.bbox)
            self.normalized = {"type": "bbox", "bbox": bbox}
        elif kind == "point":
            if self.lat is None or self.lon is None:
                raise ValueError("Point AOI needs both lat and lon.")
            lat = _validate_lat(self.lat, "lat")
            lon = _validate_lon(self.lon, "lon")
            radius = 10.0 if self.radius_km is None else float(self.radius_km)
            if not math.isfinite(radius) or radius <= 0 or radius > 1000:
                raise ValueError("radius_km must be greater than 0 and at most 1000.")
            dlat = radius / 111.32
            cos_lat = max(math.cos(math.radians(lat)), 1e-6)
            dlon = radius / (111.32 * cos_lat)
            if lat - dlat < -90 or lat + dlat > 90:
                raise ValueError("radius_km is too large for this latitude.")
            bbox = _validate_bbox([
                max(-180.0, lon - dlon), max(-90.0, lat - dlat),
                min(180.0, lon + dlon), min(90.0, lat + dlat),
            ])
            self.normalized = {"type": "point", "lat": lat, "lon": lon, "radius_km": radius, "bbox": bbox}
        elif kind == "polygon":
            points = _validate_polygon(self.polygon)
            lons = [p[0] for p in points]
            lats = [p[1] for p in points]
            bbox = _validate_bbox([min(lons), min(lats), max(lons), max(lats)])
            self.normalized = {"type": "polygon", "polygon": points, "bbox": bbox}
        else:
            bbox = _validate_geojson_bbox(self.geojson)
            self.normalized = {"type": "geojson", "geojson": self.geojson, "bbox": bbox}
        return self


class DatesInput(BaseModel):
    before_from: str
    before_to: str
    after_from: str
    after_to: str
    normalized: Optional[Dict[str, str]] = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _validate(self):
        self.normalized = _validate_windows(
            self.before_from, self.before_to, self.after_from, self.after_to
        )
        return self


class RollingInput(BaseModel):
    recent_days: int = Field(default=7, ge=1, le=365, description="Post-event window length in days ending today")
    baseline_days: int = Field(default=21, ge=1, le=366, description="Baseline window length in days")
    gap_days: int = Field(default=2, ge=0, le=90, description="Gap days between the two windows")
    reference_date: Optional[str] = Field(default=None, description="Anchor date YYYY-MM-DD (default today)")
    normalized: Optional[Dict[str, Any]] = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _validate(self):
        reference = date.today()
        if self.reference_date:
            reference = _parse_date("reference_date", self.reference_date)
            if reference > date.today():
                raise ValueError(f"reference_date ({reference}) cannot be in the future.")
        after_to = reference
        after_from = after_to - timedelta(days=self.recent_days - 1)
        before_to = after_from - timedelta(days=self.gap_days + 1)
        before_from = before_to - timedelta(days=self.baseline_days - 1)
        if not (before_from <= before_to < after_from <= after_to):
            raise ValueError("Computed rolling windows are invalid or overlapping.")
        self.normalized = {
            "recent_days": self.recent_days,
            "baseline_days": self.baseline_days,
            "gap_days": self.gap_days,
            "reference_date": reference.isoformat(),
            "windows": {
                "before_from": before_from.isoformat(),
                "before_to": before_to.isoformat(),
                "after_from": after_from.isoformat(),
                "after_to": after_to.isoformat(),
            },
        }
        return self


class AnalysisRequest(BaseModel):
    mode: str = Field(default="auto", pattern="^(auto|sentinel1|sentinel2)$")
    disaster_type: str = Field(default="flood")
    region_name: Optional[str] = Field(default=None, max_length=120)
    aoi: AoiInput
    dates: Optional[DatesInput] = None
    rolling: Optional[RollingInput | bool] = None

    @model_validator(mode="after")
    def _validate_request(self):
        if self.disaster_type not in SUPPORTED_DISASTERS:
            raise ValueError(
                f"Unsupported disaster_type {self.disaster_type!r}; use one of: {', '.join(SUPPORTED_DISASTERS)}."
            )
        if self.rolling is True:
            self.rolling = RollingInput()
        elif self.rolling is False:
            self.rolling = None
        if self.dates is not None and self.rolling is not None:
            raise ValueError("Provide either dates or rolling, not both.")
        if self.dates is None and self.rolling is None:
            raise ValueError(
                "Provide either dates (before_from/before_to/after_from/after_to) or rolling (true or {recent_days, baseline_days, gap_days})."
            )
        if self.region_name is not None:
            self.region_name = self.region_name.strip() or None
        return self


def _region_label(request: Dict[str, Any]) -> str:
    if request.get("region_name"):
        return request["region_name"]
    bbox = (request.get("aoi") or {}).get("bbox") or [0, 0, 0, 0]
    center_lon = (bbox[0] + bbox[2]) / 2.0
    center_lat = (bbox[1] + bbox[3]) / 2.0
    return f"Custom AOI ({center_lat:.4f}, {center_lon:.4f})"


def normalized_request(payload: AnalysisRequest) -> Dict[str, Any]:
    return {
        "mode": payload.mode,
        "disaster_type": payload.disaster_type,
        "region_name": _region_label({
            "region_name": payload.region_name,
            "aoi": payload.aoi.normalized,
        }),
        "aoi": payload.aoi.normalized,
        "dates": payload.dates.normalized if payload.dates else None,
        "rolling": payload.rolling.normalized if isinstance(payload.rolling, RollingInput) else None,
    }


# ---------------------------------------------------------------------------
# environment / configuration
# ---------------------------------------------------------------------------
def _satellite_env() -> Dict[str, str]:
    values: Dict[str, str] = {}
    env_path = SATELLITE_ROOT / ".env"
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
        except OSError:
            pass
    for key in ("CDSE_CLIENT_ID", "CDSE_CLIENT_SECRET", "REGION_NAME", "DISASTER_TYPE",
                "ROLLING_DATES", "ROLLING_RECENT_DAYS", "ROLLING_BASELINE_DAYS", "ROLLING_GAP_DAYS"):
        if not values.get(key) and os.getenv(key):
            values[key] = os.getenv(key, "").strip()
    return values


def _credentials_configured() -> bool:
    values = _satellite_env()
    client_id = values.get("CDSE_CLIENT_ID", "").strip()
    client_secret = values.get("CDSE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return False
    if client_id.upper().startswith("YOUR_") or client_secret.upper().startswith("YOUR_"):
        return False
    return True


# Backwards-compatible alias
_is_configured = _credentials_configured


def _public_defaults() -> Dict[str, Any]:
    values = _satellite_env()
    defaults: Dict[str, Any] = {}
    disaster = values.get("DISASTER_TYPE", "").strip().lower()
    if disaster in SUPPORTED_DISASTERS:
        defaults["disaster_type"] = disaster
    if values.get("REGION_NAME", "").strip():
        defaults["region_name"] = values["REGION_NAME"].strip()
    rolling = values.get("ROLLING_DATES", "").strip().lower() in ("true", "1", "yes", "on")
    defaults["rolling_default"] = rolling
    for key, out in (("ROLLING_RECENT_DAYS", "recent_days"), ("ROLLING_BASELINE_DAYS", "baseline_days"), ("ROLLING_GAP_DAYS", "gap_days")):
        raw = values.get(key, "").strip()
        if raw.isdigit():
            defaults[out] = int(raw)
    return defaults


def _latest_result():
    path = OUTPUTS / "latest_run.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _latest_metadata() -> Optional[Dict[str, Any]]:
    processed = _latest_processed_dir()
    if not processed:
        return None
    meta = processed / "metadata.json"
    if not meta.is_file():
        return None
    try:
        return json.loads(meta.read_text(encoding="utf-8"))
    except Exception:
        return None


def _compute_severity(disaster_type: Optional[str], result: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(result, dict):
        return None
    try:
        import importlib.util

        module_path = SATELLITE_ROOT / "src" / "severity.py"
        spec = importlib.util.spec_from_file_location("aegis_satellite_severity", module_path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.compute_severity(disaster_type or "flood", result)
    except Exception:
        return None


def _latest_processed_dir() -> Optional[Path]:
    latest = _latest_result() or {}
    processed = latest.get("processed_dir")
    if processed:
        candidate = (SATELLITE_ROOT / processed).resolve()
        try:
            candidate.relative_to(SATELLITE_ROOT.resolve())
        except ValueError:
            candidate = None
        if candidate and candidate.is_dir():
            return candidate
    return None


def _row(row):
    if not row:
        return None
    data = dict(row)
    for key in ("created_at", "started_at", "completed_at"):
        if data.get(key):
            data[key] = data[key].isoformat()
    for key in ("result_json", "aoi_json", "dates_json", "request_json"):
        value = data.get(key)
        if isinstance(value, str):
            try:
                data[key] = json.loads(value)
            except Exception:
                pass
    if isinstance(data.get("result_json"), dict):
        rj = data["result_json"]
        analysis = rj.get("result") if isinstance(rj.get("result"), dict) else rj
        if not rj.get("severity"):
            sev = _compute_severity(data.get("disaster_type") or rj.get("disaster_type"), analysis)
            if sev:
                rj["severity"] = sev
    return data


# ---------------------------------------------------------------------------
# job execution
# ---------------------------------------------------------------------------
def _aoi_file_for_job(job_id: str, aoi: Dict[str, Any]) -> str:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    path = JOBS_DIR / f"{job_id}.geojson"
    kind = aoi.get("type")
    if kind == "polygon":
        ring = list(aoi["polygon"])
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        payload = {
            "type": "Feature",
            "properties": {},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }
    elif kind == "geojson":
        payload = aoi["geojson"]
    else:
        raise ValueError(f"AOI type {kind!r} does not need a GeoJSON file.")
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def build_pipeline_command(job_id: str, request: Dict[str, Any]) -> List[str]:
    """Build the run_pipeline.py command line from a normalized job request."""
    cmd = [
        sys.executable, str(PIPELINE),
        "--mode", str(request.get("mode", "auto")),
        "--disaster", str(request.get("disaster_type", "flood")),
        "--region-name", _region_label(request),
    ]
    aoi = request.get("aoi") or {}
    kind = aoi.get("type")
    if kind == "bbox":
        bbox = aoi["bbox"]
        cmd += ["--bbox", ",".join(str(v) for v in bbox)]
    elif kind == "point":
        cmd += [
            "--lat", str(aoi["lat"]), "--lon", str(aoi["lon"]),
            "--radius-km", str(aoi.get("radius_km", 10.0)),
        ]
    elif kind in ("polygon", "geojson"):
        cmd += ["--aoi-file", _aoi_file_for_job(job_id, aoi)]
    else:
        raise ValueError("Job request has no valid AOI.")

    if request.get("rolling"):
        rolling = request["rolling"]
        cmd += [
            "--rolling",
            "--rolling-recent-days", str(rolling.get("recent_days", 7)),
            "--rolling-baseline-days", str(rolling.get("baseline_days", 21)),
            "--rolling-gap-days", str(rolling.get("gap_days", 2)),
        ]
        if rolling.get("reference_date"):
            cmd += ["--reference-date", str(rolling["reference_date"])]
    elif request.get("dates"):
        dates = request["dates"]
        cmd += [
            "--before-from", str(dates["before_from"]),
            "--before-to", str(dates["before_to"]),
            "--after-from", str(dates["after_from"]),
            "--after-to", str(dates["after_to"]),
        ]
    else:
        raise ValueError("Job request has neither dates nor rolling windows.")
    return cmd


def _run_job(job_id: str, request: Dict[str, Any]):
    try:
        with get_connection() as conn:
            conn.execute(
                "UPDATE satellite_analysis_jobs SET status='running', started_at=NOW() WHERE job_id=%s",
                (job_id,),
            )
        if not PIPELINE.exists():
            raise RuntimeError("Satellite pipeline files are missing from the package.")
        if not _credentials_configured():
            raise RuntimeError(
                "Copernicus credentials are missing. Copy .env.example to satellite/.env "
                "and set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET."
            )
        command = build_pipeline_command(job_id, request)
        proc = subprocess.run(
            command, cwd=str(SATELLITE_ROOT), capture_output=True, text=True, timeout=60 * 60,
        )
        log = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if len(log) > 60000:
            log = log[-60000:]
        if proc.returncode != 0:
            raise RuntimeError(log[-5000:] or f"Satellite process exited with code {proc.returncode}")
        result = _latest_result() or {}
        result = dict(result)
        result["job_id"] = job_id
        result["disaster_type"] = request.get("disaster_type")
        result["region_name"] = _region_label(request)
        if not result.get("severity"):
            sev = _compute_severity(request.get("disaster_type"), result.get("result") or result)
            if sev:
                result["severity"] = sev
        with get_connection() as conn:
            conn.execute(
                "UPDATE satellite_analysis_jobs SET status='completed', log_text=%s, "
                "result_json=%s::jsonb, completed_at=NOW() WHERE job_id=%s",
                (log, json.dumps(result), job_id),
            )
    except Exception as exc:
        with get_connection() as conn:
            conn.execute(
                "UPDATE satellite_analysis_jobs SET status='failed', error_message=%s, "
                "completed_at=NOW() WHERE job_id=%s",
                (str(exc)[:5000], job_id),
            )


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------
@router.get("/status")
def satellite_status(principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    latest = _latest_result()
    processed = _latest_processed_dir()
    metadata = _latest_metadata()
    latest_run = dict(latest) if isinstance(latest, dict) else None
    analysis = None
    if latest_run:
        if not latest_run.get("result"):
            latest_run["result"] = (metadata or {}).get("analysis")
        analysis = latest_run.get("result")
        if not latest_run.get("acquisition_dates"):
            latest_run["acquisition_dates"] = (metadata or {}).get("acquisition_dates")
        if not latest_run.get("severity"):
            sev = _compute_severity(latest_run.get("disaster_type"), analysis) or (metadata or {}).get("severity")
            if sev:
                latest_run["severity"] = sev
    elif metadata:
        analysis = metadata.get("analysis")
    severity = (latest_run or {}).get("severity") or (metadata or {}).get("severity") or _compute_severity(
        (metadata or {}).get("disaster_type") or (latest_run or {}).get("disaster_type"), analysis
    )
    return {
        "success": True,
        "engine_available": PIPELINE.exists(),
        "configured": _credentials_configured(),
        "credentials_configured": _credentials_configured(),
        "latest_run": latest_run,
        "analysis": analysis,
        "severity": severity,
        "acquisition_dates": (latest_run or {}).get("acquisition_dates") or (metadata or {}).get("acquisition_dates"),
        "latest_map_available": bool(processed and (processed / "change_map.png").is_file()),
        "before_preview_available": bool(processed and (processed / "before_preview.png").is_file()),
        "after_preview_available": bool(processed and (processed / "after_preview.png").is_file()),
        "supported_disasters": list(SUPPORTED_DISASTERS),
        "supported_modes": list(SUPPORTED_MODES),
        "defaults": _public_defaults(),
        "warning": "Satellite observations are preliminary indicators and require field verification.",
    }


@router.post("/analyses", status_code=202)
def start_analysis(
    payload: AnalysisRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(current_principal),
):
    assert_staff(principal)
    if not PIPELINE.exists():
        raise HTTPException(503, "Satellite engine is not installed.")
    if not _credentials_configured():
        raise HTTPException(
            400,
            "Copernicus credentials are not configured. Copy .env.example to satellite/.env "
            "and set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET first.",
        )
    request = normalized_request(payload)
    job_id = f"SAT-{uuid4().hex[:10].upper()}"
    rolling = request.get("rolling")
    dates = request.get("dates")
    dates_json = dates or (rolling or {}).get("windows")
    try:
        with get_connection() as conn:
            active = conn.execute(
                "SELECT job_id FROM satellite_analysis_jobs WHERE status IN ('queued','running') "
                "ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
            if active:
                raise HTTPException(409, f"A satellite analysis is already {active['job_id']}. Wait for it to finish.")
            row = conn.execute(
                "INSERT INTO satellite_analysis_jobs("
                "job_id, mode, status, requested_by, region_name, disaster_type, "
                "aoi_json, dates_json, rolling, request_json"
                ") VALUES(%s,%s,'queued',%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s::jsonb) RETURNING *",
                (
                    job_id,
                    request["mode"],
                    principal.user_id,
                    request["region_name"],
                    request["disaster_type"],
                    json.dumps(request.get("aoi") or {}),
                    json.dumps(dates_json or {}),
                    bool(rolling),
                    json.dumps(request),
                ),
            ).fetchone()
        background_tasks.add_task(_run_job, job_id, request)
        return {"success": True, "job": _row(row)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "Could not create satellite analysis job. Check Neon database connectivity.") from exc


@router.get("/analyses")
def list_analyses(limit: int = 20, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM satellite_analysis_jobs ORDER BY created_at DESC LIMIT %s",
                (max(1, min(limit, 100)),),
            ).fetchall()
        return {"success": True, "jobs": [_row(r) for r in rows]}
    except Exception as exc:
        raise HTTPException(503, "Could not read satellite job history.") from exc


@router.get("/analyses/{job_id}")
def get_analysis(job_id: str, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM satellite_analysis_jobs WHERE job_id=%s", (job_id,)
            ).fetchone()
        if not row:
            raise HTTPException(404, "Satellite analysis job not found.")
        return {"success": True, "job": _row(row)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "Could not read satellite job.") from exc


@router.get("/imagery/{asset_name}")
def get_imagery(asset_name: str, principal: Principal = Depends(current_principal)):
    assert_staff(principal)
    if asset_name not in ALLOWED_ASSETS:
        raise HTTPException(404, "Satellite asset not found.")
    candidates: List[Path] = []
    processed = _latest_processed_dir()
    if processed:
        candidates.append(processed / asset_name)
    candidates += [
        OUTPUTS / "processed" / asset_name,
        OUTPUTS / "sentinel1" / "processed" / asset_name,
        OUTPUTS / "sentinel2" / "processed" / asset_name,
    ]
    path = next((p for p in candidates if p.is_file()), None)
    if not path:
        raise HTTPException(404, "Requested satellite output is not available yet.")
    try:
        path.resolve().relative_to(SATELLITE_ROOT.resolve())
    except ValueError:
        raise HTTPException(404, "Satellite asset not found.")
    media = "image/png" if path.suffix == ".png" else "image/tiff" if path.suffix == ".tif" else "application/json"
    return FileResponse(path, media_type=media, filename=path.name)
