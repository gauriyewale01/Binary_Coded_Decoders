"""Offline tests for any-AOI, any-date, any-disaster pipeline behaviour."""
import json
import os
import sys
import tempfile
from datetime import date, timedelta

import numpy as np
import rasterio
from rasterio.transform import from_origin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("AEGIS_ENV_FILE", os.path.join(tempfile.mkdtemp(), "none.env"))

import run_pipeline as rp
from config.settings import SUPPORTED_DISASTERS, compute_rolling_dates
from src.config import validate_date_windows
from src.copernicus import _bounds_block, _projected_bbox, _validate_satellite_tiff
from src.disasters.base import BaseDisasterAnalyzer  # noqa: F401
from src.geospatial.vector_utils import resolve_aoi
from src.metadata import build_metadata


def _write_pair(tmp):
    h = w = 24
    profile = {
        "driver": "GTiff", "width": w, "height": h, "count": 6, "dtype": "float32",
        "crs": "EPSG:32610", "transform": from_origin(400000, 4500000, 10, 10),
    }
    before = np.zeros((6, h, w), dtype="float32")
    after = np.zeros((6, h, w), dtype="float32")
    for arr, green, red, nir in ((before, 0.10, 0.08, 0.45), (after, 0.12, 0.25, 0.15)):
        arr[0], arr[1], arr[2], arr[3], arr[4], arr[5] = 0.05, green, red, nir, 4, 1
    # Flood + burn + stress patch in after
    after[1, 4:10, 4:10] = 0.45
    after[3, 4:10, 4:10] = 0.05
    paths = []
    for name, arr in (("before.tif", before), ("after.tif", after)):
        path = os.path.join(tmp, name)
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr)
        paths.append(path)
    return paths


def test_any_aoi_other_continent_utm_zone():
    aoi = resolve_aoi(bbox_str="-121.0,38.0,-120.0,39.0")
    assert aoi["target_crs"] == "EPSG:32610" and aoi["target_epsg"] == 32610
    assert _projected_bbox([-121.0, 38.0, -120.0, 39.0]) == _projected_bbox(
        [-121.0, 38.0, -120.0, 39.0], 32610
    )
    block = _bounds_block([-121.0, 38.0, -120.0, 39.0])
    assert block["properties"]["crs"].endswith("/32610")
    point = resolve_aoi(point_lat=-33.86, point_lon=151.21, radius_km=15)
    assert point["target_crs"].startswith("EPSG:")
    assert point["bbox"][0] < 151.21 < point["bbox"][2]
    poly = resolve_aoi(polygon=[[73.7, 19.9], [73.9, 19.9], [73.9, 20.1], [73.7, 20.1]])
    assert poly["bbox"] == [73.7, 19.9, 73.9, 20.1]


def test_aoi_validation_rejects_bad_coordinates():
    for kwargs in (
        {"bbox_str": "73.9,19.9,73.7,20.1"},
        {"bbox_str": "73.7,20.1,73.9,19.9"},
        {"bbox_str": "190,10,191,11"},
        {"bbox_str": "10,-95,11,-94"},
        {"point_lat": 20.0, "point_lon": 200.0, "radius_km": 10},
        {"point_lat": 20.0, "point_lon": 73.0, "radius_km": 0},
        {"point_lat": 20.0, "point_lon": 73.0, "radius_km": 5000},
        {"bbox_str": "1,2,3"},
    ):
        try:
            resolve_aoi(**kwargs)
        except ValueError:
            continue
        raise AssertionError(f"accepted invalid AOI: {kwargs}")


def test_arbitrary_dates_and_rolling_validation():
    today = date.today()
    ok = validate_date_windows({
        "BEFORE_FROM": str(today - timedelta(days=40)),
        "BEFORE_TO": str(today - timedelta(days=30)),
        "AFTER_FROM": str(today - timedelta(days=5)),
        "AFTER_TO": str(today),
    })
    assert ok["AFTER_TO"] == today
    # future after_to
    future = {
        "BEFORE_FROM": "2025-01-01", "BEFORE_TO": "2025-01-10",
        "AFTER_FROM": "2025-01-15", "AFTER_TO": str(today + timedelta(days=1)),
    }
    try:
        validate_date_windows(future)
    except ValueError as exc:
        assert "future" in str(exc)
    else:
        raise AssertionError("accepted future date")
    # wrong order / overlap
    overlap = {
        "BEFORE_FROM": "2025-01-01", "BEFORE_TO": "2025-01-20",
        "AFTER_FROM": "2025-01-15", "AFTER_TO": "2025-01-25",
    }
    try:
        validate_date_windows(overlap)
    except ValueError as exc:
        assert "pre-event window must end before" in str(exc)
    else:
        raise AssertionError("accepted overlapping windows")
    # span limit
    long_window = {
        "BEFORE_FROM": str(today - timedelta(days=600)),
        "BEFORE_TO": str(today - timedelta(days=100)),
        "AFTER_FROM": str(today - timedelta(days=5)),
        "AFTER_TO": str(today),
    }
    try:
        validate_date_windows(long_window)
    except ValueError as exc:
        assert "maximum" in str(exc)
    else:
        raise AssertionError("accepted oversized window")
    # rolling anchored today
    wins = compute_rolling_dates({"recent_days": 5, "baseline_days": 14, "gap_days": 2, "reference_date": str(today)})
    assert wins["AFTER_TO"] == str(today)
    assert wins["BEFORE_TO"] < wins["AFTER_FROM"] <= wins["AFTER_TO"]


def test_each_disaster_routes_to_its_analyzer_and_writes_preview():
    with tempfile.TemporaryDirectory() as tmp:
        before_path, after_path = _write_pair(tmp)
        params = {
            "min_valid_percent": 20.0, "ndwi_threshold": 0.20, "change_threshold": 0.15,
            "dnbr_threshold": 0.10, "drought_change_threshold": -0.10, "slope_threshold_deg": 15.0,
        }
        expected_key = {
            "flood": "potential_new_water_pixels",
            "wildfire": "potential_burned_pixels",
            "drought": "potential_stress_pixels",
            "landslide": "potential_disturbance_pixels",
            "cyclone": "potential_impact_pixels",
        }
        for disaster in SUPPORTED_DISASTERS:
            out_dir = os.path.join(tmp, disaster)
            result, files = rp.run_disaster_analysis(
                disaster, before_path, after_path, out_dir, params, region_label="Test AOI"
            )
            assert expected_key[disaster] in result, (disaster, result)
            assert result[expected_key[disaster]] > 0, (disaster, result)
            assert "change_map.png" in files, (disaster, files)
            assert os.path.isfile(os.path.join(out_dir, "change_map.png"))
            assert rp.DISASTER_ANALYZERS[disaster]().disaster_type == disaster


def test_cli_parsing_and_settings_for_another_region():
    args = rp.parse_args([
        "--mode", "sentinel2", "--disaster", "wildfire",
        "--bbox", "-121.0,38.0,-120.0,39.0", "--region-name", "California test area",
        "--before-from", "2024-07-01", "--before-to", "2024-07-10",
        "--after-from", "2024-07-15", "--after-to", "2024-07-25",
    ])
    settings = rp.settings_from_args(
        args, verbose=False, base_config={"dates": None, "bbox": None, "file_values": {}},
    )
    assert settings["disaster_type"] == "wildfire"
    assert settings["region_name"] == "California test area"
    assert settings["target_epsg"] == 32610
    assert settings["bbox"] == [-121.0, 38.0, -120.0, 39.0]
    assert settings["dates_source"] == "fixed"
    meta = build_metadata(settings, "sentinel-2", "S2MSI2A", {"valid_common_percentage": 90}, ["dnbr_change.tif"])
    text = json.dumps(meta)
    assert "Nashik" not in text
    assert meta["location"] == "California test area"
    assert meta["disaster_type"] == "wildfire"
    assert meta["crs"] == "EPSG:32610"
    assert meta["bbox_wgs84"] == [-121.0, 38.0, -120.0, 39.0]
    # rolling settings via CLI
    roll_args = rp.parse_args([
        "--disaster", "drought", "--lat", "34.1", "--lon", "-118.3", "--radius-km", "15",
        "--rolling", "--rolling-recent-days", "5", "--rolling-baseline-days", "14",
        "--rolling-gap-days", "2",
    ])
    roll_settings = rp.settings_from_args(
        roll_args, verbose=False, base_config={"dates": None, "bbox": None, "file_values": {}},
    )
    assert roll_settings["dates_source"] == "rolling"
    assert roll_settings["after_to"] == str(date.today())
    assert roll_settings["target_crs"].startswith("EPSG:")


def test_cli_rejects_bad_combinations():
    for argv in (
        ["--rolling", "--before-from", "2024-01-01", "--before-to", "2024-01-02",
         "--after-from", "2024-01-03", "--after-to", "2024-01-04"],
        ["--lat", "20.0"],
        ["--bbox", "73.9,19.9,73.7,20.1"],
        ["--bbox", "1,2,3"],
        ["--disaster", "meteor"],
    ):
        try:
            rp.parse_args(argv)
        except SystemExit:
            continue
        raise AssertionError(f"accepted invalid CLI args: {argv}")


def test_sar_refuses_non_flood_disasters_honestly():
    settings = {
        "disaster_type": "wildfire", "region_name": "Test", "bbox": [0, 0, 1, 1],
        "target_epsg": 32631, "target_crs": "EPSG:32631",
    }
    try:
        rp.run_sentinel1_flow(None, settings)
    except RuntimeError as exc:
        assert "flood only" in str(exc) and "wildfire" in str(exc)
    else:
        raise AssertionError("SAR accepted a non-flood disaster")


def test_tiff_validation_uses_aoi_epsg():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "x.tif")
        with rasterio.open(
            path, "w", driver="GTiff", width=8, height=8, count=6, dtype="float32",
            crs="EPSG:32610", transform=from_origin(400000, 4500000, 10, 10),
        ) as dst:
            dst.write(np.zeros((6, 8, 8), dtype="float32"))
        _validate_satellite_tiff(path, expected_resolution_m=10, quiet=True, expected_epsg=32610)
        try:
            _validate_satellite_tiff(path, expected_resolution_m=10, quiet=True, expected_epsg=32643)
        except RuntimeError as exc:
            assert "EPSG:32643" in str(exc)
        else:
            raise AssertionError("wrong CRS accepted")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"  PASS  {fn.__name__}")
    print(f"GENERALIZED CLI TESTS PASSED ({len(tests)} tests)")
