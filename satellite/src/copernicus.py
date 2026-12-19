import os
import math
import random
import time
import requests
from dotenv import load_dotenv

# Resolve .env relative to the project, not the shell's current directory.
from src.config import ENV_PATH
load_dotenv(dotenv_path=ENV_PATH, override=True)

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/"
    "auth/realms/CDSE/protocol/openid-connect/token"
)
CATALOG_URL = "https://sh.dataspace.copernicus.eu/catalog/v1/search"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/process/v1"

def get_access_token():
    # Read credentials at call time so .env loading/order cannot leave stale
    # module-level values behind.
    client_id = os.getenv("CDSE_CLIENT_ID")
    client_secret = os.getenv("CDSE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "CDSE credentials missing. Add CDSE_CLIENT_ID and "
            "CDSE_CLIENT_SECRET to satellite/.env. Do not share that file."
        )
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(
            f"Copernicus authentication failed: "
            f"{response.status_code} {response.text[:500]}"
        )
    return response.json()["access_token"]


def search_scenes(token, bbox, date_from, date_to):
    """Return Sentinel-2 L2A catalog candidates, best cloud estimate first."""
    scenes = []
    for feature in _catalog_features(
        token, "sentinel-2-l2a", bbox, date_from, date_to
    ):
        props = feature.get("properties", {})
        cloud = props.get("eo:cloud_cover")
        scenes.append({
            "id": feature.get("id"),
            "date": props.get("datetime"),
            "cloud_cover": float(cloud) if cloud is not None else None,
            "platform": props.get("platform"),
        })

    scenes.sort(
        key=lambda s: s["cloud_cover"]
        if s["cloud_cover"] is not None else 101
    )
    return scenes


def _catalog_features(token, collection, bbox, date_from, date_to, max_pages=5):
    """Return raw catalog features for a collection, following pagination."""
    features, next_token = [], None
    for _ in range(max_pages):
        payload = {
            "collections": [collection],
            "datetime": f"{date_from}T00:00:00Z/{date_to}T23:59:59Z",
            "bbox": bbox,
            "limit": 100,
        }
        if next_token is not None:
            payload["next"] = next_token
        response = requests.post(
            CATALOG_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=90,
        )
        if not response.ok:
            raise RuntimeError(
                f"Catalog search failed: {response.status_code} "
                f"{response.text[:1000]}"
            )
        body = response.json()
        features.extend(body.get("features", []))
        next_token = (body.get("context") or {}).get("next")
        if next_token is None:
            break
    return features


def _first_property(props, *names):
    for name in names:
        if props.get(name) is not None:
            return props[name]
    return None


def search_sentinel1_scenes(token, bbox, date_from, date_to):
    """
    Return Sentinel-1 GRD (IW, dual-pol VV+VH, high resolution) catalog
    candidates, oldest first. Orbit metadata is used to pair acquisitions
    with matching viewing geometry. Fields the catalog does not provide are
    left as None rather than guessed.
    """
    scenes = []
    for feature in _catalog_features(
        token, "sentinel-1-grd", bbox, date_from, date_to
    ):
        props = feature.get("properties", {})

        mode = _first_property(props, "sar:instrument_mode", "s1:instrument_mode")
        if mode is not None and str(mode).upper() != "IW":
            continue
        resolution = _first_property(props, "s1:resolution")
        if resolution is not None and str(resolution).upper() != "HIGH":
            continue
        pol = _first_property(props, "s1:polarization", "sar:polarizations")
        if pol is not None:
            pol_text = str(pol).upper()
            if pol_text != "DV" and not ("VV" in pol_text and "VH" in pol_text):
                continue

        orbit_state = _first_property(props, "sat:orbit_state", "s1:orbit_state")
        rel_orbit = _first_property(props, "sat:relative_orbit", "s1:relative_orbit")
        scenes.append({
            "id": feature.get("id"),
            "date": props.get("datetime"),
            "platform": props.get("platform"),
            "orbit_state": str(orbit_state).lower() if orbit_state else None,
            "relative_orbit": int(rel_orbit) if rel_orbit is not None else None,
            "polarization": str(pol) if pol is not None else None,
        })

    scenes.sort(key=lambda s: s["date"] or "")
    return scenes


EVALSCRIPT = r"""
//VERSION=3
function setup() {
  return {
    input: ["B02", "B03", "B04", "B08", "SCL", "dataMask"],
    output: { bands: 6, sampleType: "FLOAT32" }
  };
}
function evaluatePixel(sample) {
  return [
    sample.B02, sample.B03, sample.B04,
    sample.B08, sample.SCL, sample.dataMask
  ];
}
"""


S1_EVALSCRIPT = r"""
//VERSION=3
function setup() {
  return {
    input: ["VV", "VH", "dataMask"],
    output: { bands: 3, sampleType: "FLOAT32" }
  };
}
function evaluatePixel(sample) {
  return [sample.VV, sample.VH, sample.dataMask];
}
"""


class _RetryableHTTPError(RuntimeError):
    """Temporary HTTP failure (429/5xx) - safe to retry."""

    def __init__(self, status_code, message, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class _FatalDownloadError(RuntimeError):
    """An HTTP response that must not be retried (e.g. 400, 403, 404)."""


class _IncompleteDownloadError(RuntimeError):
    """Fewer bytes arrived than the server announced - retry."""


class _AuthExpiredError(RuntimeError):
    """HTTP 401 - the OAuth token expired; refresh it once and retry."""


RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _is_tiff(path):
    """Check the TIFF/BigTIFF byte-order and magic-number signature."""
    with open(path, "rb") as stream:
        header = stream.read(4)
    return header in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def _validate_satellite_tiff(
    path, expected_resolution_m=None, quiet=False, expected_bands=6,
    expected_epsg=32643,
):
    """Open and validate a complete Process API GeoTIFF (default: 6 bands)."""
    import rasterio

    if not os.path.isfile(path) or os.path.getsize(path) < 8:
        raise RuntimeError("Downloaded response is empty or too small to be a TIFF.")
    if not _is_tiff(path):
        raise RuntimeError("Process API response is not a TIFF (invalid TIFF signature).")

    try:
        with rasterio.open(path) as src:
            if src.count != expected_bands:
                raise RuntimeError(
                    f"Expected {expected_bands} output bands, received {src.count}."
                )
            if src.crs is None or src.crs.to_epsg() != int(expected_epsg):
                raise RuntimeError(
                    f"Expected EPSG:{int(expected_epsg)} output; got {src.crs}."
                )
            if src.width <= 0 or src.height <= 0:
                raise RuntimeError("Downloaded TIFF has invalid dimensions.")
            if expected_resolution_m is not None:
                for size in src.res:
                    if abs(size - expected_resolution_m) > 0.05 * expected_resolution_m:
                        raise RuntimeError(
                            f"Expected ~{expected_resolution_m} m pixels; "
                            f"got {src.res}."
                        )
            # Decode every block of every band so a truncated TIFF that still
            # opens cannot be accepted. Reads block-by-block, never the whole
            # raster at once.
            for _, window in src.block_windows(1):
                src.read(window=window)
            if not quiet:
                print(
                    f"Validated TIFF: {src.width}x{src.height}, "
                    f"{src.crs}, pixel size {src.res}"
                )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Downloaded TIFF is unreadable or incomplete: {exc}") from exc


def _target_epsg_for_bbox(bbox):
    """UTM EPSG code of an AOI, derived from the bbox centroid."""
    from src.geospatial.vector_utils import utm_epsg_from_lon_lat

    west, south, east, north = bbox
    return utm_epsg_from_lon_lat((west + east) / 2.0, (south + north) / 2.0)


def _projected_bbox(bbox, target_epsg=None):
    from pyproj import Transformer

    epsg = int(target_epsg) if target_epsg else _target_epsg_for_bbox(bbox)
    transformer = Transformer.from_crs(
        "EPSG:4326", f"EPSG:{epsg}", always_xy=True
    )
    west, south, east, north = bbox
    corners = [
        transformer.transform(west, south),
        transformer.transform(west, north),
        transformer.transform(east, south),
        transformer.transform(east, north),
    ]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    return [min(xs), min(ys), max(xs), max(ys)]


def _stream_to_part_file(response, part_path):
    """Write a streamed response to disk and confirm every byte arrived."""
    with open(part_path, "wb") as file:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                file.write(chunk)
        file.flush()
        os.fsync(file.fileno())

    # Content-Length counts the bytes on the wire. If the server announced a
    # length and we received fewer, the transfer was cut short.
    announced = response.headers.get("Content-Length")
    if announced and announced.isdigit():
        try:
            received = response.raw.tell()
        except Exception:
            received = None
        if received is not None and received < int(announced):
            raise _IncompleteDownloadError(
                f"Incomplete download: received {received} of "
                f"{announced} bytes."
            )


def _download_tiff(token, payload, output_path, validate, max_attempts=4):
    """
    POST a Process API request and stream the TIFF response to disk safely.

    The response is streamed to a .part file, validated, then atomically moved
    into place. Transient network/HTTP failures are retried with exponential
    backoff; an expired OAuth token is refreshed once.
    """
    output_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(output_dir, exist_ok=True)
    part_path = output_path + ".part"
    last_error = None
    token_refreshed = False

    def _remove_part():
        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except OSError:
                pass

    attempt = 0
    while attempt < max_attempts:
        attempt += 1
        # Never append to a partial response from an earlier attempt.
        _remove_part()
        retry_after = None

        try:
            with requests.post(
                PROCESS_URL,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "image/tiff",
                },
                json=payload,
                timeout=(30, 300),
                stream=True,
            ) as response:
                if response.status_code == 401:
                    raise _AuthExpiredError(
                        f"Process API rejected the token: {response.text[:300]}"
                    )
                if response.status_code in RETRYABLE_STATUSES:
                    raise _RetryableHTTPError(
                        response.status_code,
                        f"Process API temporary HTTP "
                        f"{response.status_code}: {response.text[:500]}",
                        retry_after=response.headers.get("Retry-After"),
                    )
                if not response.ok:
                    raise _FatalDownloadError(
                        f"Process API failed: "
                        f"{response.status_code} {response.text[:1500]}"
                    )

                content_type = response.headers.get("Content-Type", "").lower()
                if "json" in content_type or "text/" in content_type:
                    raise RuntimeError(
                        "Process API returned a non-TIFF response "
                        f"({content_type or 'unknown content type'}): "
                        f"{response.text[:1500]}"
                    )

                _stream_to_part_file(response, part_path)

            validate(part_path)
            os.replace(part_path, output_path)
            print(f"Saved {output_path}")
            return output_path

        except _FatalDownloadError:
            _remove_part()
            raise
        except _AuthExpiredError as exc:
            _remove_part()
            if token_refreshed:
                raise RuntimeError(
                    f"Authentication failed again after refreshing the token: {exc}"
                ) from exc
            print("Access token expired; requesting a new one...")
            token = get_access_token()
            token_refreshed = True
            attempt -= 1  # a token refresh is not a failed download attempt
            continue
        except _RetryableHTTPError as exc:
            last_error = exc
            retry_after = exc.retry_after
        except (
            requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            _IncompleteDownloadError,
        ) as exc:
            last_error = exc
        except Exception as exc:
            # A truncated/invalid TIFF or an unexpected body can also come
            # from a transfer that ended early, so it is retried too.
            last_error = exc

        _remove_part()

        if attempt >= max_attempts:
            break

        delay = min(2 ** attempt, 60)            # 2s, 4s, 8s, ...
        delay += random.uniform(0, 0.5 * delay)  # jitter
        if retry_after:
            try:
                delay = max(delay, min(float(retry_after), 60))
            except (TypeError, ValueError):
                pass
        print(
            f"Download attempt {attempt}/{max_attempts} failed: "
            f"{type(last_error).__name__}: {last_error}. "
            f"Retrying in {delay:.1f}s..."
        )
        time.sleep(delay)

    _remove_part()
    raise RuntimeError(
        f"Download failed after {max_attempts} attempts: {last_error}"
    ) from last_error


def _effective_resolution(bbox, requested_resolution_m, max_dimension=2400, target_epsg=None):
    """Coarsen pixels as needed to keep the complete projected AOI below the Process API limit.

    The AOI bounds are preserved; only pixel size changes. A 2,400-pixel target
    leaves headroom below the provider's 2,500-pixel hard limit.
    """
    min_x, min_y, max_x, max_y = _projected_bbox(bbox, target_epsg)
    required = max((max_x - min_x) / max_dimension, (max_y - min_y) / max_dimension)
    effective = max(float(requested_resolution_m), required)
    # Whole-metre resolution is predictable in metadata and avoids rounding up
    # to a dimension that still exceeds the API limit.
    return max(1, int(math.ceil(effective)))


def _output_block(resolution_m):
    return {
        "resx": resolution_m,
        "resy": resolution_m,
        "responses": [{
            "identifier": "default",
            "format": {"type": "image/tiff"},
        }],
    }


def _bounds_block(bbox, target_epsg=None):
    epsg = int(target_epsg) if target_epsg else _target_epsg_for_bbox(bbox)
    return {
        "bbox": _projected_bbox(bbox, epsg),
        "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{epsg}"},
    }


def download_satellite_image(
    token, bbox, scene_date, output_path,
    max_cloud=40, resolution_m=10, max_attempts=4, target_epsg=None,
):
    """Download one Sentinel-2 L2A acquisition day (6 bands) in the AOI's UTM zone."""
    epsg = int(target_epsg) if target_epsg else _target_epsg_for_bbox(bbox)
    effective_resolution = _effective_resolution(bbox, resolution_m, target_epsg=epsg)
    if effective_resolution != resolution_m:
        print(f"AOI exceeds Process API dimensions at {resolution_m} m; using {effective_resolution} m pixels without cropping.")
    payload = {
        "input": {
            "bounds": _bounds_block(bbox, epsg),
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {
                    "timeRange": {
                        "from": f"{scene_date}T00:00:00Z",
                        "to": f"{scene_date}T23:59:59Z",
                    },
                    "maxCloudCoverage": max_cloud,
                    "mosaickingOrder": "leastCC",
                },
            }],
        },
        "output": _output_block(effective_resolution),
        "evalscript": EVALSCRIPT,
    }
    quiet = resolution_m > 10  # low-res screening downloads stay terse
    return _download_tiff(
        token, payload, output_path,
        validate=lambda p: _validate_satellite_tiff(
            p, expected_resolution_m=effective_resolution, quiet=quiet,
            expected_bands=6, expected_epsg=epsg,
        ),
        max_attempts=max_attempts,
    )


def download_sentinel1_image(
    token, bbox, scene_date, output_path,
    resolution_m=10, orbit_direction=None, max_attempts=4, target_epsg=None,
):
    """
    Download one Sentinel-1 GRD acquisition day in the AOI's UTM zone.

    Output bands: VV, VH (linear sigma0, orthorectified with the Copernicus
    30 m DEM) and dataMask. SAR works through cloud, so no cloud filter exists.
    """
    data_filter = {
        "timeRange": {
            "from": f"{scene_date}T00:00:00Z",
            "to": f"{scene_date}T23:59:59Z",
        },
        "acquisitionMode": "IW",
        "polarization": "DV",
        "resolution": "HIGH",
    }
    if orbit_direction:
        data_filter["orbitDirection"] = str(orbit_direction).upper()

    epsg = int(target_epsg) if target_epsg else _target_epsg_for_bbox(bbox)
    effective_resolution = _effective_resolution(bbox, resolution_m, target_epsg=epsg)
    if effective_resolution != resolution_m:
        print(f"AOI exceeds Process API dimensions at {resolution_m} m; using {effective_resolution} m pixels without cropping.")

    payload = {
        "input": {
            "bounds": _bounds_block(bbox, epsg),
            "data": [{
                "type": "sentinel-1-grd",
                "dataFilter": data_filter,
                "processing": {
                    "backCoeff": "SIGMA0_ELLIPSOID",
                    "orthorectify": True,
                    "demInstance": "COPERNICUS_30",
                },
            }],
        },
        "output": _output_block(effective_resolution),
        "evalscript": S1_EVALSCRIPT,
    }
    return _download_tiff(
        token, payload, output_path,
        validate=lambda p: _validate_satellite_tiff(
            p, expected_resolution_m=effective_resolution, expected_bands=3,
            expected_epsg=epsg,
        ),
        max_attempts=max_attempts,
    )
