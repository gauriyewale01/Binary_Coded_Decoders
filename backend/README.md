# AEGIS Backend

FastAPI + PostgreSQL API for the integrated AEGIS project. See the root `README.md` for full setup instructions.

Quick start:
```bash
# from the project root (AEGIS/)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example backend/.env      # set DATABASE_URL, DB_SSLMODE, AEGIS_JWT_SECRET, bootstrap admin
cd backend
python -m scripts.init_db
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health: `http://127.0.0.1:8000/health`
- Docs: `http://127.0.0.1:8000/docs`
- Auth: `app/auth.py` (local PostgreSQL users + HS256 JWT, or Cognito JWTs). See `docs/API_ENDPOINTS.md`.
- AI module routers live under `app/ai/` and read live data through `app/ai/snapshots.py`.
- Tests: `python -m pytest tests -q` (needs a test PostgreSQL database configured via `backend/.env` or `DATABASE_URL`).
