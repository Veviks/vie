from fastapi import APIRouter, Response, status

from app.db import DbSession
from app.schemas.health import HealthResponse
from app.services.health import database_is_up

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(response: Response, db: DbSession) -> HealthResponse:
    if database_is_up(db):
        return HealthResponse(status="ok", database="ok")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="degraded", database="unavailable")
