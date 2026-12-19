# AEGIS integrated collaboration and assistant update

## Included in this release

- Shared operations workspace exposed to Administration, Rescue, Medical, Food & Resources and Security.
- Central PostgreSQL shared resource registry. All verified department staff can view records; the owning department or Administration can update them.
- Cross-department help requests with recipient acceptance/rejection, status changes, notifications and audit history.
- Persistent shared chat channels: General Coordination, Incident Operations, Resource Coordination, Medical Support and Field Updates.
- Joint operations with participating departments, status tracking and notifications.
- In-place floating assistant panel on citizen and department layouts. It no longer navigates to a separate assistant page.
- Natural-language assistant endpoint. Configure `GROQ_API_KEY` in `backend/.env` to enable Groq generation. If no provider key is configured or the provider is unavailable, the API returns a constrained safety-first fallback rather than pretending a live LLM answered.
- Citizen SOS and department-team SOS flows return situation-specific safety guidance. SOS receipt is explicitly distinguished from responder dispatch.
- Persistent notifications for shared resources, help requests, chat messages, joint operations, incident reports and SOS. Department pages poll for updates; users can opt into browser notifications. Citizen notifications are available in the citizen notification page.
- Separate `.env.example` templates and starter `.env` files for backend, frontend and satellite folders. All secrets remain placeholders and must be supplied by the operator.

## Important configuration

1. Set a real PostgreSQL/Neon `DATABASE_URL` and a unique `AEGIS_JWT_SECRET` in `backend/.env`.
2. Set the bootstrap administrator email/password in `backend/.env` before first startup.
3. Set `GROQ_API_KEY` in `backend/.env` for full natural-language LLM answers. Without it, only the documented safe fallback is active.
4. Set Copernicus Data Space credentials in `satellite/.env` for live satellite data. Offline/mock satellite tests do not validate the user's live account.
5. Do not put provider/database secrets in frontend environment files.

## Verification performed for this update

- Python source compilation: passed.
- Modified JavaScript/JSX parser checks: passed.
- Existing satellite offline regression suite: 26/26 passed.
- Frontend production build was not run because npm dependencies could not be installed in the build environment (registry package was not cached and installation timed out).
- Backend integration tests were not run because the build environment did not have the `psycopg` dependency or a configured PostgreSQL test database. New database-backed workflows therefore still require verification against the operator's configured PostgreSQL instance.

The project contains real database-backed API implementations; live provider and database connectivity depends on the operator's credentials and environment.
