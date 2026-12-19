"""Drought NDVI temporal change screening analyzer."""
import os, numpy as np
from src.analysis import save_geotiff
from src.disasters.base import BaseDisasterAnalyzer

class DroughtDisasterAnalyzer(BaseDisasterAnalyzer):
    disaster_type = "drought"
    index_names = ("NDVI",)

    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        min_valid = float(kwargs.get("min_valid_percent", 20.0))
        drop_thresh = float(kwargs.get("drought_change_threshold", -0.10))
        ndvi_pre = self.normalized_diff(before["nir"], before["red"], before["valid"])
        ndvi_post = self.normalized_diff(after["nir"], after["red"], after["valid"])
        common = before["valid"] & after["valid"] & np.isfinite(ndvi_pre) & np.isfinite(ndvi_post)
        pct = 100.0 * float(common.sum()) / max(common.size, 1)
        if common.sum() == 0 or pct < min_valid:
            raise ValueError(f"Only {pct:.2f}% clear pixels in both images.")
        diff = np.full(ndvi_pre.shape, np.nan, dtype="float32")
        diff[common] = ndvi_post[common] - ndvi_pre[common]
        stressed = common & (diff <= drop_thresh)
        os.makedirs(output_dir, exist_ok=True)
        save_geotiff(os.path.join(output_dir, "ndvi_change.tif"), diff, before["profile"])
        save_geotiff(os.path.join(output_dir, "potential_drought_stress.tif"), np.where(common, stressed.astype("float32"), np.nan), before["profile"])
        return {
            "method": "NDVI temporal vegetation change screening",
            "valid_common_percentage": round(pct, 2),
            "valid_common_pixels": int(common.sum()),
            "total_pixels": int(common.size),
            "pixel_area_m2": round(abs(float(before["profile"]["transform"].a * before["profile"]["transform"].e - before["profile"]["transform"].b * before["profile"]["transform"].d)), 4),
            "potential_stress_pixels": int(stressed.sum()),
            "warning": "Potential vegetation-vigour decline only, not confirmed drought.",
        }
