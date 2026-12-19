# Test Results

Verified on 2026-12-19 in the integration workspace.

Environment:
- Python 3.12.3, fresh virtualenv from root `requirements.txt`
- PostgreSQL 16 local test database (`DATABASE_URL=postgresql://aegis@127.0.0.1:55432/aegis`, `DB_SSLMODE=disable`)
- Node.js v22.23.5, npm 10.9.9

## Backend — pytest

```bash
cd backend
DATABASE_URL=... DB_SSLMODE=disable python -m pytest tests -q
# 479 passed, 1 warning in 13.80s
```

Per suite:

| Suite | Result |
|---|---|
| `tests/ai/admin` (Administration AI analyzers, providers, chatbot, auth handler regressions) | 96 passed |
| `tests/ai/food` (Food & Resources AI analyzers, text extraction, providers, chatbot, regressions) | 177 passed |
| `tests/ai/rescue` (classifier, validation, team suggestions, monitoring, handler auth) | 15 passed |
| `tests/ai/security` (analysis, classification, client adapter, handler auth, sample regression) | 126 passed |
| `tests/ai/medical` (engine + API against real PostgreSQL) | 27 passed |
| `tests/ai/victim` (6 assistant scenarios as a pytest test) | 1 passed |
| `tests/test_integration_api.py` (unified auth, permission matrix, live data flow, errors, public feeds) | 8 passed |
| `tests/test_satellite_api.py` (staff auth, 422 validation for AOI/dates/disaster/mode, job persistence and CLI pass-through, polygon GeoJSON file, active-job 409, status has no hardcoded location) | 29 passed |

The victim scenario script also passes directly: `python tests/ai/victim/test_assistant.py` → `ALL 6 SCENARIO TESTS + DEDUPLICATION PASSED`.

Note: Admin/Food `test_frontend_contract.py` files from the standalone module packages were not carried over because they asserted standalone package layout (per-module infrastructure templates, local docs, standalone node test paths). Frontend API contract is instead covered by `frontend/tests/ai/*.test.mjs` (node --test) and the integrated build.

## Frontend

```bash
cd frontend
npm run build
# ✓ built in 5.26s (vite v5.4.21) — dist/assets/index-*.js 1,433 kB
```

```bash
node --test tests/ai/admin-api.test.mjs tests/ai/food-api.test.mjs tests/ai/satellite-ui.test.mjs
# tests 22, pass 22, fail 0 (includes AdminSatellite: no Nashik text, no sample-as-latest, all five disasters, area/date/rolling inputs)
```

```bash
npm test
# ✓ tests/ai/security-panel.test.jsx (12 tests) — Test Files 1 passed, Tests 12 passed
```

Headless Chrome check: `http://localhost:5173/login` rendered the AEGIS sign-in page with Email address, Password, Show password and Sign in controls (authenticated click-through not performed because the browser policy disallows typing passwords).

## Satellite engine (offline, no credentials)

```bash
cd satellite
python tests/test_all.py              # 26/26 checks passed — ALL CHECKS PASSED (incl. California UTM 10N wildfire run)
python tests/test_generalized.py      # GENERALIZED MODULE TESTS PASSED
python tests/test_generalized_cli.py  # GENERALIZED CLI TESTS PASSED (8 tests: any AOI/UTM, dates/rolling validation, all 5 disaster analyzers, CLI parsing, SAR non-flood refusal)
python tests/test_realtime.py         # REALTIME MODULE TESTS PASSED
PYTHONPATH=. python -m pytest tests/test_process_dimensions.py tests/test_generalized_cli.py -q   # 10 passed
```

`test_catalog.py` is an interactive catalogue query requiring live Copernicus credentials and a configured `satellite/.env`; it was not run.

## Live HTTP verification (uvicorn on 127.0.0.1:8010)

Observed with httpx against the running server:
- `GET /health` → `{"success": true, "database": "connected", ...}` with all tables listed (including `medical_*`, `victim_ai_*`, `verification_requests`, `satellite_analysis_jobs`).
- `POST /api/v1/auth/login` → 200 with user + JWT; department accounts blocked while pending (403), approvable via `/api/v1/auth/verification-requests/{id}/decide`.
- All six AI endpoints returned 200 with live data: admin (`total_unique_incidents=1`, `total_sos_reports=1`, all four department modules `connected`), food (`data_status=ok`, demand `food: 150`, inventory 1, shortages 2), rescue (`data_source=aegis_postgresql`, incidents 2, queue 2, team suggestions 2), security (`input_source=aegis_database`, incidents 2, sitrep 473 chars), medical (`open_flagged_requests=1`, hospitals 1), victim (`suggestions: 3` — FAMILY_MEMBER_UPDATE, SOS_SUBMITTED, REPORT_SUBMITTED).
- Cross-department denials: Rescue → Food AI 403, Food → Medical AI 403, Citizen → Admin AI 403, anonymous → 401.
- Chats: admin (`Give me the situation summary`, `What are the shortages?`, `What are the high priority incidents?`, `Which incidents are unassigned?`), food (`What are the shortages?`) and victim (`flood safety`) returned grounded answers.
- `POST /api/v1/rescue/ai/analyze` and `POST /api/v1/security/ai/analyze` returned 200; OpenAPI exposed 67 paths.

## Satellite engine notes (offline)

- AOI resolution tested for another continent/UTM zone (EPSG:32610), point+radius and polygon.
- Fixed dates, rolling windows, future/overlap/oversized-span rejection tested at API (422) and CLI/pipeline level.
- Each disaster type routed to its own analyzer (`FloodDisasterAnalyzer`, `WildfireDisasterAnalyzer`, `DroughtDisasterAnalyzer`, `LandslideDisasterAnalyzer`, `CycloneDisasterAnalyzer`) with preview map and metadata for the requested AOI/region.
- Sentinel-1 SAR is flood-only; non-flood runs fail with an explicit message instead of a silent no-op.
- Bundled Nashik sample outputs and `NASHIK_BBOX` were removed; migrations add `disaster_type`, `aoi_json`, `dates_json`, `rolling`, `request_json` to `satellite_analysis_jobs` and drop the old `region_name` default.

## Not tested here
- Live Neon PostgreSQL, Amazon Cognito, Amazon Bedrock, Copernicus Data Space downloads (real Sentinel scenes/credentials).
- Live authenticated browser click-through of the Satellite Monitoring form (build, layout logic and API contract tested offline).
- AWS SAM/Lambda/ECS deployment.
