"""Home's friends, the small things behind Mind and Love, and "Tell Vie anything"."""

from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.year import (
    DoneIn,
    FriendOut,
    LoggedOut,
    SmallThingIn,
    SmallThingOut,
    TellIn,
    TellOut,
)
from app.services import crew, money, small_things, tell

router = APIRouter(prefix="/api", tags=["crew"])


@router.get("/crew", response_model=list[FriendOut])
def friends(user: CurrentUser, db: DbSession) -> list[FriendOut]:
    done = small_things.done_on(db, user, money.local_today(user))
    rows = small_things.things(db, user)
    return [
        FriendOut(
            area=f.area,
            percent=f.percent,
            level=f.level,
            value=f.value,
            label=f.label,
            line=f.line,
            empty=f.empty,
            things=[
                SmallThingOut(id=t.id, area=t.area, name=t.name, done=t.id in done)
                for t in rows
                if t.area == f.area
            ],
        )
        for f in crew.friends(db, user)
    ]


@router.post("/small-things", response_model=list[FriendOut], status_code=status.HTTP_201_CREATED)
def add_thing(body: SmallThingIn, user: CurrentUser, db: DbSession) -> list[FriendOut]:
    try:
        small_things.add(db, user, body.area, body.name)
    except small_things.Invalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return friends(user, db)


@router.put("/small-things/{thing_id}/today", response_model=list[FriendOut])
def mark_thing(thing_id: int, body: DoneIn, user: CurrentUser, db: DbSession) -> list[FriendOut]:
    try:
        small_things.mark(db, user, thing_id, body.done)
    except small_things.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return friends(user, db)


@router.delete("/small-things/{thing_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_thing(thing_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        small_things.remove(db, user, thing_id)
    except small_things.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tell", response_model=TellOut)
def tell_vie(body: TellIn, user: CurrentUser, db: DbSession) -> TellOut:
    if not body.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tell me anything first.")
    told = tell.handle(db, user, body.text)
    return TellOut(
        logged=[LoggedOut(**vars(x)) for x in told.logged],
        missed=told.missed,
        answer=told.answer,
    )
