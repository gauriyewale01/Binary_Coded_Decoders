# AEGIS API Endpoints

Base URL: `http://localhost:8000` (dev). All JSON responses use `success: true` on success; errors return `{"success": false, "error": "<message>", "detail": ...}` with an HTTP status (400, 401, 403, 404, 405, 409, 422, 503).

Authentication: send `Authorization: Bearer <token>` obtained from `POST /api/v1/auth/login`. Machine triggers may send `X-AEGIS-Service-Token` where noted.

## Authentication

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/auth/register` | public | Citizen → immediate session; department → pending verification request routed to the role's approver |
| POST | `/api/v1/auth/login` | public | Email/password (local mode) → `{user, token}` |
| GET | `/api/v1/auth/me` | user | Current user from token |
| PATCH | `/api/v1/auth/profile` | user | Update `name` / `phone` → `{user, token}` |
| GET | `/api/v1/auth/verification-requests` | staff | Pending requests this reviewer may decide |
| POST | `/api/v1/auth/verification-requests/{id}/decide` | staff | `{decision: "Approved"\|"Rejected"}`; authority checked; audit logged |

## Citizen and public

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/incidents` | public | Submit emergency report (creates notifications, audit log, victim suggestion for signed-in reporter, medical refresh) |
| GET | `/api/v1/public/incidents` | public | Published incident markers only (accepted/verified statuses, coordinates rounded to 2 dp, no description/address/reporter) |
| GET | `/api/v1/public/relief-centres` | public | Active evacuation/shelter records |
| GET | `/api/v1/public/announcements` | public | Staff-published announcements |
| POST | `/api/v1/admin/announcements` | staff | Publish a public announcement `{title, body}` |
| POST | `/api/v1/sos` | public | SOS submission |
| POST | `/api/v1/family-assistance` | public | Missing/separated family request (`requester_id` optional) |
| GET | `/api/v1/incidents`, `/api/v1/incidents/{id}` | any signed-in user | Incident list/detail |
| PATCH | `/api/v1/incidents/{id}/status` | staff | Update status; actor taken from token; history + audit + notification + victim event |
| GET | `/api/v1/sos` | staff | All SOS requests |
| GET | `/api/v1/sos/my` | user | Own SOS (staff may pass `reporter_id`) |

## Operational records (shared department CRUD)

`GET /api/v1/operations/{department}/{resource}` · `POST` (201) · `PATCH /{record_id}` · `DELETE /{record_id}`
Requires staff of that department (or Administration / Super Admin). Allowed resource types:
- `rescue`: teams, availability, assignments, evacuations, resources, field-updates, requirements, coordination-requests, organizations, personnel, capabilities, equipment, notifications
- `medical`: hospitals, ambulances, organizations, teams, personnel, hospital-availability, resources, assignments, evacuations, transfers, blood-banks, coordination-requests, field-updates, notifications
- `food-resources`: requests, inventory, resources, assignments, evacuations, allocations, distributions, deliveries, organizations, suppliers, warehouses, distribution-centres, kitchens, teams, personnel, shortages, coordination-requests, field-updates, notifications
- `security`: organizations, teams, personnel, team-availability, evacuations, assignments, resources, crowd-operations, restricted-areas, access-requests, coordination-requests, field-updates, notifications

Body: `{title, status?, priority?, incident_id?, location?, data?, actor_id?}`; `actor_id` is always overridden with the authenticated user.

## Administration rollups (staff)

`GET /api/v1/admin/organizations` (optional `department`, `status`), `PATCH /api/v1/admin/organizations/{record_id}/status`, `GET /api/v1/admin/notifications`, `GET /api/v1/notifications`, `PATCH /api/v1/notifications/{id}/read`, `GET /api/v1/admin/teams`, `/admin/assignments`, `/admin/coordination-requests`, `/admin/evacuations`, `/admin/resources`, `/admin/audit-logs` (all `?department=&limit=` where applicable).

## AI modules

### Administration AI — Administration dept or Super Admin
| Method | Path | Body / Query | Returns |
|---|---|---|---|
| GET | `/api/v1/admin/ai/summary` | — | `{success, intelligence, meta}` |
| POST | `/api/v1/admin/ai/consolidate` | snapshot JSON object | `{success, intelligence, meta}` |
| POST | `/api/v1/admin/ai/chat` | `{question}` | `{success, answer, chat, meta}` |

### Food & Resources AI — Food & Resources dept or Super Admin
| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/v1/resources/ai/summary` | — | `{success, analysis, meta}` |
| POST | `/api/v1/resources/ai/analyze` | snapshot JSON object | `{success, analysis, meta}` |
| POST | `/api/v1/resources/ai/chat` | `{question}` | `{success, answer, chat, meta}` |

### Rescue AI — Rescue dept or Super Admin
`GET /api/v1/rescue/ai/summary` → `{success, intelligence}` · `POST /api/v1/rescue/ai/analyze` (snapshot body) → `{success, intelligence}`.

### Security AI — Security dept or Super Admin
`GET /api/v1/security/ai/summary` → `{success, intelligence, requestId}` · `POST /api/v1/security/ai/analyze` (body) → `{success, intelligence, requestId}` (labelled `client_supplied`).

### Medical AI — Medical dept roles or Super Admin (Super Admin read-only)
AI: `GET /api/v1/medical/ai/overview`, `GET /api/v1/medical/ai/requests?detail=&review_level=`, `GET /api/v1/medical/ai/requests/{ref}`, `POST /api/v1/medical/ai/requests/{ref}/review` (`{decision, clinically_verified, note}`), `GET /api/v1/medical/ai/demand`, `GET /api/v1/medical/ai/capacity`, `GET /api/v1/medical/ai/report`, `GET /api/v1/medical/ai/reports`, `POST /api/v1/medical/ai/events` (medical/admin or service token).
Registries: `GET/POST /api/v1/medical/hospitals`, `GET/POST /api/v1/medical/hospitals/{id}/availability`, `GET /api/v1/medical/hospitals/availability`, `GET/POST /api/v1/medical/ambulances`, `PATCH /api/v1/medical/ambulances/{id}/status`, `GET/POST /api/v1/medical/resources`, `PATCH /api/v1/medical/resources/{id}`, `GET/POST /api/v1/medical/transfers`, `PATCH /api/v1/medical/transfers/{id}/status`, `GET/POST /api/v1/medical/field-updates`, `GET/POST /api/v1/medical/coordination-requests`, `PATCH /api/v1/medical/coordination-requests/{id}`.
Writes: registry writers = Medical Department Head, Hospital Coordinator; operational writers include Medical Staff.

### Victim Proactive AI Assistant — any signed-in user (own data only)
| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/v1/victim/assistant/suggestions` | — | `{success, suggestions}` |
| POST | `/api/v1/victim/assistant/suggestions/read` | `{suggestion_id}` | `{success, suggestion}` |
| POST | `/api/v1/victim/assistant/chat` | `{message, language}` (en/hi/mr) | assistant reply |
| GET | `/api/v1/victim/assistant/chat/history` | — | `{success, history}` |
| POST | `/api/v1/victim/assistant/events` | event object | staff or `X-AEGIS-Service-Token`: create a proactive suggestion |

## Satellite (staff)

`GET /api/v1/satellite/status`, `POST /api/v1/satellite/analyses`, `GET /api/v1/satellite/analyses`, `GET /api/v1/satellite/analyses/{job_id}`, `GET /api/v1/satellite/imagery/{asset}`.

`POST /api/v1/satellite/analyses` (202) body:
- `mode`: `auto` (default) | `sentinel2` | `sentinel1`
- `disaster_type`: `flood` (default) | `wildfire` | `drought` | `landslide` | `cyclone`
- `region_name` (optional label)
- `aoi`: exactly one of
  - `{"type":"bbox","bbox":[west,south,east,north]}` (WGS84 degrees, west<east, south<north)
  - `{"type":"point","lat":...,"lon":...,"radius_km":...}` (radius 0..1000 km, default 10)
  - `{"type":"polygon","polygon":[[lon,lat],...]}` (>=3 vertices)
  - `{"type":"geojson","geojson":{...}}` (Point/LineString/Polygon/Multi*/Feature/FeatureCollection)
- either `dates`: `{before_from, before_to, after_from, after_to}` (YYYY-MM-DD, non-overlapping windows, `after_to` not in the future, each window <= 366 days)
- or `rolling`: `true` or `{recent_days (1..365), baseline_days (1..366), gap_days (0..90), reference_date?}` (anchored at today)

Invalid coordinates, dates, spans or disaster names return **422** with details; missing Copernicus credentials return **400**; one active job at a time returns **409**. `GET /status` returns engine/credential state, latest real run, supported disasters/modes and optional `.env` defaults (no hardcoded area or bundled sample). `GET /imagery/{asset}` serves files from the latest real processed directory (`change_map.png`, `metadata.json`, disaster GeoTIFFs).

## Health

`GET /health` (public) → database connectivity and table list. `GET /` → service info. `/docs` → Swagger UI.

## Shared collaboration additions

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/shared/resources` | List shared resource records for verified department users |
| POST | `/api/v1/shared/resources` | Add a resource owned by the signed-in department |
| PATCH | `/api/v1/shared/resources/{resource_id}` | Update a resource by its owning department or Administration |
| GET | `/api/v1/collaboration/help-requests` | List help requests involving the signed-in department or Administration |
| POST | `/api/v1/collaboration/help-requests` | Request assistance from another department |
| PATCH | `/api/v1/collaboration/help-requests/{request_id}` | Accept, reject, progress, complete or cancel a help request with permission checks |
| GET | `/api/v1/collaboration/messages?channel_id=general` | Read an authorized coordination channel |
| POST | `/api/v1/collaboration/messages` | Send a persistent department message |
| GET | `/api/v1/collaboration/joint-operations` | List joint operations visible to the signed-in department |
| POST | `/api/v1/collaboration/joint-operations` | Create a joint operation and notify participating departments |
| PATCH | `/api/v1/collaboration/joint-operations/{operation_id}` | Update status/progress as a participant or Administration |
| POST | `/api/v1/assistant/chat` | Ask the floating AEGIS assistant a natural-language question |

The collaboration endpoints require an authenticated department/admin account. Resource visibility is shared, while editing is restricted to the owning department or Administration. Help requests are visible to the requester, recipient and Administration. Chat messages are visible according to channel scope. Joint operations are visible to participating departments and Administration.
