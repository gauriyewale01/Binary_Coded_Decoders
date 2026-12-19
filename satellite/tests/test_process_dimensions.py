"""Regression tests for Copernicus Process API dimension sizing."""
from src.copernicus import _effective_resolution, _projected_bbox


def test_resolution_never_finer_than_requested():
    bbox = (73.7, 19.9, 73.9, 20.1)
    assert _effective_resolution(bbox, 60) == 60


def test_large_aoi_is_coarsened_to_fit_without_changing_bounds():
    bbox = (73.0, 19.0, 74.0, 20.0)
    bounds_before = _projected_bbox(bbox)
    resolution = _effective_resolution(bbox, 10)
    width = (bounds_before[2] - bounds_before[0]) / resolution
    height = (bounds_before[3] - bounds_before[1]) / resolution
    assert width <= 2400
    assert height <= 2400
    assert bounds_before == _projected_bbox(bbox)
