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

## Demo

`/demo` on the frontend opens a private, throwaway account with made-up data: no sign-in, and no
calls to Claude or Google. See `backend/app/services/demo.py`.

## Users (invite-only)

```bash
cd backend
.venv/bin/python -m app.admin create-user someone@gmail.com "Their name" [--admin]
.venv/bin/python -m app.admin list-users
.venv/bin/python -m app.admin disable-user someone@gmail.com   # also signs them out everywhere
.venv/bin/python -m app.admin enable-user someone@gmail.com
```

On Railway, run the same commands inside the backend container:
`railway ssh --service backend -- python -m app.admin list-users`

Sign-in: Google redirects to `/api/auth/callback`; the backend checks the allowlist, stores the
Calendar refresh token encrypted, creates a session and sends the browser to
`FRONTEND_URL/auth#token=…`. The frontend keeps that token and sends it as `Authorization: Bearer`.

## Claude

Every call goes through `app/services/agent.py`: one model per job (`AI_MODEL_*`), usage counted in
`ai_usage`, and `DAILY_AI_CALL_LIMIT` per user. Any failure falls back to non-AI behavior.

To compare models for a job on the app's real prompts (spends a few cents):
`cd backend && .venv/bin/python -m scripts.compare_models --models claude-opus-5-5 claude-sonnet-5-5 --out ../reports/model-comparison.html`

## Frontend (React + Vite PWA)

```bash
cd frontend
npm install
cp .env.example .env.local      # VITE_API_URL=http://localhost:8000 or the Railway URL
npm run dev
```

Design tokens live in `frontend/src/styles/tokens.css`.

New user setup: `create-user`, then `seed-categories <email>` for the starter categories (no budgets).
