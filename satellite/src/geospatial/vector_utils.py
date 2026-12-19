"""AOI parsing, validation, CRS/UTM selection, and coordinate utilities.

Any area on Earth can be analysed: a bounding box, a point + radius, or a
GeoJSON polygon/feature/feature collection. Coordinates are validated in WGS84
(longitude/latitude degrees) and the UTM zone is derived from the AOI centroid.
"""
import json
import math
import os

MAX_RADIUS_KM = 1000.0
SUPPORTED_GEOMETRY_TYPES = (
    "Point", "MultiPoint", "LineString", "MultiLineString",
    "Polygon", "MultiPolygon",
)


def utm_epsg_from_lon_lat(lon: float, lat: float) -> int:
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0 else 32700) + zone


def _validate_lon(value, label="longitude") -> float:
    try:
        lon = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number in [-180, 180].") from None
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"{label}={value!r} is outside [-180, 180].")
    return lon


def _validate_lat(value, label="latitude") -> float:
    try:
        lat = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number in [-90, 90].") from None
    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        raise ValueError(f"{label}={value!r} is outside [-90, 90].")
    return lat


def validate_bbox(parts):
    if len(parts) != 4:
        raise ValueError("Bounding box must have 4 values: west,south,east,north.")
    west = _validate_lon(parts[0], "west")
    south = _validate_lat(parts[1], "south")
    east = _validate_lon(parts[2], "east")
    north = _validate_lat(parts[3], "north")
    if not (west < east):
        raise ValueError("Bounding box must satisfy west < east.")
    if not (south < north):
        raise ValueError("Bounding box must satisfy south < north.")
    return [west, south, east, north]


def parse_bbox_string(text: str):
    try:
        parts = [float(v.strip()) for v in str(text).split(",")]
    except (TypeError, ValueError):
        raise ValueError(
            "Bounding box must be four comma-separated numbers: west,south,east,north."
        ) from None
    return validate_bbox(parts)


def parse_polygon_coords(points):
    """Validate a list of [lon, lat] (or {lon, lat}) vertices and return them."""
    if not isinstance(points, (list, tuple)) or len(points) < 3:
        raise ValueError("A polygon needs at least 3 [longitude, latitude] vertices.")
    cleaned = []
    for index, point in enumerate(points):
        if isinstance(point, dict):
            point = [point.get("lon", point.get("lng")), point.get("lat")]
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ValueError(f"Polygon vertex {index} must be [longitude, latitude].")
        cleaned.append([
            _validate_lon(point[0], f"polygon vertex {index} longitude"),
            _validate_lat(point[1], f"polygon vertex {index} latitude"),
        ])
    return cleaned


def bbox_from_point(lat: float, lon: float, radius_km: float = 10.0):
    lat = _validate_lat(lat)
    lon = _validate_lon(lon)
    try:
        radius_km = float(radius_km)
    except (TypeError, ValueError):
        raise ValueError("radius_km must be a number.") from None
    if not math.isfinite(radius_km) or radius_km <= 0 or radius_km > MAX_RADIUS_KM:
        raise ValueError(f"radius_km must be greater than 0 and at most {MAX_RADIUS_KM:g} km.")
    dlat = radius_km / 111.32
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    dlon = radius_km / (111.32 * cos_lat)
    if lat - dlat < -90 or lat + dlat > 90:
        raise ValueError("radius_km is too large for this latitude (exceeds the pole).")
    return [
        round(max(-180.0, lon - dlon), 6),
        round(max(-90.0, lat - dlat), 6),
        round(min(180.0, lon + dlon), 6),
        round(min(90.0, lat + dlat), 6),
    ]


def _extract_coords(geom):
    if not isinstance(geom, dict):
        raise ValueError("GeoJSON geometry must be an object.")
    gtype = geom.get("type")
    coords = geom.get("coordinates", [])
    if gtype == "Point":
        return [coords]
    if gtype in ("LineString", "MultiPoint"):
        return list(coords)
    if gtype in ("Polygon", "MultiLineString"):
        return [pt for ring in coords for pt in ring]
    if gtype == "MultiPolygon":
        return [pt for poly in coords for ring in poly for pt in ring]
    raise ValueError(
        f"Unsupported GeoJSON geometry type: {gtype!r}. "
        f"Use one of: {', '.join(SUPPORTED_GEOMETRY_TYPES)}."
    )


def bbox_from_geojson_data(data):
    if not isinstance(data, dict):
        raise ValueError("GeoJSON must be a JSON object.")
    dtype = data.get("type")
    if dtype == "FeatureCollection":
        features = data.get("features") or []
        if not isinstance(features, list) or not features:
            raise ValueError("GeoJSON FeatureCollection has no features.")
        pts = []
        for feat in features:
            if not isinstance(feat, dict) or not feat.get("geometry"):
                raise ValueError("Every GeoJSON feature must have a geometry.")
            pts.extend(_extract_coords(feat["geometry"]))
    elif dtype == "Feature":
        if not data.get("geometry"):
            raise ValueError("GeoJSON Feature has no geometry.")
        pts = _extract_coords(data["geometry"])
    else:
        pts = _extract_coords(data)
    if not pts:
        raise ValueError("GeoJSON geometry contains no coordinates.")
    lons, lats = [], []
    for point in pts:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ValueError("GeoJSON coordinates must be [longitude, latitude] pairs.")
        lons.append(_validate_lon(point[0]))
        lats.append(_validate_lat(point[1]))
    return validate_bbox([min(lons), min(lats), max(lons), max(lats)])


def load_aoi_geojson(path: str):
    if not os.path.isfile(path):
        raise FileNotFoundError(f"AOI GeoJSON file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bbox = bbox_from_geojson_data(data)
    return {"bbox": bbox, "source": path, "geojson": data}


def _aoi_result(bbox, source):
    clon = (bbox[0] + bbox[2]) / 2.0
    clat = (bbox[1] + bbox[3]) / 2.0
    epsg = utm_epsg_from_lon_lat(clon, clat)
    return {
        "bbox": bbox,
        "center": [clon, clat],
        "target_crs": f"EPSG:{epsg}",
        "target_epsg": epsg,
        "source": source,
    }


def resolve_aoi(aoi_file=None, bbox_str=None, point_lat=None, point_lon=None,
                radius_km=10.0, fallback_bbox_str=None, bbox=None,
                polygon=None, geojson=None):
    """Resolve any supported AOI description into bbox/center/UTM CRS.

    Supported inputs (first match wins):
      * GeoJSON file path (``aoi_file``) or GeoJSON dict (``geojson``)
      * bbox list/tuple (``bbox``) or comma-separated string (``bbox_str``)
      * polygon vertex list (``polygon``)
      * point + radius (``point_lat`` + ``point_lon`` + ``radius_km``)
      * optional fallback bbox (``fallback_bbox_str``, e.g. from satellite/.env)
    """
    if aoi_file:
        loaded = load_aoi_geojson(aoi_file)
        return _aoi_result(loaded["bbox"], aoi_file)
    if geojson is not None:
        return _aoi_result(bbox_from_geojson_data(geojson), "geojson")
    if polygon is not None:
        points = parse_polygon_coords(polygon)
        lons = [p[0] for p in points]
        lats = [p[1] for p in points]
        return _aoi_result(validate_bbox([min(lons), min(lats), max(lons), max(lats)]), "polygon")
    if bbox is not None:
        parts = list(bbox) if not isinstance(bbox, str) else parse_bbox_string(bbox)
        return _aoi_result(validate_bbox(parts), "bbox")
    if bbox_str:
        return _aoi_result(parse_bbox_string(bbox_str), "bbox")
    if point_lat is not None and point_lon is not None:
        bbox_values = bbox_from_point(float(point_lat), float(point_lon), float(radius_km))
        return _aoi_result(
            bbox_values,
            f"point({float(point_lat):.5f},{float(point_lon):.5f},r={float(radius_km):g}km)",
        )
    if fallback_bbox_str:
        return _aoi_result(parse_bbox_string(fallback_bbox_str), "env_default")
    raise ValueError(
        "No study area supplied. Provide a bbox, a point with radius, or a "
        "GeoJSON polygon/feature."
    )
