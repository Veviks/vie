from fastapi import APIRouter, HTTPException, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.year import DecideIn, PauseIn, PauseOut, PausesOut
from app.services import pauses, wishes
from app.services.money_format import ParseError

router = APIRouter(prefix="/api/pauses", tags=["pauses"])


def _out(v: pauses.PauseView) -> PauseOut:
    return PauseOut(
        id=v.pause.id,
        name=v.pause.name,
        price=v.pause.price,
        put_aside=v.put_aside,
        days_of_line=v.days_of_line,
        ask_at=v.pause.ask_at,
    )


@router.get("", response_model=PausesOut)
def list_pauses(user: CurrentUser, db: DbSession) -> PausesOut:
    return PausesOut(
        waiting=[_out(v) for v in pauses.waiting(db, user)],
        let_go=pauses.let_go_total(db, user),
    )


@router.post("", response_model=PauseOut, status_code=status.HTTP_201_CREATED)
def sit_on_it(body: PauseIn, user: CurrentUser, db: DbSession) -> PauseOut:
    try:
        return _out(pauses.add(db, user, body.text))
    except (ParseError, pauses.Invalid) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/{pause_id}", response_model=PauseOut)
def read(pause_id: int, user: CurrentUser, db: DbSession) -> PauseOut:
    try:
        return _out(pauses.view(db, user, pause_id))
    except pauses.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/{pause_id}/decide", response_model=PausesOut)
def decide(pause_id: int, body: DecideIn, user: CurrentUser, db: DbSession) -> PausesOut:
    try:
        pauses.decide(db, user, pause_id, body.choice)
    except pauses.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (pauses.Invalid, wishes.Invalid) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return list_pauses(user, db)
