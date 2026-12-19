# AEGIS — Integrated Disaster Response Platform

AEGIS is a full-stack disaster-response platform combining a citizen portal, department operations workspaces (Administration, Rescue, Medical, Food & Resources, Security), a satellite monitoring engine, and **six AI decision-support modules** integrated into the main application.

---

## 1. How to run

### Prerequisites
- Python **3.12** (3.11+ should work)
- Node.js **20+** and npm
- A PostgreSQL database (Neon PostgreSQL or a local PostgreSQL 14+ instance)

### 1.1 Get the project
Extract the ZIP and open a terminal in the `AEGIS` folder.

### 1.2 Install Python dependencies (one root requirements file)
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 1.3 Configure the backend
The ZIP includes `backend/.env` and `backend/.env.example`. Open `backend/.env` and replace the placeholder database URL, JWT secret and bootstrap administrator credentials. These placeholders are not live credentials:
- `DATABASE_URL` — your PostgreSQL/Neon connection string
- `DB_SSLMODE` — `require` for Neon, `disable` for a local PostgreSQL without SSL
- `AEGIS_AUTH_MODE=local` (default) and `AEGIS_JWT_SECRET` — a long random string (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `AEGIS_BOOTSTRAP_ADMIN_EMAIL` / `AEGIS_BOOTSTRAP_ADMIN_PASSWORD` — creates the initial **Super Admin** account on startup
- `CORS_ORIGINS=http://localhost:5173` (add your frontend origin in production)
- Optional: `GROQ_API_KEY` and `GROQ_MODEL` enable LLM polishing of the role-aware assistant and non-English answers. Without a key the assistant still gives complete, structured, role-aware answers offline (deterministic rules grounded in AEGIS workflows). Keep provider keys in `backend/.env` only.
- Optional: `AEGIS_USE_BEDROCK=false` (existing module AI can use Bedrock when configured)

> Using Amazon Cognito instead of local accounts: set `AEGIS_AUTH_MODE=cognito` and fill `COGNITO_REGION`, `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`. The expected claims are `custom:role` (`admin`/`department`/`citizen`), `custom:department` and `custom:departmentRole` (same values as `DEPARTMENTS` in `frontend/src/services/authService.js`).

### 1.4 Initialize the database and start the backend
```bash
cd backend
python -m scripts.init_db
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
The app also creates missing tables/columns automatically on startup (additive, idempotent). Check:
- `http://127.0.0.1:8000/health` → `success: true`, `database: connected`
- `http://127.0.0.1:8000/docs` → interactive API documentation

### 1.5 Configure and start the frontend
In a second terminal:
```bash
cd frontend
npm install
```
The ZIP includes `frontend/.env.local` and `frontend/.env.example`. The starter file is already configured for the local backend; keep at least these values:
```
VITE_API_BASE_URL=http://localhost:8000
VITE_AUTH_MODE=server
```
Then:
```bash
npm run dev
```
Open `http://localhost:5173`. Sign in at `/login`:
- **Super Admin** — the `AEGIS_BOOTSTRAP_ADMIN_EMAIL` / password from `backend/.env` (lands on the Administration control room, can review registrations and access every module)
- **Citizen** — self-registers at `/register` and signs in immediately
- **Department staff** — register at `/register` as "Department"; the account stays pending until approved by the correct authority on the Approvals page (`/approvals`): e.g. Rescue Team Head → Rescue Team Member, Rescue Department Head → Rescue Team Head, Admin → Department Heads, Super Admin → any. After approval they land on their own department workspace (`/rescue`, `/medical`, `/food-resources`, `/security`) or `/department` for Administration.

### 1.6 Optional — satellite monitoring engine (any area, any dates, any disaster)
The satellite pipeline is included and works offline for status/history. It is **region-, date- and disaster-agnostic**: every analysis supplies its own area, date window and disaster type. The ZIP includes `satellite/.env` and `satellite/.env.example`; fill `CDSE_CLIENT_ID` and `CDSE_CLIENT_SECRET` for live Copernicus runs (everything else is optional).
Administration → **Satellite Monitoring** lets staff pick:
- **Area**: bounding box (`west,south,east,north`) or a point + radius (km); the API also accepts a polygon or GeoJSON. UTM zone is derived from the AOI centroid; no location is hardcoded.
- **Disaster**: flood, wildfire, drought, landslide or cyclone (each routed to its own analyzer; Sentinel-1 SAR fallback is flood only and other disasters say so honestly).
- **Dates**: fixed before/after windows, or a rolling "recent" window anchored at today (last N days vs a baseline).
- **Mode**: auto (Sentinel-2 with Sentinel-1 fallback), sentinel2, or sentinel1.

Jobs and their parameters are recorded in `satellite_analysis_jobs`; `/status` and `/imagery/change_map.png` reflect the latest real run only (no bundled sample). Invalid AOI coordinates, dates, spans or disaster names return HTTP 422 with a clear message.
API request example:
```json
{"mode":"auto","disaster_type":"wildfire","region_name":"Los Angeles County",
 "aoi":{"type":"bbox","bbox":[-121.0,38.0,-120.0,39.0]},
 "rolling":{"recent_days":7,"baseline_days":21,"gap_days":2}}
```
Or supply `"dates":{"before_from":"2024-08-10","before_to":"2024-08-20","after_from":"2024-08-24","after_to":"2024-08-30"}` instead of `rolling`. CLI: `python satellite/run_pipeline.py --disaster flood --bbox 73.7,19.9,73.9,20.1 --region-name "Area label" --before-from ... --after-to ...` (see `satellite/README.md` for all flags).

### 1.7 Run the tests
Requires the backend `.env` (or exported `DATABASE_URL`) pointing to a **test/dev PostgreSQL database** — tests truncate AEGIS tables.

```bash
# Backend: 486 tests (module suites + integration auth/data-flow + role-aware assistant + satellite API tests)
cd backend
python -m pytest tests -q

# Frontend: API/UI static tests (Node) + Security AI panel component tests (Vitest)
cd ../frontend
node --test tests/ai/admin-api.test.mjs tests/ai/food-api.test.mjs tests/ai/satellite-ui.test.mjs tests/ai/assistant-ui.test.mjs   # 26 tests
npm test                                                            # 18 tests (Security panel + navigation + satellite page)

# Satellite engine offline regressions (no credentials needed)
cd ../satellite
python tests/test_all.py                 # 26 checks
python tests/test_generalized.py
python tests/test_generalized_cli.py     # any AOI/dates/disaster, CLI, validation
python tests/test_realtime.py
PYTHONPATH=. python -m pytest tests/test_process_dimensions.py tests/test_severity.py -q   # 9 tests

# Frontend production build check
cd ../frontend && npm run build
```

### 1.8 Production build (frontend)
```bash
cd frontend
VITE_API_BASE_URL=https://your-api.example.com npm run build
# serve frontend/dist with any static server; set CORS_ORIGINS on the backend to its origin
```

---

## 2. Project details

## Shared operations and AEGIS assistant

- **Shared resources:** department staff can create centrally stored resource records; authorized staff can view the shared registry. The owning department or Administration controls updates.
- **Interdepartmental help requests:** a department can request support from another department, which can accept, reject or progress the request. Both sides receive database-backed notifications.
- **Department chat:** general, incident operations, resource coordination, medical support and field updates channels store messages in PostgreSQL and are visible to verified department users.
- **Joint operations:** departments can create a shared operation, invite participating departments, and track planning, active, paused and completed states with notifications and audit history.
- **Role-aware floating assistant:** the assistant opens in place on citizen and department pages and answers differently for each signed-in role: **Citizen**, **Super Admin**, **Administration**, **Rescue**, **Medical**, **Food & Resources** and **Security**. Answers are returned as a structured object (title, summary, numbered steps, sections, warnings and follow-up prompts) and are rendered as step-by-step guidance in the UI. The same question (for example "What actions should be taken in this emergency?") produces distinct operational content per role — citizen safety steps, control-room coordination, rescue dispatch, medical triage, resource allocation or security perimeter actions. Staff answers append a live AEGIS operational snapshot (active/critical incidents, open SOS, pending approvals). Without `GROQ_API_KEY` the assistant uses the deterministic role-aware engine; with a key it additionally polishes the answer and supports all listed response languages.
- **Proactive citizen assistant:** `GET /api/v1/victim/assistant/overview` builds a situational briefing from the citizen's own recent reports, SOS alerts and family requests and returns suggested questions and next steps; the `/citizen/assistant` page opens with that briefing and refreshes it while open. Personal chat replies are structured step-by-step guidance. Guests on `/citizen/safety` use the public assistant endpoint (`POST /api/v1/public/assistant/chat`) with proactive hazard prompts.
- **Assistant endpoints:** `POST /api/v1/assistant/chat` (authenticated, role-aware), `GET /api/v1/assistant/greeting` (role greeting and suggested prompts), `POST /api/v1/public/assistant/chat` (guest citizen safety guidance; no live data or PII).
- **Voice:** microphone input uses the browser Web Speech API where supported; spoken answers use browser speech synthesis. Voice recognition support varies by browser and installed speech services. Chatbot response-language choices include English, Hindi, Marathi, Bengali, Gujarati, Punjabi, Tamil, Telugu, Kannada, Malayalam, Odia, Assamese and Urdu. The existing full application UI translation dictionaries currently cover English, Hindi and Marathi; additional languages apply to chatbot responses and voice, not every static screen label.

- **SOS guidance:** critical emergency submissions return immediate safety guidance alongside the submission receipt. SOS receipt does not mean that responders have been dispatched. Critical SOS notifications are broadcast to authorized department staff; the reporting user receives a separate private receipt notification.
- **Notifications:** department clients poll persisted notification events and can request browser notifications from the assistant panel.

These shared collaboration endpoints are documented automatically at `/docs`: `/api/v1/shared/resources`, `/api/v1/collaboration/help-requests`, `/api/v1/collaboration/messages`, `/api/v1/collaboration/joint-operations`, and `/api/v1/assistant/chat`.


### 2.1 Repository layout
```
AEGIS/
├── README.md                  ← this file (how to run + project details)
├── requirements.txt           ← single Python requirements file (backend + AI + satellite + tests)
├── .env.example               ← single environment template for every component (no secrets)
├── backend/
│   ├── app/
│   │   ├── main.py            ← FastAPI app: incidents, SOS, family assistance, operations CRUD,
│   │   │                        notifications, admin rollups, satellite routes + all AI routers
│   │   ├── auth.py            ← unified auth (local HS256 JWT or Cognito RS256), Principal, department rules
│   │   ├── auth_routes.py     ← /api/v1/auth/*: register, login, me, profile, approval queue
│   │   ├── public.py          ← privacy-safe public feeds (/api/v1/public/*) + announcements
│   │   ├── db.py              ← psycopg connection, idempotent schema bootstrap
│   │   ├── satellite.py       ← satellite job API (/api/v1/satellite/*)
│   │   └── ai/
│   │       ├── snapshots.py   ← builds every module's snapshot from live PostgreSQL tables
│   │       ├── routers.py     ← FastAPI routes for Admin/Food/Rescue/Security/Victim AI
│   │       ├── admin/         ← Administration AI analyzer, chatbot, text analysis
│   │       ├── food/          ← Food & Resources AI analyzer, chatbot, text extraction
│   │       ├── medical/       ← Medical AI FastAPI router, engine, rules, repo, service
│   │       ├── rescue/        ← Rescue AI analyzer, classifier
│   │       ├── security/      ← Security AI analyzer, normalization, text rules
│   │       └── victim/        ← Victim Assistant engine, knowledge base, PostgreSQL store
│   ├── sql/                   ← schema.sql + medical_schema.sql
│   ├── scripts/init_db.py
│   └── tests/                 ← module suites (tests/ai/*) + integration tests
├── frontend/
│   └── src/
│       ├── pages/             ← citizen, department, rescue, medical, food-resources, security
│       ├── components/        ← admin-ai/, food-resources-ai/, medical/, rescue-ai/,
│       │                        security-ai/, victim-ai/, dashboard/, map/ ...
│       ├── services/          ← api.js, authService.js (server auth), medicalService.js, securityAi.js
│       ├── context/AuthContext.jsx
│       └── layouts/guards.jsx ← RequireRole + RequireDepartment
├── satellite/                 ← Sentinel-1/Sentinel-2 Copernicus pipeline + offline tests
└── docs/                      ← integration report, API reference, test results, deployment notes
```

### 2.2 Architecture at a glance
- **One backend**: FastAPI + PostgreSQL (psycopg 3). All modules share the same `/api/v1` prefix, the same error envelope `{"success": false, "error": "...", "detail": ...}`, and the same auth dependency.
- **One auth system**: `POST /api/v1/auth/login` issues a signed JWT containing `sub`, `role` (`citizen`/`department`/`admin`), `department` and `departmentRole`. The frontend stores it and sends `Authorization: Bearer <token>` on every request (the AI panels use the same token). Cognito mode verifies real Cognito JWTs through JWKS with the same claims.
- **One database**: incidents, SOS, family assistance, department operational records (`department_records` JSONB), notifications, audit logs, medical registries (`medical_*`), satellite jobs, victim suggestions/chat, users and verification requests all live in the same PostgreSQL database.
- **AI modules are libraries, not separate services**: the original Lambda analyzers/chatbots run in-process behind FastAPI routes. `app/ai/snapshots.py` maps real rows from the tables into each module's input contract; nothing returns mock data as live and nothing fabricates records. All AI output is labelled decision support; routes never assign, dispatch, approve or mutate stock/records automatically.
- **Frontend**: React 18 + Vite + Tailwind + React Router + MapLibre. Each department has its own guarded layout and navigation; Administration has the control room plus Administration AI; citizens have SOS/report/family/assistant flows. `RequireDepartment department="Administration"` protects `/department/*` so other departments are redirected to their own module; `/approvals` is a standalone shared staff page linked from every department layout. The auth token provider is registered synchronously (with a persisted-session fallback) so the first request after a page reload always carries the bearer token.

### 2.3 The six AI modules in the integrated app

| Module | UI route (department login) | API endpoints | Reads from | Notes |
|---|---|---|---|---|
| Administration AI | `/department/ai` (Administration dept or Super Admin) | `GET /api/v1/admin/ai/summary`, `POST /api/v1/admin/ai/consolidate`, `POST /api/v1/admin/ai/chat` | `incidents`, `sos_requests`, `department_records` (assignments, coordination, field updates), live outputs of the other four department AIs, satellite metadata | Consolidates situation report, priority assessments, duplicate/conflict detection, gaps; redacts PII by default (`AEGIS_EXPOSE_VICTIM_PII`) |
| Food & Resources AI | `/food-resources/ai` (Food & Resources dept or Super Admin) | `GET /api/v1/resources/ai/summary`, `POST /api/v1/resources/ai/analyze`, `POST /api/v1/resources/ai/chat` | `incidents`, food-resources `department_records` (`requests`, `inventory`, `distributions`, `deliveries`, `assignments`, `coordination-requests`) | Demand/shortage analysis, stock verification & expiry/staleness, officer-approved allocation suggestions, grounded chatbot |
| Medical AI | `/medical/ai` and `/medical/situation-report` (Medical dept or Super Admin); registries at `/medical/hospitals`, `/ambulances`, `/hospital-availability`, `/resources`, `/transfers`, `/coordination`, `/field-updates` | `GET /api/v1/medical/ai/overview`, `/ai/requests`, `/ai/requests/{ref}`, `POST /api/v1/medical/ai/requests/{ref}/review`, `/ai/demand`, `/ai/capacity`, `/ai/report`, `/ai/reports`, `POST /api/v1/medical/ai/events`; registry CRUD `/api/v1/medical/*` | `incidents`, `sos_requests`, `medical_hospitals`, `medical_hospital_availability`, `medical_ambulances`, `medical_resources`, `medical_transfers`, `medical_field_updates`, `medical_coordination_requests`, `medical_ai_reviews` | Rule-based clinical review flags (not diagnosis); registry writes limited to Department Head / Hospital Coordinator; operational writes include Medical Staff; admin read-only; snapshots saved on data change |
| Rescue AI | `/rescue/ai` (Rescue dept or Super Admin) | `GET /api/v1/rescue/ai/summary`, `POST /api/v1/rescue/ai/analyze` | `incidents`, `sos_requests`, rescue `department_records` (`teams`, `availability`, `field-updates`, `assignments`, `coordination-requests`), satellite metadata | Priority queue, clusters, capability-based team suggestions (never reserved or dispatched), delay/conflict flags |
| Security AI | `/security/ai` (Security dept or Super Admin) | `GET /api/v1/security/ai/summary`, `POST /api/v1/security/ai/analyze` | `incidents`, `sos_requests`, security records (`assignments`, `field-updates`, `team-availability`, `access-requests`, `crowd-operations`), `evacuations`, coordination requests, satellite metadata | Categorized incidents, road blockages, evacuation requirements, alert conflicts, source-labelled verification states; `POST /analyze` output labelled client-supplied |
| Victim Proactive AI Assistant | `/citizen/assistant` (signed-in citizen; public safety chatbot at `/citizen/safety`) | `GET /api/v1/victim/assistant/overview`, `GET .../suggestions`, `POST .../suggestions/read`, `POST .../chat`, `GET .../chat/history`, `POST .../events` | User's own SOS/report/family/status events (hooks in `main.py`), `victim_ai_suggestions`, `victim_ai_chat`, curated knowledge base in `app/ai/victim/knowledge_base` | Multilingual (en/hi/mr) guidance, deduplicated per event, suggestion cards marked read, never claims rescue was dispatched unless an official status says so |

The original Lambda-compatible handlers (`app/ai/*/handlers`, module `auth`/`adapters`) are preserved and unit-tested for optional AWS deployment, but the running FastAPI app never calls them — it uses `app/auth.py` for every route.

### 2.4 Auth, roles and department permissions

Denominations used everywhere (frontend `DEPARTMENTS`, backend `app/auth.py`):

| Department | Roles |
|---|---|
| Administration | Super Admin (bootstrap `admin` role), National Admin, State Admin, District Admin |
| Rescue | Rescue Department Head, Rescue Team Head, Rescue Team Member |
| Medical | Medical Department Head, Hospital Coordinator, Medical Staff |
| Food & Resources | Food & Resources Department Head, Organization Coordinator, Resource Team Member |
| Security | Security Department Head, Security Representative, Security Personnel |

Permission rules enforced server-side:
- Every AI, operation, admin, notification and satellite endpoint requires a valid bearer token (401 otherwise). Service token (`X-AEGIS-Service-Token`) is accepted only for event triggers (`/api/v1/medical/ai/events`, `/api/v1/victim/assistant/events`).
- Department AI endpoints are accessible only to that department's staff; **Super Admin** (`role=admin`) has cross-department oversight. Administration department roles (National/State/District Admin) access Administration AI only.
- Operational records (`/api/v1/operations/{department}/{resource}`) require staff of that department (or Administration/Super Admin) and are restricted to the allow-listed `resource` names per department.
- Medical writes: registry (`hospitals`, `ambulances`, `resources`) limited to Medical Department Head / Hospital Coordinator; operational writes (transfers, field updates, coordination, reviews) allow Medical Staff too; Super Admin is read-only on medical data.
- Registration approvals: the server computes the approver from the requested role (`APPROVER` map in `app/auth.py`); reviewers can only decide requests assigned to their own level; Super Admin can review any pending request. Decisions are recorded in `audit_logs`.
- Citizen endpoints (`/api/v1/victim/assistant/*`) always scope data to the signed-in user's own `sub`; a citizen cannot read another citizen's suggestions.

### 2.5 Main API endpoints (summary)

Auth:
- `POST /api/v1/auth/register` (citizen instant / department pending), `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `PATCH /api/v1/auth/profile`, `GET /api/v1/auth/verification-requests`, `POST /api/v1/auth/verification-requests/{id}/decide`

Citizen / public:
- `POST /api/v1/incidents` (public report submission), `GET /api/v1/public/incidents` (privacy-safe published markers: only accepted/verified statuses, coordinates rounded, no descriptions/addresses/reporters), `GET /api/v1/public/relief-centres`, `GET /api/v1/public/announcements`, `POST /api/v1/admin/announcements` (staff)
- `POST /api/v1/sos` (works for signed-in or anonymous reporters; `reporter_id` is taken from the token when present), `POST /api/v1/family-assistance`
- `POST /api/v1/incidents/{id}/image` (optional photo upload, JPEG/PNG/WebP up to 5 MB), `GET /api/v1/incidents/{id}/image` (authenticated)
- `POST /api/v1/public/assistant/chat` (public role-aware citizen safety assistant; no live data)

Authenticated / staff:
- `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `PATCH /api/v1/incidents/{id}/status` (staff, actor from token)
- `POST /api/v1/assistant/chat`, `GET /api/v1/assistant/greeting` (role-aware structured assistant)
- `GET /api/v1/sos`, `GET /api/v1/sos/my`, `GET /api/v1/notifications`, `PATCH /api/v1/notifications/{id}/read`
- `GET/POST /api/v1/operations/{department}/{resource}`, `PATCH/DELETE /api/v1/operations/{department}/{resource}/{record_id}`
- Admin rollups: `/api/v1/admin/organizations`, `/api/v1/admin/teams`, `/assignments`, `/coordination-requests`, `/evacuations`, `/resources`, `/audit-logs`, `/admin/notifications`
- Satellite: `/api/v1/satellite/status` (includes the latest analysis result, computed `severity`, acquisition dates and before/after preview flags), `POST /api/v1/satellite/analyses`, `GET /api/v1/satellite/analyses`, `/analyses/{job_id}`, `/imagery/{asset}` (requires `Authorization`; the UI loads imagery as authenticated blobs)
- Satellite outputs: every disaster analyzer (and Sentinel-1 flood SAR) writes `before_preview.png`, `after_preview.png` and `change_map.png`; `metadata.json` and `latest_run.json` include a computed `severity` object (level minimal/low/moderate/high/severe, 0–100 score, affected percent/area and basis). The satellite page displays the before/after comparison side by side and the computed severity card.

See `docs/API_ENDPOINTS.md` for the full table with methods, roles and response shapes.

### 2.6 Data model (PostgreSQL)
Created by `app/db.py` / `sql/schema.sql` and `sql/medical_schema.sql`:
`users`, `verification_requests`, `incidents`, `incident_status_history`, `sos_requests`, `family_assistance`, `department_records`, `aegis_notifications`, `notifications`, `audit_logs` (append-only via trigger), `satellite_analysis_jobs`, `victim_ai_suggestions`, `victim_ai_chat`, and the medical registry/AI tables (`medical_hospitals`, `medical_hospital_availability`, `medical_ambulances`, `medical_resources`, `medical_transfers`, `medical_field_updates`, `medical_coordination_requests`, `medical_ai_reviews`, `medical_ai_snapshots`, `medical_audit_log`).

### 2.7 Testing
- Backend: **486 passed** — 96 Administration AI, 177 Food & Resources AI, 15 Rescue AI, 126 Security AI, 27 Medical AI, 1 Victim scenario suite (6 scenarios), 8 integrated API tests, 29 satellite API tests, 7 role-aware assistant/proactive citizen/incident-photo tests. See `docs/TEST_RESULTS.md`.
- Frontend: **26 Node API/UI source tests**, **18 Vitest component tests** (Security panel, role-aware navigation guards, satellite severity/comparison rendering), production `vite build` succeeds.
- Satellite: offline regression scripts pass (26/26, generalized, generalized CLI 8 tests, realtime, 2 dimension tests, 7 severity/preview tests).

### 2.8 Known limitations
See `docs/INTEGRATION_REPORT.md` § Known limitations for the full list. Key points:
- Verified against a local PostgreSQL 16 database; no live Neon branch, AWS Cognito, Bedrock or Copernicus credentials were available here.
- Bedrock narrative generation is optional and disabled by default (deterministic output used everywhere).
- Satellite imagery is preliminary and requires field verification; live downloads need Copernicus credentials.
- Legacy Lambda handlers are preserved for optional serverless deployment but are not used by the FastAPI app.
- Some existing dashboard stat cards still display `—` where an aggregate API does not exist; AI pages and core flows use live data.

### 2.9 Documentation index
- `docs/INTEGRATION_REPORT.md` — what changed in each module, endpoints mapped, bugs fixed, limitations
- `docs/API_ENDPOINTS.md` — complete endpoint/permission reference
- `docs/TEST_RESULTS.md` — commands and observed results
- `docs/DEPLOYMENT.md` — production deployment notes (AWS/Fargate/Lambda, Cognito, CORS, secrets)

### Shared AEGIS assistant launcher

A floating AEGIS assistant launcher is available across the Citizen, Administration, Rescue, Medical, Food & Resources, and Security layouts. It opens the existing assistant page for the signed-in account's department. The launcher is a common entry point; it does not grant additional permissions or replace the existing authenticated AI APIs. See `docs/FINAL_BUILD_VERIFICATION.md` for the checks performed and the external integrations that still require credentials.
