"""Flood analyzer wrapping existing Sentinel-2 NDWI flood pipeline."""
from src.analysis import run_flood_analysis
from src.disasters.base import BaseDisasterAnalyzer

class FloodDisasterAnalyzer(BaseDisasterAnalyzer):
    disaster_type = "flood"
    index_names = ("NDWI",)

    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        return run_flood_analysis(
            before_path=kwargs["before_path"],
            after_path=kwargs["after_path"],
            output_dir=output_dir,
            ndwi_threshold=kwargs.get("ndwi_threshold", 0.20),
            change_threshold=kwargs.get("change_threshold", 0.15),
            min_valid_percent=kwargs.get("min_valid_percent", 20.0),
            region_label=kwargs.get("region_label"),
        )
