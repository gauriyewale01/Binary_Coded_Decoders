# AEGIS Frontend

React 18 + Vite + Tailwind CSS + React Router + MapLibre GL. See the root `README.md` for full setup instructions.

## Run locally
```bash
cd frontend
npm install
# create .env.local with the VITE_* lines from the root .env.example
# at minimum: VITE_API_BASE_URL=http://localhost:8000 and VITE_AUTH_MODE=server
npm run dev
```
Open `http://localhost:5173`.

## Key routes
- `/login`, `/register`, `/pending` — server-authenticated sign-in and hierarchical registration.
- Citizen: `/citizen`, `/report`, `/citizen/sos`, `/citizen/history`, `/citizen/map`, `/citizen/family`, `/citizen/assistant` (Victim Proactive AI Assistant), `/citizen/safety` (general safety guidance), `/assistance`, `/citizen/notifications`, `/citizen/profile`.
- Administration: `/department` (control room), `/department/ai` (Administration AI), `/department/satellite`, `/approvals`, incident/SOS/map/organization/team/assignment/coordination/evacuation/resource/notification/analytics/audit pages.
- Rescue: `/rescue`, `/rescue/ai` (Rescue AI), `/rescue/incidents`, `/rescue/map`, `/rescue/sos`, teams/availability/assignments/field-updates/requirements/coordination/etc.
- Food & Resources: `/food-resources`, `/food-resources/ai` (Food & Resources AI), requests/inventory/allocations/distributions/deliveries/etc.
- Medical: `/medical`, `/medical/ai` (Medical AI overview), `/medical/situation-report`, hospitals/ambulances/availability/resources/transfers/coordination/field-updates (backed by `/api/v1/medical/*`), plus assignments/requests/map/profiles.
- Security: `/security`, `/security/ai` (Security AI), assignments/requests/incidents/map/crowd/restricted-areas/etc.

## Tests and build
```bash
node --test tests/ai/admin-api.test.mjs tests/ai/food-api.test.mjs   # API client tests
npm test                                                            # Vitest component test (Security AI panel)
npm run build                                                       # production build to dist/
```
