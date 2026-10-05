# Vie

A whole life, and you on it. See `CLAUDE.md` for the full brief.

## Backend (FastAPI)

```bash
cd backend
uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt
cp .env.example .env            # point DATABASE_URL at a local Postgres
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Tests: `.venv/bin/pytest` (needs Postgres; set `DATABASE_URL` or use the default in `tests/conftest.py`).
Lint: `.venv/bin/ruff check . && .venv/bin/ruff format --check .`

Railway: root directory `backend`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`,
pre-deploy `alembic upgrade head`, health check `/api/health`.

## Frontend (React + Vite PWA)

```bash
cd frontend
npm install
cp .env.example .env.local      # VITE_API_URL=http://localhost:8000 or the Railway URL
npm run dev
```

Design tokens live in `frontend/src/styles/tokens.css`.
