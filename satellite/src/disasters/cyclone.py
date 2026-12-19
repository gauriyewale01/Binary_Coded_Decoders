"""Cyclone water-inundation + vegetation-disturbance screening analyzer."""
import os, numpy as np
from src.analysis import save_geotiff
from src.disasters.base import BaseDisasterAnalyzer

class CycloneDisasterAnalyzer(BaseDisasterAnalyzer):
    disaster_type = "cyclone"
    index_names = ("NDWI_CHANGE", "NDVI_CHANGE")

    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        min_valid = float(kwargs.get("min_valid_percent", 20.0))
        ndwi_pre = self.normalized_diff(before["green"], before["nir"], before["valid"])
        ndwi_post = self.normalized_diff(after["green"], after["nir"], after["valid"])
        ndvi_pre = self.normalized_diff(before["nir"], before["red"], before["valid"])
        ndvi_post = self.normalized_diff(after["nir"], after["red"], after["valid"])
        common = before["valid"] & after["valid"] & np.isfinite(ndwi_post) & np.isfinite(ndvi_post)
        pct = 100.0 * float(common.sum()) / max(common.size, 1)
        if common.sum() == 0 or pct < min_valid:
            raise ValueError(f"Only {pct:.2f}% clear pixels in both images.")
        water_chg = np.full(ndwi_pre.shape, np.nan, dtype="float32")
        veg_chg = np.full(ndvi_pre.shape, np.nan, dtype="float32")
        water_chg[common] = ndwi_post[common] - ndwi_pre[common]
        veg_chg[common] = ndvi_post[common] - ndvi_pre[common]
        impact = common & ((water_chg > float(kwargs.get("change_threshold", 0.15))) | (veg_chg <= float(kwargs.get("drought_change_threshold", -0.10))))
        os.makedirs(output_dir, exist_ok=True)
        save_geotiff(os.path.join(output_dir, "potential_cyclone_impact.tif"), np.where(common, impact.astype("float32"), np.nan), before["profile"])
        return {
            "method": "NDWI inundation + NDVI vegetation disturbance screening",
            "valid_common_percentage": round(pct, 2),
            "valid_common_pixels": int(common.sum()),
            "total_pixels": int(common.size),
            "pixel_area_m2": round(abs(float(before["profile"]["transform"].a * before["profile"]["transform"].e - before["profile"]["transform"].b * before["profile"]["transform"].d)), 4),
            "potential_impact_pixels": int(impact.sum()),
            "warning": "Potential surface-water and canopy-disturbance indicators only, not verified cyclone damage.",
        }
