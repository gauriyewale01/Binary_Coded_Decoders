"""Landslide surface disturbance + DEM slope screening analyzer."""
import os, numpy as np
from src.analysis import save_geotiff
from src.disasters.base import BaseDisasterAnalyzer

class LandslideDisasterAnalyzer(BaseDisasterAnalyzer):
    disaster_type = "landslide"
    index_names = ("NDVI_CHANGE", "SLOPE_DEG")

    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        min_valid = float(kwargs.get("min_valid_percent", 20.0))
        slope_thresh = float(kwargs.get("slope_threshold_deg", 15.0))
        disturb_thresh = float(kwargs.get("drought_change_threshold", -0.10))
        ndvi_pre = self.normalized_diff(before["nir"], before["red"], before["valid"])
        ndvi_post = self.normalized_diff(after["nir"], after["red"], after["valid"])
        common = before["valid"] & after["valid"] & np.isfinite(ndvi_pre) & np.isfinite(ndvi_post)
        pct = 100.0 * float(common.sum()) / max(common.size, 1)
        if common.sum() == 0 or pct < min_valid:
            raise ValueError(f"Only {pct:.2f}% clear pixels in both images.")
        diff = np.full(ndvi_pre.shape, np.nan, dtype="float32")
        diff[common] = ndvi_post[common] - ndvi_pre[common]
        dem = kwargs.get("dem_array")
        if dem is not None:
            res = max(abs(float(before["profile"]["transform"].a)), 1.0)
            gy, gx = np.gradient(dem.astype("float32"), res, res)
            slope_deg = np.degrees(np.arctan(np.hypot(gx, gy)))
            steep = slope_deg >= slope_thresh
        else:
            steep = np.ones(ndvi_pre.shape, dtype=bool)
        cand = common & (diff <= disturb_thresh) & steep
        os.makedirs(output_dir, exist_ok=True)
        save_geotiff(os.path.join(output_dir, "potential_landslide.tif"), np.where(common, cand.astype("float32"), np.nan), before["profile"])
        return {
            "method": "NDVI disturbance + optional DEM slope screening",
            "valid_common_percentage": round(pct, 2),
            "valid_common_pixels": int(common.sum()),
            "total_pixels": int(common.size),
            "pixel_area_m2": round(abs(float(before["profile"]["transform"].a * before["profile"]["transform"].e - before["profile"]["transform"].b * before["profile"]["transform"].d)), 4),
            "potential_disturbance_pixels": int(cand.sum()),
            "warning": "Potential terrain/vegetation disturbance only, not verified landslide.",
        }
