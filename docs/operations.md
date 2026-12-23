# Operations

Deploying Vie and managing its users. The [README](../README.md) covers what it is and how to run it.

## Deploying

Railway: root directory `backend`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`,
pre-deploy `alembic upgrade head`, health check `/api/health`. Every push to `main` deploys the backend.

The frontend goes to Vercel from the repo root: `vercel deploy --prod`.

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

New user setup: `create-user`, then `seed-categories <email>` for the starter categories (no budgets).

## Claude

Every call goes through `app/services/agent.py`: one model per job (`AI_MODEL_*`), usage counted in
`ai_usage`, and `DAILY_AI_CALL_LIMIT` per user. Any failure falls back to non-AI behavior.

To compare models for a job on the app's real prompts (spends a few cents):
`cd backend && .venv/bin/python -m scripts.compare_models --models claude-opus-5-5 claude-sonnet-5-5 --out ../reports/model-comparison.html`

## Demo

On by default. `DEMO_ENABLED=false` turns it off; the other limits are the `demo_*` settings in `backend/app/config.py`.
