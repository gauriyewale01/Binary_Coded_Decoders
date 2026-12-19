# AEGIS + Copernicus Satellite Integration

Satellite monitoring is part of the integrated AEGIS project. See the root `README.md` → "How to run → Optional satellite monitoring engine", `satellite/README.md` and `docs/INTEGRATION_REPORT.md`.

Summary:
- FastAPI routes: `/api/v1/satellite/status`, `/api/v1/satellite/analyses` (POST/GET), `/api/v1/satellite/analyses/{job_id}`, `/api/v1/satellite/imagery/{asset}` (staff-authenticated).
- Every analysis request carries its own `aoi` (bbox, point+radius_km, polygon or GeoJSON), `region_name`, `disaster_type` (flood, wildfire, drought, landslide, cyclone), `mode`, and either fixed `dates` or `rolling` recent windows. No area, date or disaster is hardcoded; invalid values return HTTP 422.
- Jobs are stored in PostgreSQL table `satellite_analysis_jobs` (mode, disaster_type, region_name, aoi_json, dates_json, rolling, request_json, result_json); one active job at a time.
- Only Copernicus credentials (`CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`) belong in `satellite/.env`; default AOI/dates/rolling/disaster settings are optional. Never commit `.env`.
- Dependencies install from the root `requirements.txt` into the same Python environment as the backend (the API runs `run_pipeline.py` with that interpreter).
- Offline tests: `python satellite/tests/test_all.py`, `test_generalized.py`, `test_generalized_cli.py`, `test_realtime.py`, and `PYTHONPATH=satellite python -m pytest satellite/tests/test_process_dimensions.py -q`.
- Safety: satellite outputs are preliminary estimates requiring field verification; the AI modules label them `satellite_estimated` and never treat them as ground truth.
