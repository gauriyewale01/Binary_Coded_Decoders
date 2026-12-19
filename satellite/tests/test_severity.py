"""Severity scoring and before/after preview output tests (offline)."""
import os
import sys
import tempfile

import numpy as np
import rasterio
from rasterio.transform import from_origin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.severity import compute_severity
from src.metadata import build_metadata
from run_pipeline import run_disaster_analysis
from src.sentinel1 import run_sar_flood_analysis


def test_flood_severity_levels_and_score():
    def sev(pixels, valid=10000):
        return compute_severity("flood", {"potential_new_water_pixels": pixels, "valid_common_pixels": valid, "pixel_area_m2": 100})
    assert sev(0)["level"] == "minimal" and sev(0)["score"] == 0
    assert sev(20)["level"] == "minimal"        # 0.2%
    assert sev(100)["level"] == "low"           # 1%
    assert sev(500)["level"] == "high"          # 5% boundary
    assert sev(1500)["level"] == "severe"       # 15%
    assert sev(500)["affected_percent"] == 5.0
    assert sev(500)["affected_area_hectares"] == 5.0
    assert 0 <= sev(9999)["score"] <= 100 and sev(9999)["level"] == "severe"
    assert 0 < sev(100)["score"] < sev(1500)["score"] <= 100
    assert "thresholds" in sev(100)["basis"].lower()


def test_flood_severity_accepts_sar_metric_key():
    sar = compute_severity("flood", {"potential_new_flood_pixels": 300, "valid_common_pixels": 10000, "valid_common_percentage": 92.0})
    assert sar["metric"] == "potential_new_flood_pixels"
    assert sar["affected_percent"] == 3.0
    assert sar["level"] == "moderate"


def test_each_disaster_type_scores_its_own_metric():
    cases = {
        "wildfire": "potential_burned_pixels",
        "drought": "potential_stress_pixels",
        "landslide": "potential_disturbance_pixels",
        "cyclone": "potential_impact_pixels",
    }
    for disaster, key in cases.items():
        result = {key: 500, "valid_common_pixels": 10000}
        sev = compute_severity(disaster, result)
        assert sev["disaster_type"] == disaster
        assert sev["metric"] == key
        assert sev["level"] in ("low", "moderate", "high")
        assert sev["basis"]


def test_unknown_when_result_has_no_metrics():
    sev = compute_severity("wildfire", {"valid_common_percentage": 80})
    assert sev["level"] == "unknown" and sev["score"] is None
    assert compute_severity("flood", None)["level"] == "unknown"


def test_metadata_includes_computed_severity():
    meta = build_metadata(
        {"disaster_type": "wildfire", "region_name": "Test AOI", "aoi": {"type": "bbox", "bbox": [0, 0, 1, 1]},
         "before_from": "2024-01-01", "before_to": "2024-01-05", "after_from": "2024-01-10", "after_to": "2024-01-15"},
        "sentinel-2", "S2MSI2A",
        {"valid_common_percentage": 90, "valid_common_pixels": 1000, "potential_burned_pixels": 100},
        ["dnbr_change.tif"],
    )
    assert meta["severity"]["level"] == "high"
    assert meta["severity"]["affected_percent"] == 10.0


def _write_s2(path, cube, profile):
    with rasterio.open(path, "w", driver="GTiff", height=profile["height"], width=profile["width"],
                       count=6, dtype="float32", crs=profile["crs"], transform=profile["transform"]) as dst:
        dst.write(cube.astype("float32"))


def test_optical_disaster_writes_before_and_after_previews():
    h = w = 16
    profile = {"height": h, "width": w, "crs": "EPSG:32643", "transform": from_origin(400000, 2200000, 10, 10)}
    before = np.zeros((6, h, w), dtype="float32")
    before[0] = 0.05; before[1] = 0.10; before[2] = 0.08; before[3] = 0.45
    before[4] = 4; before[5] = 1  # SCL vegetation, data mask valid
    after = before.copy()
    after[2] = 0.25; after[3] = 0.15
    after[2, 4:8, 4:8] = 0.35; after[3, 4:8, 4:8] = 0.08
    with tempfile.TemporaryDirectory() as tmp:
        b_path = os.path.join(tmp, "before.tif")
        a_path = os.path.join(tmp, "after.tif")
        _write_s2(b_path, before, profile)
        _write_s2(a_path, after, profile)
        out = os.path.join(tmp, "out")
        params = {"min_valid_percent": 50, "ndwi_threshold": -0.1, "change_threshold": 0.1,
                  "dnbr_threshold": 0.2, "drought_change_threshold": 0.15, "slope_threshold_deg": 25}
        result, output_files = run_disaster_analysis("wildfire", b_path, a_path, out, params, region_label="Test AOI")
        assert result["potential_burned_pixels"] > 0
        for name in ("before_preview.png", "after_preview.png", "change_map.png"):
            assert os.path.isfile(os.path.join(out, name)), name
            assert name in output_files
        sev = compute_severity("wildfire", result)
        assert sev["level"] != "unknown"


def test_sar_flood_writes_before_and_after_previews():
    h = w = 16
    profile = {"height": h, "width": w, "crs": "EPSG:32643", "transform": from_origin(400000, 2200000, 10, 10)}
    before = np.full((3, h, w), 0.05, dtype="float32")  # linear VV ~ -13 dB
    before[1] = 0.04
    before[2] = 1
    after = before.copy()
    after[0, 4:8, 4:8] = 0.005  # much lower backscatter -> water-like
    after[1, 4:8, 4:8] = 0.001
    with tempfile.TemporaryDirectory() as tmp:
        b_path = os.path.join(tmp, "s1_before.tif")
        a_path = os.path.join(tmp, "s1_after.tif")
        for path, arr in ((b_path, before), (a_path, after)):
            with rasterio.open(path, "w", driver="GTiff", height=h, width=w, count=3,
                               dtype="float32", crs=profile["crs"], transform=profile["transform"]) as dst:
                dst.write(arr)
        out = os.path.join(tmp, "out")
        result = run_sar_flood_analysis(
            b_path, a_path, out, water_db=-16.0, change_db=-3.0, speckle_window=1,
            min_valid_percent=50, min_patch_pixels=2, region_label="Test AOI",
        )
        for name in ("before_preview.png", "after_preview.png", "change_map.png"):
            assert os.path.isfile(os.path.join(out, name)), name
        sev = compute_severity("flood", result)
        assert sev["metric"] == "potential_new_flood_pixels"
        assert sev["level"] != "unknown"
