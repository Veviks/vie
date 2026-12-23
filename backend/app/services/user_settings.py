from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import OAuthToken, User, UserSettings
from app.schemas.user import MeResponse, SettingsUpdate


def me(db: DbSession, user: User) -> MeResponse:
    calendar_connected = user.is_demo or (
        db.scalar(
            select(OAuthToken.id).where(
                OAuthToken.user_id == user.id,
                OAuthToken.provider == "google",
                OAuthToken.scopes.contains("calendar"),
            )
        )
        is not None
    )
    return MeResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        is_admin=user.is_admin,
        timezone=user.timezone,
        needs_onboarding=user.onboarding_completed_at is None,
        calendar_connected=calendar_connected,
        is_demo=user.is_demo,
    )


def get_for_user(db: DbSession, user: User) -> UserSettings:
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if settings is None:
        settings = UserSettings(user_id=user.id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def update_for_user(db: DbSession, user: User, changes: SettingsUpdate) -> UserSettings:
    settings = get_for_user(db, user)
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)
    return settings
