"""Wildfire NBR / dNBR potential burn-severity analyzer."""
import os, numpy as np
from src.analysis import save_geotiff
from src.disasters.base import BaseDisasterAnalyzer

class WildfireDisasterAnalyzer(BaseDisasterAnalyzer):
    disaster_type = "wildfire"
    index_names = ("NBR", "dNBR")

    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        min_valid = float(kwargs.get("min_valid_percent", 20.0))
        thresh = float(kwargs.get("dnbr_threshold", 0.10))
        swir_pre = before.get("swir2", before["red"])
        swir_post = after.get("swir2", after["red"])
        nbr_pre = self.normalized_diff(before["nir"], swir_pre, before["valid"])
        nbr_post = self.normalized_diff(after["nir"], swir_post, after["valid"])
        common = before["valid"] & after["valid"] & np.isfinite(nbr_pre) & np.isfinite(nbr_post)
        pct = 100.0 * float(common.sum()) / max(common.size, 1)
        if common.sum() == 0 or pct < min_valid:
            raise ValueError(f"Only {pct:.2f}% clear pixels in both images.")
        dnbr = np.full(nbr_pre.shape, np.nan, dtype="float32")
        dnbr[common] = nbr_pre[common] - nbr_post[common]
        pot_burn = common & (dnbr >= thresh)
        os.makedirs(output_dir, exist_ok=True)
        save_geotiff(os.path.join(output_dir, "dnbr_change.tif"), dnbr, before["profile"])
        save_geotiff(os.path.join(output_dir, "potential_burn.tif"), np.where(common, pot_burn.astype("float32"), np.nan), before["profile"])
        return {
            "method": "NBR / dNBR potential burn screening",
            "valid_common_percentage": round(pct, 2),
            "valid_common_pixels": int(common.sum()),
            "total_pixels": int(common.size),
            "pixel_area_m2": round(abs(float(before["profile"]["transform"].a * before["profile"]["transform"].e - before["profile"]["transform"].b * before["profile"]["transform"].d)), 4),
            "potential_burned_pixels": int(pot_burn.sum()),
            "warning": "Potential burn-related change only, not verified wildfire damage.",
        }
