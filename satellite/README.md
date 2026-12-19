# AEGIS Satellite Change Analysis (Sentinel-2 optical + Sentinel-1 SAR)

Region-, date- and disaster-agnostic Copernicus Data Space Ecosystem (CDSE)
pipeline. Any AOI on Earth, any date window (fixed or rolling "recent"), and
five disaster types: **flood, wildfire, drought, landslide, cyclone**.

| Mode (`PIPELINE_MODE` / `--mode`) | What happens |
|---|---|
| `auto` (default) | Try Sentinel-2. If the real clear-pixel coverage is too low, **fall back to Sentinel-1 SAR automatically for flood.** For the other disasters there is no SAR analyzer, so the run fails honestly with an explanation. |
| `sentinel2` | Optical only. Refuses (no map) if too cloudy. |
| `sentinel1` | Radar only (flood only). |

## Setup (one time)
1. Create a Copernicus Data Space Ecosystem account and obtain OAuth client credentials.
2. Copy the satellite block from the root `.env.example` to `satellite/.env` (or copy `.env.example` to `satellite/.env` and fill only what you need).
3. Set `CDSE_CLIENT_ID` and `CDSE_CLIENT_SECRET`. Everything else is optional: default AOI (`AOI_BBOX`, `AOI_FILE`, `AOI_LAT`/`AOI_LON`/`AOI_RADIUS_KM`), default dates (`BEFORE_FROM`…`AFTER_TO`), rolling (`ROLLING_DATES`, `ROLLING_RECENT_DAYS`, `ROLLING_BASELINE_DAYS`, `ROLLING_GAP_DAYS`), `DISASTER_TYPE`, `REGION_NAME`.
4. Install dependencies from the project root: `python -m pip install -r requirements.txt` (use Python 3.12 and the same interpreter as the backend).

## Run from the command line
Any AOI, dates and disaster can be passed per run (no `.env` dates needed):

```bash
# Flood, bounding box, fixed dates
python run_pipeline.py --mode auto --disaster flood \
  --bbox 73.7,19.9,73.9,20.1 --region-name "Example district" \
  --before-from 2024-08-10 --before-to 2024-08-20 \
  --after-from 2024-08-24 --after-to 2024-08-30

# Wildfire, point + radius, rolling recent window anchored at today
python run_pipeline.py --disaster wildfire --mode sentinel2 \
  --lat 34.1 --lon -118.3 --radius-km 15 --region-name "Los Angeles County" \
  --rolling --rolling-recent-days 7 --rolling-baseline-days 21 --rolling-gap-days 2

# Drought, GeoJSON area, optical only
python run_pipeline.py --disaster drought --mode sentinel2 \
  --aoi-file my_area.geojson --region-name "District 4" \
  --before-from 2025-05-01 --before-to 2025-05-20 \
  --after-from 2025-06-01 --after-to 2025-06-20
```

CLI flags: `--mode`, `--disaster`, `--region-name`, `--bbox` (west,south,east,north WGS84, use `--bbox=...` if the first value is negative or the bare form, both are accepted), `--aoi-file`, `--lat`/`--lon`/`--radius-km`, `--before-from`/`--before-to`/`--after-from`/`--after-to`, `--rolling`, `--rolling-recent-days`, `--rolling-baseline-days`, `--rolling-gap-days`, `--reference-date`.

Validation: coordinates are checked (ranges, `west<east`, `south<north`, radius 1–1000 km); date windows must not overlap, `after_to` cannot be in the future, and each window spans at most 366 days. UTM CRS is derived from the AOI centroid, so any continent/UTM zone works.

## How each disaster is analysed (Sentinel-2 optical)
| Disaster | Analyzer | Outputs in `outputs/processed/` |
|---|---|---|
| flood | NDWI pre/post change (`potential_new_water.tif`) | `ndwi_before.tif`, `ndwi_after.tif`, `ndwi_change.tif`, `potential_new_water.tif`, previews, `change_map.png` |
| wildfire | NBR / dNBR burn screening | `dnbr_change.tif`, `potential_burn.tif`, `change_map.png` |
| drought | NDVI temporal stress | `ndvi_change.tif`, `potential_drought_stress.tif`, `change_map.png` |
| landslide | NDVI surface disturbance (+ optional DEM slope) | `potential_landslide.tif`, `change_map.png` |
| cyclone | NDWI inundation + NDVI canopy disturbance | `potential_cyclone_impact.tif`, `change_map.png` |

Sentinel-1 SAR flood detection (cloud-independent) uses the existing change-detection logic: matching orbit geometry pair, speckle-filtered VV in dB, dark-after / not-dark-before / strong drop, minimum patch size, VH confirmation optional. **SAR is implemented for flood only**; other disasters report that honestly instead of pretending.

## Outputs and metadata
| Path | Contents |
|---|---|
| `outputs/latest_run.json` | Sensor used, processed dir, disaster, region, bbox, dates, fallback reason |
| `outputs/processed/` | Sentinel-2 results + `metadata.json` for the requested AOI and disaster |
| `outputs/sentinel1/processed/` | Sentinel-1 flood results + `metadata.json` |
| `outputs/raw/`, `outputs/sentinel1/raw/` | Downloaded GeoTIFFs |
| `outputs/screening/` | 60 m AOI cloud-screening images |

Every `metadata.json` records the AOI bbox/center/source, UTM CRS, disaster type, region label, acquisition dates, search windows, scene IDs, thresholds and the analysis result. No location or date is hardcoded.

## Tests (offline, no credentials)
```bash
cd satellite
python tests/test_all.py                  # mocked Copernicus services, full pipelines
python tests/test_generalized.py          # AOI/UTM/analyzers/metadata
python tests/test_generalized_cli.py      # any AOI/dates/disaster, CLI, routing, validation
python tests/test_realtime.py             # rolling windows
PYTHONPATH=. python -m pytest tests/test_process_dimensions.py -q
```

## Honest limitations
* Outputs are **potential** change indicators, not confirmed disaster boundaries. Validate against field reports or authoritative data.
* SAR flood maps miss flooded buildings/dense urban areas (double-bounce) and flooded vegetation; terrain shadow/layover and wind-roughened water can cause errors. Floodwater recedes quickly, so a pass days after the peak shows less water.
* Optical scenes can be fully cloud-covered; widen the date windows or use flood SAR fallback.
* Wildfire/drought/landslide/cyclone analyzers are screening indices (NBR/dNBR, NDVI, slope); they are not validated operational models for every biome and need local threshold tuning (`DNBR_THRESHOLD`, `DROUGHT_CHANGE_THRESHOLD`, `SLOPE_THRESHOLD_DEG`).
* Thresholds are standard starting values; tune against reference data for your area.
