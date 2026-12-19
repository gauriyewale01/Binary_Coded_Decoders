"""AEGIS satellite change-analysis pipeline — any AOI, any date, any disaster.

Usage examples:
    python run_pipeline.py --disaster flood --bbox 73.7,19.9,73.9,20.1 \
        --region-name "District A" --before-from 2024-08-10 \
        --before-to 2024-08-20 --after-from 2024-08-24 --after-to 2024-08-30
    python run_pipeline.py --disaster wildfire --lat 34.1 --lon -118.3 \
        --radius-km 15 --region-name "Los Angeles County" --rolling
    python run_pipeline.py --disaster drought --aoi-file my_area.geojson \
        --mode sentinel2 --before-from ... --after-to ...
"""
import argparse
import json
import os
from datetime import datetime, timezone

from config.settings import (
    DISASTER_LABELS,
    SUPPORTED_DISASTERS,
    SUPPORTED_MODES,
    load_generalized_settings,
)
from src.analysis import read_satellite_image, run_flood_analysis, save_rgb, write_preview_map
from src.copernicus import (
    download_satellite_image,
    download_sentinel1_image,
    get_access_token,
    search_scenes,
    search_sentinel1_scenes,
)
from src.disasters.cyclone import CycloneDisasterAnalyzer
from src.disasters.drought import DroughtDisasterAnalyzer
from src.disasters.flood import FloodDisasterAnalyzer
from src.disasters.landslide import LandslideDisasterAnalyzer
from src.disasters.wildfire import WildfireDisasterAnalyzer
from src.metadata import build_metadata, write_metadata
from src.severity import compute_severity
from src.sentinel1 import choose_s1_pair, run_sar_flood_analysis

DISASTER_ANALYZERS = {
    "flood": FloodDisasterAnalyzer,
    "wildfire": WildfireDisasterAnalyzer,
    "drought": DroughtDisasterAnalyzer,
    "landslide": LandslideDisasterAnalyzer,
    "cyclone": CycloneDisasterAnalyzer,
}

# Output files each optical disaster analyzer produces, and which one is the
# headline map to render as change_map.png for non-flood disasters.
DISASTER_OUTPUTS = {
    "flood": [
        "ndwi_before.tif", "ndwi_after.tif", "ndwi_change.tif",
        "potential_new_water.tif", "before_preview.png", "after_preview.png",
        "change_map.png",
    ],
    "wildfire": ["dnbr_change.tif", "potential_burn.tif", "before_preview.png", "after_preview.png", "change_map.png"],
    "drought": ["ndvi_change.tif", "potential_drought_stress.tif", "before_preview.png", "after_preview.png", "change_map.png"],
    "landslide": ["potential_landslide.tif", "before_preview.png", "after_preview.png", "change_map.png"],
    "cyclone": ["potential_cyclone_impact.tif", "before_preview.png", "after_preview.png", "change_map.png"],
}
DISASTER_PREVIEW_SOURCE = {
    "wildfire": "potential_burn.tif",
    "drought": "potential_drought_stress.tif",
    "landslide": "potential_landslide.tif",
    "cyclone": "potential_cyclone_impact.tif",
}

S1_DISASTERS_SUPPORTED = ("flood",)


class InsufficientOpticalData(RuntimeError):
    """Sentinel-2 imagery is too cloudy/incomplete for a reliable comparison."""


# ------------------------------------------------------------------ helpers

def scene_day(scene):
    return datetime.fromisoformat(
        scene["date"].replace("Z", "+00:00")
    ).date().isoformat()


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description="AEGIS satellite change analysis (any AOI, dates and disaster)"
    )
    parser.add_argument(
        "--mode", choices=list(SUPPORTED_MODES),
        help="auto (default): try Sentinel-2, fall back to Sentinel-1 SAR for "
             "flood when optical imagery is too cloudy.",
    )
    parser.add_argument(
        "--disaster", choices=list(SUPPORTED_DISASTERS),
        help="Disaster type to analyse (default flood or DISASTER_TYPE).",
    )
    parser.add_argument("--region-name", help="Human-readable label for the analysed area.")
    # AOI
    parser.add_argument("--bbox", help="AOI bounding box west,south,east,north (WGS84 degrees).")
    parser.add_argument("--aoi-file", help="Path to a GeoJSON file describing the AOI.")
    parser.add_argument("--lat", type=float, help="Centre latitude for a point+radius AOI.")
    parser.add_argument("--lon", type=float, help="Centre longitude for a point+radius AOI.")
    parser.add_argument("--radius-km", type=float, help="Radius in km for a point AOI (default 10).")
    # Dates
    parser.add_argument("--before-from", help="Pre-event window start (YYYY-MM-DD).")
    parser.add_argument("--before-to", help="Pre-event window end (YYYY-MM-DD).")
    parser.add_argument("--after-from", help="Post-event window start (YYYY-MM-DD).")
    parser.add_argument("--after-to", help="Post-event window end (YYYY-MM-DD).")
    parser.add_argument(
        "--rolling", action="store_true",
        help="Use rolling 'recent' windows anchored at today instead of fixed dates.",
    )
    parser.add_argument("--rolling-recent-days", type=int, help="Rolling post-event window length in days.")
    parser.add_argument("--rolling-baseline-days", type=int, help="Rolling baseline window length in days.")
    parser.add_argument("--rolling-gap-days", type=int, help="Days between the rolling windows.")
    parser.add_argument("--reference-date", help="Anchor date for rolling windows (YYYY-MM-DD, default today).")
    return parser


def validate_cli_args(parser, args):
    date_flags = (args.before_from, args.before_to, args.after_from, args.after_to)
    rolling_day_flags = (
        args.rolling_recent_days, args.rolling_baseline_days,
        args.rolling_gap_days, args.reference_date,
    )
    if args.rolling and any(date_flags):
        parser.error("--rolling cannot be combined with --before-from/--before-to/--after-from/--after-to.")
    if not args.rolling and any(flag is not None for flag in rolling_day_flags):
        parser.error("--rolling-* options require --rolling.")
    if any(date_flags) and not all(date_flags):
        parser.error("Fixed dates need all four of --before-from, --before-to, --after-from, --after-to.")
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat and --lon must be supplied together.")
    aoi_modes = sum([
        bool(args.bbox),
        bool(args.aoi_file),
        args.lat is not None and args.lon is not None,
    ])
    if aoi_modes > 1:
        parser.error("Use only one of --bbox, --aoi-file, or --lat/--lon.")

    def _bad(message):
        parser.error(message)

    if args.lat is not None or args.lon is not None:
        if not (-90 <= args.lat <= 90):
            _bad("--lat must be between -90 and 90.")
        if not (-180 <= args.lon <= 180):
            _bad("--lon must be between -180 and 180.")
    if args.radius_km is not None and not (0 < args.radius_km <= 1000):
        _bad("--radius-km must be greater than 0 and at most 1000.")
    if args.bbox:
        parts = [p.strip() for p in args.bbox.split(",")]
        if len(parts) != 4:
            _bad("--bbox must be west,south,east,north.")
        try:
            west, south, east, north = [float(p) for p in parts]
        except ValueError:
            _bad("--bbox values must be numbers.")
        if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south <= 90 and -90 <= north <= 90):
            _bad("--bbox coordinates must be WGS84 degrees (lon -180..180, lat -90..90).")
        if not (west < east and south < north):
            _bad("--bbox must satisfy west < east and south < north.")


def _normalize_argv(argv):
    """Allow values that start with '-' (e.g. a western-hemisphere bbox) as --opt=value."""
    if argv is None:
        return None
    out = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--bbox" and index + 1 < len(argv) and str(argv[index + 1]).startswith("-"):
            out.append(f"--bbox={argv[index + 1]}")
            index += 2
            continue
        out.append(token)
        index += 1
    return out


def parse_args(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(_normalize_argv(argv))
    validate_cli_args(parser, args)
    return args


def settings_from_args(args, verbose=True, base_config=None):
    """Translate parsed CLI arguments into pipeline settings overrides."""
    overrides = {
        "mode": args.mode,
        "disaster_type": args.disaster,
        "region_name": args.region_name,
        "bbox": args.bbox,
        "aoi_file": args.aoi_file,
        "lat": args.lat,
        "lon": args.lon,
        "radius_km": args.radius_km,
    }
    if args.rolling:
        overrides["rolling"] = True
        overrides["recent_days"] = args.rolling_recent_days
        overrides["baseline_days"] = args.rolling_baseline_days
        overrides["gap_days"] = args.rolling_gap_days
        overrides["reference_date"] = args.reference_date
    elif args.before_from or args.before_to or args.after_from or args.after_to:
        overrides["dates"] = {
            "before_from": args.before_from,
            "before_to": args.before_to,
            "after_from": args.after_from,
            "after_to": args.after_to,
        }
    return load_generalized_settings(verbose=verbose, overrides=overrides, base_config=base_config)


# ------------------------------------------------------- Sentinel-2 (optical)

def choose_clear_scene(scenes, label, max_catalog_cloud):
    eligible = [
        s for s in scenes
        if s["date"] and s["cloud_cover"] is not None
        and s["cloud_cover"] <= max_catalog_cloud
    ]
    if not eligible:
        best = scenes[0]["cloud_cover"] if scenes else None
        raise InsufficientOpticalData(
            f"No {label} Sentinel-2 scene meets the cloud limit "
            f"({max_catalog_cloud:.1f}%). Best catalog estimate: {best}."
        )
    return eligible[0]


def screen_scenes(token, bbox, scenes, label, resolution_m, max_candidates, target_epsg=None):
    """
    Download each candidate day at coarse resolution and measure the REAL
    clear-pixel percentage over the study area (SCL cloud/shadow/invalid mask).
    The tile-level eo:cloud_cover is only a ranking hint, not the AOI value.
    """
    candidates, seen_days = [], set()
    for scene in scenes:
        if not scene["date"]:
            continue
        day = scene_day(scene)
        if day in seen_days:
            continue
        seen_days.add(day)
        candidates.append((day, scene))
        if len(candidates) >= max_candidates:
            break

    screened = []
    for day, scene in candidates:
        path = os.path.join("outputs", "screening", f"{label}_{day}.tif")
        try:
            download_satellite_image(
                token, bbox, day, path,
                max_cloud=100, resolution_m=resolution_m, target_epsg=target_epsg,
            )
            valid = read_satellite_image(path)["valid"]
        except Exception as exc:
            print(f"  {label} {day}: skipped ({str(exc)[:160]})")
            continue
        clear = 100.0 * float(valid.mean())
        print(
            f"  {label} {day}: tile cloud={scene['cloud_cover']}% | "
            f"AOI clear pixels={clear:.1f}%"
        )
        screened.append({
            "day": day, "scene": scene, "valid": valid,
            "aoi_clear_percent": round(clear, 2),
        })
    return screened


def choose_best_pair(before_screened, after_screened, min_valid):
    """Pick the before/after pair with the most pixels clear in BOTH images."""
    best = None
    for b in before_screened:
        for a in after_screened:
            if b["valid"].shape != a["valid"].shape:
                continue
            common = 100.0 * float((b["valid"] & a["valid"]).mean())
            if best is None or common > best["common_clear_percent"]:
                best = {
                    "before": b, "after": a,
                    "common_clear_percent": round(common, 2),
                }
    if best is None or best["common_clear_percent"] < min_valid:
        got = best["common_clear_percent"] if best else 0.0
        raise InsufficientOpticalData(
            f"Best available Sentinel-2 before/after pair has only {got:.1f}% "
            f"of pixels clear in BOTH images (minimum {min_valid:.1f}%)."
        )
    return best


def check_aligned(before, after):
    bp, ap = before["profile"], after["profile"]
    if (
        bp["crs"] != ap["crs"]
        or bp["transform"] != ap["transform"]
        or bp["width"] != ap["width"]
        or bp["height"] != ap["height"]
    ):
        raise ValueError("Before/after rasters are not aligned. Use the same AOI, CRS and resolution.")


def run_disaster_analysis(disaster, before_path, after_path, output_dir, params, region_label=None):
    """Run the analyzer for ``disaster`` on a Sentinel-2 before/after pair."""
    analyzer_cls = DISASTER_ANALYZERS.get(disaster)
    if analyzer_cls is None:
        raise ValueError(
            f"Unsupported disaster type {disaster!r}; use one of: {', '.join(SUPPORTED_DISASTERS)}."
        )
    analyzer = analyzer_cls()
    analyzer_kwargs = {
        "min_valid_percent": params["min_valid_percent"],
        "ndwi_threshold": params["ndwi_threshold"],
        "change_threshold": params["change_threshold"],
        "dnbr_threshold": params["dnbr_threshold"],
        "drought_change_threshold": params["drought_change_threshold"],
        "slope_threshold_deg": params["slope_threshold_deg"],
        "region_label": region_label,
    }
    if disaster == "flood":
        result = analyzer.analyze(
            {}, {}, output_dir, before_path=before_path, after_path=after_path,
            **analyzer_kwargs,
        )
    else:
        before = read_satellite_image(before_path)
        after = read_satellite_image(after_path)
        check_aligned(before, after)
        result = analyzer.analyze(before, after, output_dir, **analyzer_kwargs)
        preview_source = os.path.join(output_dir, DISASTER_PREVIEW_SOURCE[disaster])
        title = f"AEGIS — {region_label or 'AOI'} — Sentinel-2 {disaster} screening"
        write_preview_map(preview_source, os.path.join(output_dir, "change_map.png"), title)
        save_rgb(os.path.join(output_dir, "before_preview.png"), before, "Sentinel-2 Before")
        save_rgb(os.path.join(output_dir, "after_preview.png"), after, "Sentinel-2 After")
    output_files = [
        name for name in DISASTER_OUTPUTS[disaster]
        if os.path.isfile(os.path.join(output_dir, name))
    ]
    return result, output_files


def run_sentinel2_flow(token, s):
    bbox = s["bbox"]
    epsg = s["target_epsg"]
    disaster = s["disaster_type"]
    raw_dir = "outputs/raw"
    proc_dir = "outputs/processed"
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(proc_dir, exist_ok=True)

    print(f"\n[S2 1/4] Searching pre-event Sentinel-2 scenes for {s['region_name']}...")
    before_scenes = search_scenes(token, bbox, s["before_from"], s["before_to"])
    print(f"Catalog results: {len(before_scenes)}")
    for sc in before_scenes[:8]:
        print(f"  {sc['date']} | cloud={sc['cloud_cover']}% | {sc['id']}")

    print("\n[S2 2/4] Searching post-event Sentinel-2 scenes...")
    after_scenes = search_scenes(token, bbox, s["after_from"], s["after_to"])
    print(f"Catalog results: {len(after_scenes)}")
    for sc in after_scenes[:8]:
        print(f"  {sc['date']} | cloud={sc['cloud_cover']}% | {sc['id']}")

    selection = {"mode": "tile_cloud_limit"}
    if s["aoi_screening"]:
        print(
            f"\nScreening candidates at {s['screen_res']} m for real AOI "
            "clear-pixel coverage (SCL mask)..."
        )
        before_screened = screen_scenes(
            token, bbox, before_scenes, "before", s["screen_res"], s["max_screen"],
            target_epsg=epsg,
        )
        after_screened = screen_scenes(
            token, bbox, after_scenes, "after", s["screen_res"], s["max_screen"],
            target_epsg=epsg,
        )
        best = choose_best_pair(before_screened, after_screened, s["min_valid"])
        before_scene = best["before"]["scene"]
        after_scene = best["after"]["scene"]
        selection = {
            "mode": "aoi_clear_pixel_screening",
            "screening_resolution_m": s["screen_res"],
            "before_aoi_clear_percent": best["before"]["aoi_clear_percent"],
            "after_aoi_clear_percent": best["after"]["aoi_clear_percent"],
            "common_clear_percent_at_screening_resolution":
                best["common_clear_percent"],
        }
        download_cloud_limit = 100  # AOI clear-pixel check is the real gate
    else:
        before_scene = choose_clear_scene(
            before_scenes, "pre-event", s["max_catalog_cloud"]
        )
        after_scene = choose_clear_scene(
            after_scenes, "post-event", s["max_catalog_cloud"]
        )
        download_cloud_limit = s["max_catalog_cloud"]

    before_day, after_day = scene_day(before_scene), scene_day(after_scene)
    print("\nSelected pre-event:", before_scene)
    print("Selected post-event:", after_scene)

    before_path = os.path.join(raw_dir, "before.tif")
    after_path = os.path.join(raw_dir, "after.tif")

    token = get_access_token()  # screening can be slow; refresh the token

    print("\n[S2 3/4] Downloading selected pre-event acquisition...")
    download_satellite_image(
        token, bbox, before_day, before_path,
        max_cloud=download_cloud_limit, resolution_m=s["resolution"],
        target_epsg=epsg,
    )
    print("\nDownloading selected post-event acquisition...")
    download_satellite_image(
        token, bbox, after_day, after_path,
        max_cloud=download_cloud_limit, resolution_m=s["resolution"],
        target_epsg=epsg,
    )

    print(f"\n[S2 4/4] Validating clear pixels and running {disaster} analysis...")
    params = {
        "min_valid_percent": s["min_valid"],
        "ndwi_threshold": s["ndwi_threshold"],
        "change_threshold": s["change_threshold"],
        "dnbr_threshold": s["dnbr_threshold"],
        "drought_change_threshold": s["drought_change_threshold"],
        "slope_threshold_deg": s["slope_threshold_deg"],
    }
    try:
        result, output_files = run_disaster_analysis(
            disaster, before_path, after_path, proc_dir, params,
            region_label=s["region_name"],
        )
    except ValueError as exc:
        text = str(exc)
        if "clear pixels" in text or "aligned" in text or "minimum required" in text:
            raise InsufficientOpticalData(text) from exc
        raise

    metadata = build_metadata(
        s, "sentinel-2", "S2MSI2A", result, output_files,
        module=f"Sentinel-2 L2A {disaster} change analysis",
        sensor="Sentinel-2 L2A (optical)",
        disaster_analyzer=DISASTER_ANALYZERS[disaster].__name__,
        aoi_source=s["aoi"].get("source"),
        before_scene=before_scene,
        after_scene=after_scene,
        acquisition_dates={"before": before_day, "after": after_day},
        search_windows={
            "before": [s["before_from"], s["before_to"]],
            "after": [s["after_from"], s["after_to"]],
        },
        scene_selection=selection,
        processing={
            "crs": s["target_crs"],
            "target_epsg": s["target_epsg"],
            "resolution_m": s["resolution"],
            "catalog_cloud_limit_percent": s["max_catalog_cloud"],
            "catalog_cloud_limit_used_as_gate": not s["aoi_screening"],
            "minimum_common_clear_pixel_percent": s["min_valid"],
            "ndwi_threshold": s["ndwi_threshold"],
            "change_threshold": s["change_threshold"],
            "dnbr_threshold": s["dnbr_threshold"],
            "drought_change_threshold": s["drought_change_threshold"],
            "slope_threshold_deg": s["slope_threshold_deg"],
        },
        processed_at=datetime.now(timezone.utc).isoformat(),
        warning=result.get("warning"),
    )
    write_metadata(os.path.join(proc_dir, "metadata.json"), metadata)
    return {
        "sensor": "sentinel-2", "processed_dir": proc_dir,
        "result": result, "output_files": output_files, "metadata": metadata,
    }


# ------------------------------------------------------------ Sentinel-1 (SAR)

def run_sentinel1_flow(token, s):
    if s["disaster_type"] not in S1_DISASTERS_SUPPORTED:
        raise RuntimeError(
            f"Sentinel-1 SAR analysis is implemented for flood only; there is no "
            f"SAR analyzer for {s['disaster_type']}. Use --mode sentinel2 (optical) "
            "when skies are clear, or analyse flood with Sentinel-1."
        )
    bbox = s["bbox"]
    epsg = s["target_epsg"]
    raw_dir = os.path.join("outputs", "sentinel1", "raw")
    proc_dir = os.path.join("outputs", "sentinel1", "processed")
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(proc_dir, exist_ok=True)

    print("\n[S1 1/4] Searching pre-event Sentinel-1 scenes (IW, VV+VH)...")
    before_scenes = search_sentinel1_scenes(
        token, bbox, s["before_from"], s["before_to"]
    )
    print(f"Catalog results: {len(before_scenes)}")
    for sc in before_scenes:
        print(
            f"  {sc['date']} | {sc['orbit_state']} rel.orbit={sc['relative_orbit']}"
            f" | {sc['platform']} | {sc['id']}"
        )

    print("\n[S1 2/4] Searching post-event Sentinel-1 scenes (IW, VV+VH)...")
    after_scenes = search_sentinel1_scenes(
        token, bbox, s["after_from"], s["after_to"]
    )
    print(f"Catalog results: {len(after_scenes)}")
    for sc in after_scenes:
        print(
            f"  {sc['date']} | {sc['orbit_state']} rel.orbit={sc['relative_orbit']}"
            f" | {sc['platform']} | {sc['id']}"
        )

    pair = choose_s1_pair(
        before_scenes, after_scenes, s["s1_allow_diff_orbit"]
    )
    before_scene, after_scene = pair["before"], pair["after"]
    before_day, after_day = scene_day(before_scene), scene_day(after_scene)
    print(
        f"\nSelected pair: {before_day} -> {after_day} "
        f"({pair['days_between']} days apart)\n"
        f"Viewing geometry: {pair['geometry_match']}"
    )
    if pair["geometry_tier"] > 0:
        print(
            "WARNING: the two images do not share the same relative orbit, so "
            "incidence angles differ and results are less reliable."
        )

    before_path = os.path.join(raw_dir, "s1_before.tif")
    after_path = os.path.join(raw_dir, "s1_after.tif")
    token = get_access_token()

    print("\n[S1 3/4] Downloading Sentinel-1 acquisitions...")
    download_sentinel1_image(
        token, bbox, before_day, before_path,
        resolution_m=s["s1_resolution"],
        orbit_direction=before_scene.get("orbit_state"),
        target_epsg=epsg,
    )
    download_sentinel1_image(
        token, bbox, after_day, after_path,
        resolution_m=s["s1_resolution"],
        orbit_direction=after_scene.get("orbit_state"),
        target_epsg=epsg,
    )

    print("\n[S1 4/4] Speckle filtering and SAR change detection...")
    result = run_sar_flood_analysis(
        before_path, after_path, proc_dir,
        water_db=s["s1_water_db"], change_db=s["s1_change_db"],
        speckle_window=s["s1_speckle"], min_valid_percent=s["s1_min_valid"],
        min_patch_pixels=s["s1_min_patch"], vh_confirm_db=s["s1_vh_confirm"],
        region_label=s["region_name"],
    )
    output_files = [
        name for name in (
            "change_map.png", "potential_new_flood.tif", "s1_change_db.tif",
            "s1_before_vv_db.tif", "s1_after_vv_db.tif",
            "before_preview.png", "after_preview.png", "metadata.json",
        )
        if os.path.isfile(os.path.join(proc_dir, name)) or name == "metadata.json"
    ]

    metadata = build_metadata(
        s, "sentinel-1", "S1GRD_IW", result, output_files,
        module="Sentinel-1 GRD SAR flood change analysis",
        sensor="Sentinel-1 GRD IW VV+VH (radar, cloud-independent)",
        disaster_analyzer="Sentinel1HistoricalFloodChange",
        aoi_source=s["aoi"].get("source"),
        before_scene=before_scene,
        after_scene=after_scene,
        acquisition_dates={"before": before_day, "after": after_day},
        days_between=pair["days_between"],
        viewing_geometry=pair["geometry_match"],
        search_windows={
            "before": [s["before_from"], s["before_to"]],
            "after": [s["after_from"], s["after_to"]],
        },
        processing={
            "crs": s["target_crs"],
            "target_epsg": s["target_epsg"],
            "resolution_m": s["s1_resolution"],
            "backscatter": "sigma0 ellipsoid, orthorectified (Copernicus 30 m DEM)",
            "speckle_filter": f"boxcar {s['s1_speckle']}x{s['s1_speckle']} (linear domain)",
            "water_threshold_vv_db": s["s1_water_db"],
            "change_threshold_db": s["s1_change_db"],
            "vh_confirmation_db": s["s1_vh_confirm"],
            "minimum_patch_pixels": s["s1_min_patch"],
            "minimum_valid_coverage_percent": s["s1_min_valid"],
        },
        processed_at=datetime.now(timezone.utc).isoformat(),
        warning=result.get("warning"),
    )
    write_metadata(os.path.join(proc_dir, "metadata.json"), metadata)
    return {
        "sensor": "sentinel-1", "processed_dir": proc_dir,
        "result": result, "output_files": output_files, "metadata": metadata,
    }


# --------------------------------------------------------------------- main

def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(_normalize_argv(argv))
    validate_cli_args(parser, args)

    settings = settings_from_args(args)

    print("\n====================================")
    print(" AEGIS SATELLITE CHANGE ANALYSIS")
    print(f" Area      : {settings['region_name']}")
    print(f" BBox      : {settings['bbox']} ({settings['target_crs']})")
    print(f" Disaster  : {DISASTER_LABELS[settings['disaster_type']]}")
    if settings["dates_source"] == "rolling":
        params = settings["rolling_params"] or {}
        print(
            f" Dates     : rolling (recent {params.get('recent_days')}d, "
            f"baseline {params.get('baseline_days')}d, gap {params.get('gap_days')}d)"
        )
    else:
        print(" Dates     : fixed windows")
    print(f" Before    : {settings['before_from']} to {settings['before_to']}")
    print(f" After     : {settings['after_from']} to {settings['after_to']}")
    print("====================================\n")

    mode = settings["mode"]
    print(f"Mode: {mode}")

    if mode == "sentinel1" and settings["disaster_type"] not in S1_DISASTERS_SUPPORTED:
        raise RuntimeError(
            f"Sentinel-1 SAR analysis is implemented for flood only; there is no "
            f"SAR analyzer for {settings['disaster_type']}. Use --mode sentinel2 "
            "(optical) when skies are clear, or analyse flood with Sentinel-1."
        )

    print("\nAuthenticating with Copernicus...")
    token = get_access_token()
    print("Authentication successful.")

    outcome = None
    fallback_reason = None

    if mode in ("auto", "sentinel2"):
        try:
            outcome = run_sentinel2_flow(token, settings)
        except InsufficientOpticalData as exc:
            if mode == "sentinel2":
                if settings["disaster_type"] == "flood":
                    hint = (
                        "Try --mode sentinel1 (radar sees through cloud)."
                    )
                else:
                    hint = (
                        "Sentinel-1 SAR is only implemented for flood, so widen "
                        "the date windows for clearer optical scenes."
                    )
                raise RuntimeError(
                    f"{exc} Imagery is too cloudy for a reliable optical "
                    f"{settings['disaster_type']} map, so none was generated. {hint}"
                ) from exc
            fallback_reason = str(exc)
            print(f"\nOptical imagery unusable: {fallback_reason}")
            if settings["disaster_type"] not in S1_DISASTERS_SUPPORTED:
                raise RuntimeError(
                    f"{fallback_reason} Sentinel-1 SAR fallback is only available "
                    f"for flood, not {settings['disaster_type']}; no map was "
                    "generated. Widen the date windows or use --mode sentinel2 "
                    "when skies are clear."
                ) from exc
            print("Switching to Sentinel-1 SAR (works through cloud)...")

    if outcome is None:
        outcome = run_sentinel1_flow(token, settings)

    severity = compute_severity(settings["disaster_type"], outcome.get("result"))
    summary = {
        "sensor_used": outcome["sensor"],
        "processed_dir": outcome["processed_dir"],
        "output_files": outcome.get("output_files", []),
        "disaster_type": settings["disaster_type"],
        "region_name": settings["region_name"],
        "bbox_wgs84": settings["bbox"],
        "target_crs": settings["target_crs"],
        "dates": {
            "before_from": settings["before_from"],
            "before_to": settings["before_to"],
            "after_from": settings["after_from"],
            "after_to": settings["after_to"],
            "source": settings["dates_source"],
        },
        "acquisition_dates": (outcome.get("metadata") or {}).get("acquisition_dates"),
        "mode": settings["mode"],
        "optical_fallback_reason": fallback_reason,
        "result": outcome.get("result"),
        "severity": severity,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    write_json("outputs/latest_run.json", summary)

    print("\n====================================")
    print(f" ANALYSIS COMPLETED ({outcome['sensor'].upper()})")
    print("====================================")
    print(json.dumps(outcome["result"], indent=2))
    print(f"\nResults: {outcome['processed_dir']}")


if __name__ == "__main__":
    main()
