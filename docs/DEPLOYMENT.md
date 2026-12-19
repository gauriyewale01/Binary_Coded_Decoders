# Deployment Notes

The integrated project is a single FastAPI backend + static React frontend + optional satellite worker. This document gives practical production guidance; no AWS deployment was executed in the verification environment.

## 1. Backend

Recommended: container or VM running:

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

- Set all variables from the root `.env.example` via your secret manager/environment (do not bake `.env` files into images).
- Required: `DATABASE_URL`, `DB_SSLMODE`, `AEGIS_AUTH_MODE`, `AEGIS_JWT_SECRET` (local mode) or `COGNITO_*` (cognito mode), `CORS_ORIGINS`.
- Run `python -m scripts.init_db` once per environment (idempotent) or rely on startup bootstrap.
- `AEGIS_BOOTSTRAP_ADMIN_EMAIL` / `AEGIS_BOOTSTRAP_ADMIN_PASSWORD` create the initial Super Admin only when that email does not exist; change the password after first login.
- Put the API behind TLS (ALB/API Gateway/Nginx). The frontend calls it from the browser, so CORS must list the frontend origin exactly.
- Use a connection pooler (Neon pooled connection string / PgBouncer) for serverless or many-worker deployments.

## 2. Frontend

```bash
cd frontend
npm ci
VITE_API_BASE_URL=https://api.example.com npm run build
```
Serve `frontend/dist` from any static host/CDN. `frontend/.env.local` is only needed for local development; production values are compiled at build time.

## 3. Satellite engine

The Copernicus pipeline is CPU/memory heavy and downloads large scenes. In production run the API's satellite job worker on a dedicated worker/container (ECS/Fargate, AWS Batch, or a VM) rather than inside a small API pod. Configure `satellite/.env` with CDSE credentials from the root `.env.example` satellite section (AOI/date/disaster defaults are optional; each API request can supply its own bbox/point/polygon, fixed dates or rolling window, and disaster type). `POST /api/v1/satellite/analyses` launches `satellite/run_pipeline.py` with the same Python interpreter as the backend and passes the job's AOI, dates and disaster as CLI arguments, so the satellite dependencies from the root `requirements.txt` must be installed in that environment. Jobs write per-run outputs under `satellite/outputs/`; isolate that directory per worker in production.

## 4. Authentication with Amazon Cognito (optional)

1. Create a Cognito user pool + app client (SRP/hosted UI or your own flow).
2. Add custom attributes/claims mapping: `custom:role` (`admin` | `department` | `citizen`), `custom:department` (`Administration`, `Rescue`, `Medical`, `Food & Resources`, `Security`), `custom:departmentRole` (the role names in the README, e.g. `Rescue Team Head`).
3. Backend: `AEGIS_AUTH_MODE=cognito`, `COGNITO_REGION`, `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`.
4. Frontend: `VITE_AUTH_MODE=cognito` and configure your Cognito sign-in flow to provide the ID/access token to `AuthContext`/`authService.getToken`. The local form sign-in is replaced by your Cognito UI integration; the `server` mode is the default for local accounts.

## 5. Optional AWS Lambda packaging

The original AI module Lambda handlers are preserved under `backend/app/ai/*/handlers` with their module-specific tests. They are not used by the FastAPI app. If you deploy them separately, treat them as independent services sharing the same Cognito user pool and the backend's API/auth conventions; they trust API Gateway authorizer claims and are covered by the module test suites. They read snapshots from the configured providers (HTTP/DynamoDB/S3 via `AEGIS_DATA_PROVIDER`, `AEGIS_BACKEND_*` etc. in `.env.example`).

## 6. Operational notes

- AI modules are decision support; keep human approval for assignments, allocations, reviews and dispatch.
- Bedrock is optional (`AEGIS_USE_BEDROCK=false` default). If enabled, verify model/inference-profile availability in your region and grant `bedrock:InvokeModel` to the role.
- Audit logs are append-only through a database trigger. Back up PostgreSQL regularly.
- Rotate `AEGIS_JWT_SECRET` to invalidate all local sessions; rotate `AEGIS_SERVICE_TOKEN` for machine triggers.
