from datetime import date

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Meal, Pillar, RoutineItem
from app.schemas.body import (
    BodyToday,
    ExerciseIn,
    MealIn,
    MealOut,
    MealUpdate,
    PlanOut,
    RoutineItemIn,
    RoutineItemOut,
    SwapIn,
)
from app.services import body, money

router = APIRouter(prefix="/api/body", tags=["body"])


def _item(i: RoutineItem) -> RoutineItemOut:
    return RoutineItemOut(
        id=i.id,
        weekday=i.weekday,
        workout_type=i.workout_type,
        time=i.time,
        duration_min=i.duration_min,
        exercises=[ExerciseIn(**e) for e in i.exercises],
    )


def _plan(p: body.Plan) -> PlanOut:
    return PlanOut(
        date=p.day, status=p.status, swapped=p.swapped, workout=_item(p.item) if p.item else None
    )


def _meal(m: Meal) -> MealOut:
    return MealOut(
        id=m.id,
        meal_type=m.meal_type,
        description=m.description,
        eaten_at=m.eaten_at,
        feeling=m.feeling,
    )


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, body.NotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


@router.get("/today", response_model=BodyToday)
def today(user: CurrentUser, db: DbSession) -> BodyToday:
    day = money.local_today(user)
    week = body.week(db, user, day)
    today_plan = week[day.weekday()]
    workouts = [p for p in week if p.status != "rest" and p.item is not None]
    number = next((n for n, p in enumerate(workouts, 1) if p.day == day), None)
    line = db.scalar(
        select(Pillar.today_line).where(
            Pillar.user_id == user.id, Pillar.date == day, Pillar.name.ilike("body")
        )
    )
    return BodyToday(
        today=_plan(today_plan),
        week=[_plan(p) for p in week],
        done_this_week=sum(p.status == "done" for p in week),
        planned_this_week=len(workouts),
        session_number=number,
        body_line=line,
        meals=[_meal(m) for m in body.meals_on(db, user, day)],
        tip=body.tip(db, user, day),
    )


@router.get("/routine", response_model=list[RoutineItemOut])
def get_routine(user: CurrentUser, db: DbSession) -> list[RoutineItemOut]:
    return [_item(i) for i in body.routine(db, user)]


@router.post("/routine", response_model=RoutineItemOut, status_code=status.HTTP_201_CREATED)
def add_routine_item(payload: RoutineItemIn, user: CurrentUser, db: DbSession) -> RoutineItemOut:
    try:
        return _item(body.save_item(db, user, **_fields(payload)))
    except (body.Invalid, body.NotFound) as exc:
        raise _errors(exc) from exc


@router.put("/routine/{item_id}", response_model=RoutineItemOut)
def change_routine_item(
    item_id: int, payload: RoutineItemIn, user: CurrentUser, db: DbSession
) -> RoutineItemOut:
    try:
        return _item(body.save_item(db, user, item_id=item_id, **_fields(payload)))
    except (body.Invalid, body.NotFound) as exc:
        raise _errors(exc) from exc


@router.delete("/routine/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_routine_item(item_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        body.delete_item(db, user, item_id)
    except body.NotFound as exc:
        raise _errors(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _fields(p: RoutineItemIn) -> dict:
    return {
        "weekday": p.weekday,
        "workout_type": p.workout_type,
        "at": p.time,
        "duration_min": p.duration_min,
        "exercises": [e.model_dump() for e in p.exercises],
    }


def _day(value: date | None, user: CurrentUser) -> date:
    return value or money.local_today(user)


@router.post("/sessions/finish", response_model=PlanOut)
def finish(user: CurrentUser, db: DbSession, day: date | None = None) -> PlanOut:
    try:
        return _plan(body.finish(db, user, _day(day, user)))
    except body.Invalid as exc:
        raise _errors(exc) from exc


@router.post("/sessions/skip", response_model=PlanOut)
def skip(user: CurrentUser, db: DbSession, day: date | None = None) -> PlanOut:
    return _plan(body.skip(db, user, _day(day, user)))


@router.post("/sessions/swap", response_model=PlanOut)
def swap(payload: SwapIn, user: CurrentUser, db: DbSession, day: date | None = None) -> PlanOut:
    try:
        return _plan(body.swap(db, user, _day(day, user), payload.routine_item_id))
    except body.NotFound as exc:
        raise _errors(exc) from exc


@router.post("/sessions/undo", response_model=PlanOut)
def undo(user: CurrentUser, db: DbSession, day: date | None = None) -> PlanOut:
    return _plan(body.undo(db, user, _day(day, user)))


@router.post("/meals", response_model=MealOut, status_code=status.HTTP_201_CREATED)
def add_meal(payload: MealIn, user: CurrentUser, db: DbSession) -> MealOut:
    try:
        return _meal(
            body.add_meal(
                db,
                user,
                payload.description,
                meal_type=payload.meal_type,
                eaten_at=payload.eaten_at,
                feeling=payload.feeling,
            )
        )
    except body.Invalid as exc:
        raise _errors(exc) from exc


@router.patch("/meals/{meal_id}", response_model=MealOut)
def change_meal(meal_id: int, payload: MealUpdate, user: CurrentUser, db: DbSession) -> MealOut:
    try:
        return _meal(
            body.update_meal(
                db,
                user,
                meal_id,
                eaten_at=payload.eaten_at,
                description=payload.description,
                meal_type=payload.meal_type,
                feeling=payload.feeling,
                clear_feeling=payload.clear_feeling,
            )
        )
    except (body.Invalid, body.NotFound) as exc:
        raise _errors(exc) from exc


@router.delete("/meals/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meal(meal_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        body.delete_meal(db, user, meal_id)
    except body.NotFound as exc:
        raise _errors(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
