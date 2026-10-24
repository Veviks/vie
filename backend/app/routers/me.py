from fastapi import APIRouter

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.user import MeResponse, SettingsResponse, SettingsUpdate
from app.services import food, user_settings

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me", response_model=MeResponse)
def read_me(user: CurrentUser, db: DbSession) -> MeResponse:
    return user_settings.me(db, user)


@router.get("/settings", response_model=SettingsResponse)
def read_settings(user: CurrentUser, db: DbSession) -> SettingsResponse:
    return SettingsResponse.model_validate(user_settings.get_for_user(db, user))


@router.patch("/settings", response_model=SettingsResponse)
def update_settings(user: CurrentUser, db: DbSession, changes: SettingsUpdate) -> SettingsResponse:
    was_tracking = user_settings.get_for_user(db, user).track_calories
    saved = user_settings.update_for_user(db, user, changes)
    if saved.track_calories and not was_tracking:
        food.estimate_missing(db, user)  # meals logged earlier today get their estimate too
    return SettingsResponse.model_validate(saved)
