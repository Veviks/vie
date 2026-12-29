from fastapi import APIRouter

from app.db import DbSession
from app.deps import CurrentUser
from app.models import CheckIn
from app.schemas.year import CheckInIn, CheckInOut, TonightOut
from app.services import check_ins

router = APIRouter(prefix="/api/check-in", tags=["check-in"])


def _out(row: CheckIn) -> CheckInOut:
    return CheckInOut(date=row.date, mood=row.mood, line=row.line, tomorrow=row.tomorrow)


@router.get("", response_model=TonightOut)
def tonight(user: CurrentUser, db: DbSession) -> TonightOut:
    day, evening = check_ins.night_of(user)
    saved = check_ins.on(db, user, day)
    return TonightOut(
        date=day,
        evening=evening,
        saved=_out(saved) if saved else None,
        notes=check_ins.notes(db, user, day),
        recent=[_out(c) for c in check_ins.recent(db, user) if c.date != day],
    )


@router.put("", response_model=TonightOut)
def save(body: CheckInIn, user: CurrentUser, db: DbSession) -> TonightOut:
    check_ins.save(db, user, body.mood, body.line, body.tomorrow)
    return tonight(user, db)
