"""
AEGIS offline test-suite (no credentials, no internet, never touches your .env).

    python tests\test_all.py
"""
import json, os, sys, tempfile, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --- isolate from the real .env BEFORE importing project code --------------
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP_ENV = os.path.join(tempfile.mkdtemp(), "test.env")
os.environ["AEGIS_ENV_FILE"] = TMP_ENV
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import rasterio
from rasterio.transform import from_origin

import mock_process_api as mock          # download-failure simulator
import src.copernicus as c
import src.sentinel1 as s1
import run_pipeline as rp

time.sleep = lambda s: None               # skip real back-off waits
BBOX = [73.70, 19.90, 73.90, 20.10]
RESULTS = []


def check(name, fn):
    try:
        fn()
        RESULTS.append((name, True, ""))
        print(f"  PASS  {name}")
    except Exception as exc:
        RESULTS.append((name, False, str(exc)))
        print(f"  FAIL  {name}\n        {type(exc).__name__}: {exc}")
        traceback.print_exc(limit=3)


# ======================================================== synthetic imagery
DAY_CLOUD = {}                 # S2: day -> cloudy fraction of the AOI
S1_FLOOD_DAYS = {"2024-08-26"}
FAIL_ONCE = set()
REQUEST_LOG = []
FLOOD_ROWS, FLOOD_COLS = slice(30, 60), slice(40, 80)


def _write(data, res, crs="EPSG:32643"):
    n = data.shape[1]
    path = tempfile.mktemp(suffix=".tif")
    with rasterio.open(path, "w", driver="GTiff", width=n, height=n,
                       count=data.shape[0], dtype="float32", crs=crs,
                       transform=from_origin(400000, 2200000, res, res),
                       tiled=True, blockxsize=16, blockysize=16) as d:
        d.write(data.astype("float32"))
    raw = open(path, "rb").read(); os.remove(path)
    return raw


def make_s2(day, res, crs="EPSG:32643"):
    n = int(1200 / res)
    d = np.zeros((6, n, n), dtype="float32")
    d[0], d[1], d[2], d[3], d[4], d[5] = 0.05, 0.10, 0.10, 0.30, 4, 1
    if day == "2024-08-27":                      # optical flood signal
        d[1, n//4:n//2, n//4:n//2] = 0.30
        d[3, n//4:n//2, n//4:n//2] = 0.05
    d[4, :int(n * DAY_CLOUD.get(day, 0)), :] = 9
    return _write(d, res, crs)


def make_s1(day, res, crs="EPSG:32643"):
    n = int(1200 / res)
    rng = np.random.default_rng(int(day.replace("-", "")))
    vv = np.full((n, n), 0.06)
    vh = np.full((n, n), 0.012)
    vv[100:106, :] = 0.003                       # permanent river
    vv[0:30, 0:15] = 0.004                       # radar shadow (dark on both dates)
    if day in S1_FLOOD_DAYS:
        vv[FLOOD_ROWS, FLOOD_COLS] = 0.004       # new flood water
        vh[FLOOD_ROWS, FLOOD_COLS] = 0.0008
    enl = 4.4                                    # realistic GRD speckle
    vv = vv * rng.gamma(enl, 1 / enl, (n, n))
    vh = vh * rng.gamma(enl, 1 / enl, (n, n))
    mask = np.ones((n, n)); mask[:, -4:] = 0     # swath edge with no data
    return _write(np.stack([vv, vh, mask]), res, crs)


def s1_feature(day, orbit, rel, **extra):
    props = {"datetime": f"{day}T12:50:10Z", "platform": "sentinel-1a",
             "sat:orbit_state": orbit, "sat:relative_orbit": rel,
             "sar:instrument_mode": "IW", "s1:polarization": "DV",
             "s1:resolution": "HIGH"}
    props.update(extra)
    return {"id": f"S1A_IW_GRDH_{day}_{orbit}_{rel}", "properties": props}


S1_CATALOG = [
    s1_feature("2024-08-12", "ascending", 5, **{"s1:resolution": "MEDIUM"}),   # dropped
    s1_feature("2024-08-13", "ascending", 5, **{"sar:instrument_mode": "EW"}), # dropped
    s1_feature("2024-08-14", "ascending", 5),
    s1_feature("2024-08-14", "ascending", 5),                                   # duplicate slice
    s1_feature("2024-08-17", "descending", 143),
    s1_feature("2024-08-26", "ascending", 5),
    s1_feature("2024-08-27", "descending", 64),
]
S2_CATALOG = {"2024-08-16": 82.16, "2024-08-19": 92.7, "2024-08-24": 99.98,
              "2024-08-26": 100.0, "2024-08-27": 85.0}


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def _send_json(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/catalog":
            return self._catalog(body)
        item = body["input"]["data"][0]
        day = item["dataFilter"]["timeRange"]["from"][:10]
        res = body["output"]["resx"]
        crs_url = str(((body["input"].get("bounds") or {}).get("properties") or {}).get("crs") or "EPSG:32643")
        epsg = int(crs_url.rstrip("/").split("/")[-1]) if crs_url.rstrip("/").split("/")[-1].isdigit() else 32643
        crs = f"EPSG:{epsg}"
        REQUEST_LOG.append((item["type"], day, res, item["dataFilter"].get("orbitDirection")))
        if item["type"] == "sentinel-1-grd":
            f = item["dataFilter"]
            assert f["acquisitionMode"] == "IW" and f["polarization"] == "DV", f
            assert item["processing"]["orthorectify"] is True, item
            t = make_s1(day, res, crs)
        else:
            t = make_s2(day, res, crs)
        if day in FAIL_ONCE and res == 10:
            FAIL_ONCE.discard(day)
            self.send_response(200); self.send_header("Content-Type", "image/tiff")
            self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            h = t[: len(t) // 2]
            self.wfile.write(f"{len(h):x}\r\n".encode() + h + b"\r\n"); self.wfile.flush()
            self.close_connection = True; self.connection.shutdown(2); return
        self.send_response(200); self.send_header("Content-Type", "image/tiff")
        self.send_header("Content-Length", str(len(t))); self.end_headers(); self.wfile.write(t)

    def _catalog(self, body):
        d0, d1 = body["datetime"].split("/")[0][:10], body["datetime"].split("/")[1][:10]
        coll = body["collections"][0]
        if coll == "sentinel-1-grd":
            feats = [f for f in S1_CATALOG if d0 <= f["properties"]["datetime"][:10] <= d1]
        else:
            feats = [{"id": f"S2_{d}", "properties": {"datetime": f"{d}T05:43:00Z",
                      "eo:cloud_cover": cc, "platform": "sentinel-2a"}}
                     for d, cc in S2_CATALOG.items() if d0 <= d <= d1]
        start = int(body.get("next") or 0)
        page = feats[start:start + 3]                 # tiny pages -> exercises pagination
        out = {"features": page, "context": {}}
        if start + 3 < len(feats):
            out["context"]["next"] = start + 3
        self._send_json(out)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
c.PROCESS_URL, c.CATALOG_URL = URL + "/process", URL + "/catalog"
c.get_access_token = lambda: "tok"
rp.get_access_token = lambda: "tok"


def write_env(extra=""):
    open(TMP_ENV, "w").write(
        "CDSE_CLIENT_ID=x\nCDSE_CLIENT_SECRET=y\nAOI_BBOX=73.70,19.90,73.90,20.10\n"
        "BEFORE_FROM=2024-08-10\nBEFORE_TO=2024-08-20\n"
        "AFTER_FROM=2024-08-24\nAFTER_TO=2024-08-30\n"
        "MIN_VALID_PERCENT=20\nS2_RESOLUTION_M=10\n" + extra)


def in_tmp_cwd():
    os.chdir(tempfile.mkdtemp())


# ============================================================ 1. downloads
print("\n[1] Download resilience (retry / stream / validate)")
msrv, murl = mock.start()


def scenario(script, expect_saved, expect_requests=None, expect_in_error=None):
    def run():
        c.PROCESS_URL = murl
        mock.State.script = list(script); mock.State.seen = []
        out = os.path.join(tempfile.mkdtemp(), "x.tif")
        try:
            c.download_satellite_image("tok", BBOX, "2024-08-25", out)
            saved, err = os.path.exists(out), ""
        except Exception as e:
            saved, err = False, str(e)
        c.PROCESS_URL = URL + "/process"
        assert saved == expect_saved, f"saved={saved} err={err}"
        assert not os.path.exists(out + ".part"), ".part left behind"
        if expect_requests is not None:
            assert mock.State.seen == expect_requests, mock.State.seen
        if expect_in_error:
            assert expect_in_error in err, err
    return run


check("truncated chunked stream, then success", scenario(["truncate_chunked", "ok"], True, ["truncate_chunked", "ok"]))
check("truncated Content-Length, then success", scenario(["truncate_cl", "ok"], True))
check("clean-but-short stream rejected by TIFF validation", scenario(["truncate_clean_chunked", "ok"], True))
check("429/503/504 then success", scenario(["503", "429", "504", "ok"], True, ["503", "429", "504", "ok"]))
check("4x503 gives up after exactly 4 attempts", scenario(["503"] * 4, False, ["503"] * 4, "4 attempts"))
check("HTTP 400 fails fast (no retry)", scenario(["400"], False, ["400"]))
check("JSON body with 200 retried", scenario(["json200", "ok"], True))
check("non-TIFF body retried", scenario(["garbage_tiff_ct", "ok"], True))
check("wrong band count rejected", scenario(["wrong_bands"] * 4, False, None, "Expected 6 output bands"))
check("wrong CRS rejected", scenario(["wrong_crs"] * 4, False, None, "EPSG:32643"))


def t_401():
    c.PROCESS_URL = murl
    mock.State.script = ["401", "ok"]; mock.State.auth_headers = []
    c.get_access_token = lambda: "NEWTOKEN"
    c.download_satellite_image("OLD", BBOX, "2024-08-25", os.path.join(tempfile.mkdtemp(), "x.tif"))
    c.get_access_token = lambda: "tok"; c.PROCESS_URL = URL + "/process"
    assert mock.State.auth_headers == ["Bearer OLD", "Bearer NEWTOKEN"], mock.State.auth_headers
check("expired token (401) is refreshed once", t_401)

# ====================================================== 2. S1 pair selection
print("\n[2] Sentinel-1 pair selection")


def sc(day, orbit, rel):
    return {"id": f"{day}", "date": f"{day}T12:50:00Z", "orbit_state": orbit,
            "relative_orbit": rel, "platform": "sentinel-1a"}


def t_pair_same_orbit():
    p = s1.choose_s1_pair([sc("2024-08-14", "ascending", 5), sc("2024-08-17", "descending", 143)],
                          [sc("2024-08-26", "ascending", 5), sc("2024-08-27", "descending", 64)])
    assert (p["before"]["id"], p["after"]["id"]) == ("2024-08-14", "2024-08-26"), p
    assert p["geometry_tier"] == 0 and p["days_between"] == 12
check("prefers identical relative orbit over shorter gap", t_pair_same_orbit)


def t_pair_never_mixes_directions():
    try:
        s1.choose_s1_pair([sc("2024-08-14", "ascending", 5)], [sc("2024-08-26", "descending", 5)])
    except RuntimeError as e:
        assert "comparable viewing geometry" in str(e)
    else:
        raise AssertionError("ascending/descending was paired")
check("never pairs ascending with descending", t_pair_never_mixes_directions)


def t_pair_strict():
    args = ([sc("2024-08-14", "ascending", 5)], [sc("2024-08-27", "ascending", 78)])
    assert s1.choose_s1_pair(*args, allow_different_orbit=True)["geometry_tier"] == 1
    try:
        s1.choose_s1_pair(*args, allow_different_orbit=False)
    except RuntimeError as e:
        assert "12 days" in str(e)
    else:
        raise AssertionError("strict mode accepted different relative orbit")
check("different relative orbit: flagged, or rejected in strict mode", t_pair_strict)


def t_pair_empty():
    try:
        s1.choose_s1_pair([], [sc("2024-08-26", "ascending", 5)])
    except RuntimeError as e:
        assert "Widen" in str(e)
    else:
        raise AssertionError("empty window accepted")
check("empty window gives a clear error", t_pair_empty)

# ===================================================== 3. S1 catalog parsing
print("\n[3] Sentinel-1 catalog search (filtering, dedupe input, pagination)")


def t_catalog():
    scenes = c.search_sentinel1_scenes("tok", BBOX, "2024-08-10", "2024-08-20")
    ids = [(s["date"][:10], s["orbit_state"], s["relative_orbit"]) for s in scenes]
    assert ("2024-08-12", "ascending", 5) not in ids, "MEDIUM-resolution scene not dropped"
    assert ("2024-08-13", "ascending", 5) not in ids, "EW-mode scene not dropped"
    assert ids.count(("2024-08-14", "ascending", 5)) == 2, ids     # raw search keeps slices
    assert ("2024-08-17", "descending", 143) in ids, ids
check("drops non-IW / non-HIGH scenes and follows pagination", t_catalog)

# ================================================ 4. SAR detection accuracy
print("\n[4] SAR flood detection on synthetic speckled imagery")


def t_accuracy():
    d = tempfile.mkdtemp()
    for name, day in (("b.tif", "2024-08-14"), ("a.tif", "2024-08-26")):
        open(os.path.join(d, name), "wb").write(make_s1(day, 10))
    res = s1.run_sar_flood_analysis(os.path.join(d, "b.tif"), os.path.join(d, "a.tif"),
                                    os.path.join(d, "out"))
    with rasterio.open(os.path.join(d, "out", "potential_new_flood.tif")) as src:
        pred = src.read(1) == 1
    truth = np.zeros_like(pred); truth[FLOOD_ROWS, FLOOD_COLS] = True
    tp = (pred & truth).sum(); precision = tp / max(pred.sum(), 1); recall = tp / truth.sum()
    print(f"        precision={precision:.3f} recall={recall:.3f} valid={res['valid_common_percentage']}%")
    assert precision > 0.95 and recall > 0.90, (precision, recall)
    assert not pred[100:106, :].any(), "permanent river flagged as new flood"
    assert not pred[0:30, 0:15].any(), "radar shadow flagged as new flood"
    assert not pred[:, -4:].any(), "no-data strip flagged"
    assert 95 < res["valid_common_percentage"] < 100
check("finds the new flood; ignores river, radar shadow and no-data", t_accuracy)


def t_no_change():
    d = tempfile.mkdtemp()
    for name, day in (("b.tif", "2024-08-14"), ("a.tif", "2024-08-20")):   # neither flooded
        open(os.path.join(d, name), "wb").write(make_s1(day, 10))
    res = s1.run_sar_flood_analysis(os.path.join(d, "b.tif"), os.path.join(d, "a.tif"), os.path.join(d, "o"))
    assert res["potential_new_flood_pixels"] <= 5, res["potential_new_flood_pixels"]
check("no flood in scene -> (almost) no false alarms", t_no_change)


def t_low_coverage():
    d = tempfile.mkdtemp()
    with rasterio.open(os.path.join(d, "x.tif"), "w", driver="GTiff", width=20, height=20, count=3,
                       dtype="float32", crs="EPSG:32643",
                       transform=from_origin(400000, 2200000, 10, 10)) as w:
        z = np.zeros((20, 20), "float32"); z[:, :5] = 0.05
        w.write(np.stack([z, z, (z > 0).astype("float32")]))
    try:
        s1.run_sar_flood_analysis(os.path.join(d, "x.tif"), os.path.join(d, "x.tif"), os.path.join(d, "o"))
    except ValueError as e:
        assert "covered by valid SAR" in str(e)
    else:
        raise AssertionError("scene covering 25% of AOI accepted")
check("rejects a scene that only partly covers the study area", t_low_coverage)

# ============================================================ 5. pipelines
print("\n[5] Full pipeline, all modes (mock Copernicus services)")


def run_pipeline(mode, extra_env="", cloud=None, expect_ok=True):
    write_env(extra_env)
    DAY_CLOUD.clear(); DAY_CLOUD.update(cloud or {})
    REQUEST_LOG.clear(); in_tmp_cwd()
    try:
        rp.main(["--mode", mode]); ok, err = True, ""
    except Exception as e:
        ok, err = False, f"{type(e).__name__}: {e}"
    assert ok == expect_ok, f"expected ok={expect_ok}, got ok={ok} {err}"
    return err


ALL_CLOUDY = {d: .97 for d in S2_CATALOG}


def t_s2_clear():
    FAIL_ONCE.add("2024-08-16")
    run_pipeline("sentinel2", cloud={"2024-08-16": .05, "2024-08-19": .9, "2024-08-24": .9, "2024-08-26": .9, "2024-08-27": .05})
    meta = json.load(open("outputs/processed/metadata.json"))
    assert meta["acquisition_dates"] == {"before": "2024-08-16", "after": "2024-08-27"}, meta["acquisition_dates"]
    assert meta["analysis"]["potential_new_water_pixels"] > 0
    assert sum(1 for r in REQUEST_LOG if r[1] == "2024-08-16" and r[2] == 10) == 2, "no retry of the interrupted 10 m download"
    assert not [f for r, _, fs in os.walk("outputs") for f in fs if f.endswith(".part")]
    assert json.load(open("outputs/latest_run.json"))["sensor_used"] == "sentinel-2"
check("sentinel2 mode: picks AOI-clear scenes despite tile cloud, survives a dropped download", t_s2_clear)


def t_s2_refuse():
    err = run_pipeline("sentinel2", cloud=ALL_CLOUDY, expect_ok=False)
    assert "too cloudy" in err and "--mode sentinel1" in err, err
    assert not os.path.exists("outputs/processed/change_map.png")
    assert not [r for r in REQUEST_LOG if r[0] == "sentinel-1-grd"], "S1 used in sentinel2-only mode"
    assert not [r for r in REQUEST_LOG if r[2] == 10], "10 m download attempted despite cloud"
check("sentinel2 mode: refuses cloudy imagery, makes no map", t_s2_refuse)


def check_s1_outputs():
    meta = json.load(open("outputs/sentinel1/processed/metadata.json"))
    assert meta["acquisition_dates"] == {"before": "2024-08-14", "after": "2024-08-26"}, meta["acquisition_dates"]
    assert meta["viewing_geometry"].startswith("same orbit direction and same relative orbit")
    assert meta["analysis"]["potential_new_flood_area_hectares"] > 0
    for name in ("change_map.png", "potential_new_flood.tif", "s1_change_db.tif", "metadata.json"):
        assert os.path.exists(os.path.join("outputs/sentinel1/processed", name)), name
    s1_dl = [r for r in REQUEST_LOG if r[0] == "sentinel-1-grd"]
    assert {r[3] for r in s1_dl} == {"ASCENDING"}, s1_dl           # orbit direction passed to the API
    assert not [f for r, _, fs in os.walk("outputs") for f in fs if f.endswith(".part")]
    return meta


def t_s1_mode():
    run_pipeline("sentinel1", cloud=ALL_CLOUDY)
    check_s1_outputs()
    assert not [r for r in REQUEST_LOG if r[0] == "sentinel-2-l2a"], "S2 touched in sentinel1 mode"
    assert json.load(open("outputs/latest_run.json"))["sensor_used"] == "sentinel-1"
check("sentinel1 mode: correct pair, SAR flood map + metadata", t_s1_mode)


def t_auto_fallback():
    FAIL_ONCE.add("2024-08-26")           # also drop the first S1 post-event download
    run_pipeline("auto", cloud=ALL_CLOUDY)
    meta = check_s1_outputs()
    run = json.load(open("outputs/latest_run.json"))
    assert run["sensor_used"] == "sentinel-1" and run["optical_fallback_reason"], run
    assert not os.path.exists("outputs/processed/change_map.png"), "map built from cloudy optical data"
check("auto mode: cloudy optical -> automatic Sentinel-1 fallback (with retry)", t_auto_fallback)


def t_auto_prefers_optical():
    run_pipeline("auto", cloud={"2024-08-16": .05, "2024-08-27": .05, "2024-08-19": .9, "2024-08-24": .9, "2024-08-26": .9})
    assert json.load(open("outputs/latest_run.json"))["sensor_used"] == "sentinel-2"
    assert not [r for r in REQUEST_LOG if r[0] == "sentinel-1-grd"]
check("auto mode: uses optical when it is clear (no needless SAR)", t_auto_prefers_optical)


def t_bad_dates():
    write_env()
    txt = open(TMP_ENV).read().replace("AFTER_FROM=2024-08-24", "AFTER_FROM=2024-08-15")
    open(TMP_ENV, "w").write(txt); in_tmp_cwd()
    try:
        rp.main(["--mode", "auto"])
    except ValueError as e:
        assert "pre-event window must end before" in str(e)
    else:
        raise AssertionError("overlapping windows accepted")
check("overlapping before/after windows are rejected up front", t_bad_dates)

def t_generalized_any_region_disaster():
    write_env()
    DAY_CLOUD.clear(); DAY_CLOUD.update({"2024-08-16": .05, "2024-08-27": .05, "2024-08-19": .9, "2024-08-24": .9, "2024-08-26": .9})
    REQUEST_LOG.clear(); in_tmp_cwd()
    rp.main([
        "--mode", "sentinel2", "--disaster", "wildfire",
        "--bbox", "-121.0,38.0,-120.0,39.0", "--region-name", "California test AOI",
        "--before-from", "2024-08-10", "--before-to", "2024-08-20",
        "--after-from", "2024-08-24", "--after-to", "2024-08-30",
    ])
    meta = json.load(open("outputs/processed/metadata.json"))
    assert meta["region_name"] == "California test AOI", meta
    assert meta["disaster_type"] == "wildfire", meta
    assert meta["crs"] == "EPSG:32610", meta
    assert meta["bbox_wgs84"] == [-121.0, 38.0, -120.0, 39.0]
    assert "Nashik" not in json.dumps(meta)
    assert os.path.exists("outputs/processed/potential_burn.tif")
    assert meta["analysis"]["potential_burned_pixels"] > 0
    run = json.load(open("outputs/latest_run.json"))
    assert run["disaster_type"] == "wildfire" and run["region_name"] == "California test AOI"
    assert run["sensor_used"] == "sentinel-2"
check("generalized run: California AOI (UTM 10N), arbitrary dates, wildfire analyzer", t_generalized_any_region_disaster)


# ============================================================== summary
failed = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
if failed:
    sys.exit(1)
print("ALL CHECKS PASSED")
