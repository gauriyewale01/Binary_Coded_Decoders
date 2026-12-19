"""Unit tests for generalized AEGIS AOI, settings, and disaster modules."""
import json, os, sys, tempfile
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.geospatial.vector_utils import resolve_aoi, utm_epsg_from_lon_lat
from src.disasters.wildfire import WildfireDisasterAnalyzer
from src.disasters.drought import DroughtDisasterAnalyzer
from src.disasters.landslide import LandslideDisasterAnalyzer
from src.disasters.cyclone import CycloneDisasterAnalyzer
from src.metadata import build_metadata, write_metadata

def make_synthetic_pair(h=16, w=16):
    valid = np.ones((h, w), dtype=bool)
    profile = {"driver": "GTiff", "width": w, "height": h, "count": 1, "dtype": "float32", "crs": "EPSG:32643", "transform": __import__("rasterio.transform").transform.from_origin(400000, 2200000, 10, 10)}
    before = {"blue": np.full((h, w), 0.05), "green": np.full((h, w), 0.10), "red": np.full((h, w), 0.08), "nir": np.full((h, w), 0.45), "valid": valid, "profile": profile}
    after = {"blue": np.full((h, w), 0.05), "green": np.full((h, w), 0.12), "red": np.full((h, w), 0.25), "nir": np.full((h, w), 0.15), "valid": valid, "profile": profile}
    after["red"][4:8, 4:8] = 0.35
    after["nir"][4:8, 4:8] = 0.08
    return before, after

def main():
    assert utm_epsg_from_lon_lat(73.8, 20.0) == 32643
    assert utm_epsg_from_lon_lat(-120.5, 38.5) == 32610
    aoi = resolve_aoi(bbox_str="-121.0,38.0,-120.0,39.0")
    assert aoi["target_crs"] == "EPSG:32610"

    with tempfile.TemporaryDirectory() as tmp:
        b, a = make_synthetic_pair()
        w_res = WildfireDisasterAnalyzer().analyze(b, a, os.path.join(tmp, "wf"))
        d_res = DroughtDisasterAnalyzer().analyze(b, a, os.path.join(tmp, "dr"))
        dem = np.tile(np.linspace(100, 300, 16, dtype="float32"), (16, 1))
        l_res = LandslideDisasterAnalyzer().analyze(b, a, os.path.join(tmp, "ls"), dem_array=dem)
        c_res = CycloneDisasterAnalyzer().analyze(b, a, os.path.join(tmp, "cy"))
        assert w_res["potential_burned_pixels"] > 0
        assert d_res["potential_stress_pixels"] > 0
        assert l_res["potential_disturbance_pixels"] >= 0
        assert c_res["potential_impact_pixels"] > 0
        meta = build_metadata({"disaster_type": "wildfire", "region_name": "California", "aoi": aoi, "before_from": "2024-07-01", "before_to": "2024-07-10", "after_from": "2024-07-15", "after_to": "2024-07-25", "target_crs": aoi["target_crs"]}, "sentinel-2", "S2MSI2A", w_res, ["dnbr_change.tif"])
        out_json = write_metadata(os.path.join(tmp, "meta.json"), meta)
        assert os.path.exists(out_json)
    print("GENERALIZED MODULE TESTS PASSED")

if __name__ == "__main__":
    main()
