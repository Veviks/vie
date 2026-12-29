import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.jobs import scheduler
from app.routers import (
    alerts,
    auth,
    body,
    budgets,
    calendar,
    check_ins,
    crew,
    health,
    mail,
    manifesto,
    me,
    money,
    onboarding,
    pages,
    pauses,
    problems,
    tasks,
    whatsapp,
    wishes,
    year,
)
from app.services import problems as problem_alerts

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    jobs = None
    if settings.scheduler_enabled:
        problem_alerts.watch()
        jobs = scheduler.start()
    yield
    if jobs:
        jobs.shutdown(wait=False)


app = FastAPI(title="Vie API", version="0.5.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)
# Only holds the OAuth state during the Google redirect; sign-in itself uses bearer tokens.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie="vie_oauth",
    max_age=600,
    same_site="lax",
    https_only=settings.oauth_redirect_url.startswith("https://"),
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(me.router)
app.include_router(onboarding.router)
app.include_router(money.router)
app.include_router(alerts.router)
app.include_router(tasks.router)
app.include_router(tasks.lists_router)
app.include_router(wishes.router)
app.include_router(budgets.router)
app.include_router(manifesto.router)
app.include_router(calendar.router)
app.include_router(body.router)
app.include_router(mail.router)
app.include_router(whatsapp.router)
app.include_router(crew.router)
app.include_router(check_ins.router)
app.include_router(pauses.router)
app.include_router(year.router)
app.include_router(problems.router)
app.include_router(pages.router)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code, content={"message": exc.detail}, headers=exc.headers
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()
    ]
    return JSONResponse(
        status_code=422, content={"message": "Some fields aren't valid.", "errors": errors}
    )


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"message": "Something went wrong."})
