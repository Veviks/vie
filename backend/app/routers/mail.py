from fastapi import APIRouter

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.mail import MailItemOut, MailOut
from app.services import mail

router = APIRouter(prefix="/api/mail", tags=["mail"])


def _out(db: DbSession, user: CurrentUser, summary: mail.Summary | None) -> MailOut:
    if summary is None:
        return MailOut(connected=mail.is_connected(db, user))
    return MailOut(
        connected=True,
        headline=summary.headline,
        items=[MailItemOut(**item) for item in summary.items],
        checked_at=summary.checked_at,
    )


@router.get("", response_model=MailOut)
def today(user: CurrentUser, db: DbSession) -> MailOut:
    """Today's summary; fetched again if it's more than half an hour old."""
    return _out(db, user, mail.refresh(db, user))


@router.post("/refresh", response_model=MailOut)
def refresh(user: CurrentUser, db: DbSession) -> MailOut:
    return _out(db, user, mail.refresh(db, user, force=True))
