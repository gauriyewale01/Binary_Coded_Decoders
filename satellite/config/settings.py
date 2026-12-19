"""Generalized AEGIS settings: any AOI, any date window, any disaster type.

Values resolve in this order (first present wins):
  1. explicit per-run overrides (CLI arguments or API job request)
  2. environment variables (satellite/.env or the process environment)
  3. no silent geographic or date default — the caller must supply an AOI and
     either fixed dates or rolling windows, otherwise a clear error is raised.
"""
import os
from datetime import date

from src.config import load_config as _load_base_config, validate_date_windows
from src.geospatial.vector_utils import resolve_aoi
from src.realtime import compute_rolling_windows

SUPPORTED_DISASTERS = ("flood", "wildfire", "drought", "landslide", "cyclone")
DISASTER_LABELS = {
    "flood": "Flood / surface-water change",
    "wildfire": "Wildfire burn severity (NBR/dNBR)",
    "drought": "Drought vegetation stress (NDVI change)",
    "landslide": "Landslide surface disturbance",
    "cyclone": "Cyclone inundation + vegetation disturbance",
}
SUPPORTED_MODES = ("auto", "sentinel2", "sentinel1")


def _first(*values):
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _as_int(name, value, minimum, maximum):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an integer.") from None
    if number < minimum or number > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")
    return number


def resolve_rolling_params(overrides=None, file_values=None, env=None):
    overrides = overrides or {}
    file_values = file_values or {}
    env = env if env is not None else os.environ

    def pick(*keys):
        for source in (overrides, env, file_values):
            for key in keys:
                if key in source and source[key] not in (None, ""):
                    return source[key]
        return None

    recent_days = _as_int(
        "recent_days", _first(pick("recent_days", "rolling_recent_days", "ROLLING_RECENT_DAYS"), 7), 1, 365
    )
    baseline_days = _as_int(
        "baseline_days", _first(pick("baseline_days", "rolling_baseline_days", "ROLLING_BASELINE_DAYS"), 21), 1, 366
    )
    gap_days = _as_int(
        "gap_days", _first(pick("gap_days", "rolling_gap_days", "ROLLING_GAP_DAYS"), 2), 0, 90
    )
    reference_text = pick("reference_date", "rolling_reference_date", "ROLLING_REFERENCE_DATE")
    reference = date.fromisoformat(str(reference_text).strip()) if reference_text else date.today()
    if reference > date.today():
        raise ValueError(f"reference_date ({reference}) cannot be in the future.")
    return {
        "reference_date": reference,
        "recent_days": recent_days,
        "baseline_days": baseline_days,
        "gap_days": gap_days,
    }


def compute_rolling_dates(overrides=None, file_values=None, env=None):
    params = resolve_rolling_params(overrides, file_values, env)
    return compute_rolling_windows(
        reference_date=params["reference_date"],
        baseline_days=params["baseline_days"],
        gap_days=params["gap_days"],
        recent_days=params["recent_days"],
    )


def load_generalized_settings(verbose=True, overrides=None, base_config=None):
    """Build the full pipeline settings from per-run overrides and .env defaults.

    ``overrides`` accepts: mode, disaster_type, region_name, bbox, aoi_file,
    lat, lon, radius_km, dates, rolling (dict/True), rolling_* day values,
    reference_date.
    """
    overrides = dict(overrides or {})
    base = base_config if base_config is not None else _load_base_config(verbose=verbose)
    file_values = base.get("file_values") or {}

    def pick(cli_key, env_key, default=None):
        return _first(overrides.get(cli_key), os.getenv(env_key), file_values.get(env_key), default)

    disaster = str(
        _first(overrides.get("disaster_type"), os.getenv("DISASTER_TYPE"), file_values.get("DISASTER_TYPE"), "flood")
    ).strip().lower()
    if disaster not in SUPPORTED_DISASTERS:
        raise ValueError(
            f"Unsupported disaster type {disaster!r}; use one of: {', '.join(SUPPORTED_DISASTERS)}."
        )

    mode = str(
        _first(overrides.get("mode"), os.getenv("PIPELINE_MODE"), file_values.get("PIPELINE_MODE"), "auto")
    ).strip().lower()
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; use one of: {', '.join(SUPPORTED_MODES)}.")

    # --- AOI: explicit override > env/.env AOI_* ---------------------------------
    aoi_file = _first(overrides.get("aoi_file"), os.getenv("AOI_FILE"), file_values.get("AOI_FILE"))
    bbox_override = overrides.get("bbox")
    lat = _first(overrides.get("lat"), os.getenv("AOI_LAT"), file_values.get("AOI_LAT"))
    lon = _first(overrides.get("lon"), os.getenv("AOI_LON"), file_values.get("AOI_LON"))
    radius_km = _first(overrides.get("radius_km"), os.getenv("AOI_RADIUS_KM"), file_values.get("AOI_RADIUS_KM"), 10.0)
    fallback_bbox = None
    if not bbox_override and base.get("bbox"):
        fallback_bbox = ",".join(str(x) for x in base["bbox"])
    if not fallback_bbox:
        env_bbox = _first(os.getenv("AOI_BBOX"), file_values.get("AOI_BBOX"))
        if env_bbox:
            fallback_bbox = env_bbox
    aoi = resolve_aoi(
        aoi_file=aoi_file,
        bbox=bbox_override,
        point_lat=lat if (lat not in (None, "") and lon not in (None, "")) else None,
        point_lon=lon if (lat not in (None, "") and lon not in (None, "")) else None,
        radius_km=float(radius_km),
        fallback_bbox_str=fallback_bbox,
    )

    region_name = _first(overrides.get("region_name"), os.getenv("REGION_NAME"), file_values.get("REGION_NAME"))
    if not region_name:
        center_lon, center_lat = aoi["center"]
        region_name = f"Custom AOI ({center_lat:.4f}, {center_lon:.4f})"
    region_name = str(region_name).strip()

    # --- Dates: explicit dates > rolling > .env fixed dates ----------------------
    explicit_rolling = overrides.get("rolling")
    if isinstance(explicit_rolling, dict):
        rolling_flag = True
    elif explicit_rolling not in (None, False, "", "false", "0", "no", "off"):
        rolling_flag = True
    elif overrides.get("dates"):
        rolling_flag = False
    else:
        env_rolling = _first(os.getenv("ROLLING_DATES"), file_values.get("ROLLING_DATES"), "false")
        rolling_flag = str(env_rolling).strip().lower() in ("true", "1", "yes", "on")

    if rolling_flag:
        rolling_params = resolve_rolling_params(overrides, file_values)
        dates = compute_rolling_windows(
            reference_date=rolling_params["reference_date"],
            baseline_days=rolling_params["baseline_days"],
            gap_days=rolling_params["gap_days"],
            recent_days=rolling_params["recent_days"],
        )
        dates_source = "rolling"
    else:
        explicit_dates = overrides.get("dates")
        if explicit_dates:
            raw_dates = {k.upper(): explicit_dates.get(k.upper(), explicit_dates.get(k.lower())) for k in ("before_from", "before_to", "after_from", "after_to")}
        else:
            raw_dates = None
        if raw_dates is None:
            env_dates = {k: _first(os.getenv(k), file_values.get(k)) for k in ("BEFORE_FROM", "BEFORE_TO", "AFTER_FROM", "AFTER_TO")}
            if any(env_dates.values()):
                raw_dates = env_dates
        if raw_dates is None:
            raise ValueError(
                "No date windows supplied. Pass --before-from/--before-to/--after-from/--after-to, "
                "use --rolling, or set default fixed dates in satellite/.env."
            )
        parsed = validate_date_windows(raw_dates)
        dates = {key: parsed[key].isoformat() for key in ("BEFORE_FROM", "BEFORE_TO", "AFTER_FROM", "AFTER_TO")}
        dates_source = "fixed"
        rolling_params = None

    vh = _first(os.getenv("S1_VH_CONFIRM_DB"), file_values.get("S1_VH_CONFIRM_DB"))

    def env_float(name, default):
        value = _first(os.getenv(name), file_values.get(name))
        return float(value) if value not in (None, "") else float(default)

    def env_int(name, default):
        value = _first(os.getenv(name), file_values.get(name))
        return int(value) if value not in (None, "") else int(default)

    def env_bool(name, default):
        value = _first(os.getenv(name), file_values.get(name))
        if value in (None, ""):
            return default
        return str(value).strip().lower() not in ("false", "0", "no", "off")

    min_valid = float(
        _first(
            overrides.get("min_valid"),
            os.getenv("MIN_VALID_PIXEL_PERCENT"),
            file_values.get("MIN_VALID_PIXEL_PERCENT"),
            os.getenv("MIN_VALID_PERCENT"),
            file_values.get("MIN_VALID_PERCENT"),
            _first(overrides.get("min_valid"), None),
            20.0,
        )
    )

    return {
        "mode": mode,
        "disaster_type": disaster,
        "disaster_label": DISASTER_LABELS[disaster],
        "region_name": region_name,
        "aoi": aoi,
        "bbox": aoi["bbox"],
        "target_crs": aoi["target_crs"],
        "target_epsg": aoi["target_epsg"],
        "before_from": dates["BEFORE_FROM"],
        "before_to": dates["BEFORE_TO"],
        "after_from": dates["AFTER_FROM"],
        "after_to": dates["AFTER_TO"],
        "dates_source": dates_source,
        "rolling_params": (
            {
                "reference_date": rolling_params["reference_date"].isoformat(),
                "recent_days": rolling_params["recent_days"],
                "baseline_days": rolling_params["baseline_days"],
                "gap_days": rolling_params["gap_days"],
            }
            if rolling_params
            else None
        ),
        # Sentinel-2
        "max_catalog_cloud": env_float("S2_MAX_CLOUD_COVER", 40),
        "min_valid": min_valid,
        "resolution": env_int("S2_RESOLUTION_M", 10),
        "ndwi_threshold": env_float("NDWI_THRESHOLD", 0.20),
        "change_threshold": env_float("CHANGE_THRESHOLD", 0.15),
        "dnbr_threshold": env_float("DNBR_THRESHOLD", 0.10),
        "drought_change_threshold": env_float("DROUGHT_CHANGE_THRESHOLD", -0.10),
        "slope_threshold_deg": env_float("SLOPE_THRESHOLD_DEG", 15.0),
        "aoi_screening": env_bool("S2_AOI_SCREENING", True),
        "screen_res": env_int("S2_SCREEN_RESOLUTION_M", 60),
        "max_screen": env_int("S2_MAX_SCREEN_CANDIDATES", 6),
        # Sentinel-1
        "s1_resolution": env_int("S1_RESOLUTION_M", 10),
        "s1_water_db": env_float("S1_WATER_DB_VV", -16),
        "s1_change_db": env_float("S1_CHANGE_DB", -3),
        "s1_speckle": env_int("S1_SPECKLE_WINDOW", 5),
        "s1_min_valid": env_float("S1_MIN_VALID_PERCENT", 80),
        "s1_min_patch": env_int("S1_MIN_PATCH_PIXELS", 20),
        "s1_vh_confirm": float(vh) if vh not in (None, "") else None,
        "s1_allow_diff_orbit": env_bool("S1_ALLOW_DIFFERENT_ORBIT", True),
    }
