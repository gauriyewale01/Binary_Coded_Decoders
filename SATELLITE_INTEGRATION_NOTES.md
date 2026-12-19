# AEGIS + Copernicus Satellite Integration

Satellite monitoring is part of the integrated AEGIS project. See the root `README.md` → "How to run → Optional satellite monitoring engine", `satellite/README.md` and `docs/INTEGRATION_REPORT.md`.

Summary:
- FastAPI routes: `/api/v1/satellite/status`, `/api/v1/satellite/analyses` (POST/GET), `/api/v1/satellite/analyses/{job_id}`, `/api/v1/satellite/imagery/{asset}` (staff-authenticated).
- Analyses are region-, date- and disaster-agnostic: each request supplies `aoi` (bbox, point+radius_km, polygon or GeoJSON), `region_name`, `disaster_type`, `mode`, and `dates` or `rolling`. Bad coordinates, dates, spans or disaster names return 422 with a clear message.
- Jobs are stored in PostgreSQL table `satellite_analysis_jobs`; one active job at a time. The table is migrated additively (disaster_type, aoi_json, dates_json, rolling, request_json; region_name default removed).
- `satellite/run_pipeline.py` accepts `--disaster`, `--bbox`, `--aoi-file`, `--lat/--lon/--radius-km`, `--before-from ... --after-to`, `--rolling` and writes metadata for that AOI/disaster (no hardcoded location).
- Bundled Nashik sample outputs were removed; `/status` reports only real runs and `/imagery/change_map.png` serves the latest real processed directory.
- Only Copernicus credentials belong in `satellite/.env`; optional default AOI/dates/rolling/disaster settings are documented in the root `.env.example`. Never commit `.env`.
- Offline tests: `python satellite/tests/test_all.py`, `test_generalized.py`, `test_generalized_cli.py`, `test_realtime.py`, and `PYTHONPATH=satellite python -m pytest satellite/tests/test_process_dimensions.py -q`; backend API tests in `backend/tests/test_satellite_api.py`.
