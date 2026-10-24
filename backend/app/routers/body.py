from datetime import date

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Meal, Pillar, RoutineItem
from app.schemas.body import (
    BodyToday,
    CaloriePlanIn,
    CaloriePlanOut,
    CaloriesToday,
    ExerciseIn,
    MealIn,
    MealOut,
    MealPhotoIn,
    MealUpdate,
    PlanOut,
    RoutineItemIn,
    RoutineItemOut,
    SwapIn,
)
from app.services import body, calorie_plan, food, money, user_settings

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
        calories=m.calories,
        calories_source=m.calories_source,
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
        calories=_calories(db, user, day),
    )


def _calories(db: DbSession, user: CurrentUser, day: date) -> CaloriesToday:
    d = food.day(db, user, day)
    return CaloriesToday(tracking=d.tracking, target=d.target, eaten=d.eaten, unknown=d.unknown)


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
        if payload.meal_type is not None:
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
        return _meal(
            food.log_meal(
                db, user, payload.description, eaten_at=payload.eaten_at, feeling=payload.feeling
            )
        )
    except body.Invalid as exc:
        raise _errors(exc) from exc


@router.post("/meals/photo", response_model=MealOut, status_code=status.HTTP_201_CREATED)
def add_meal_photo(payload: MealPhotoIn, user: CurrentUser, db: DbSession) -> MealOut:
    """Claude reads the plate; the photo itself is never stored."""
    try:
        return _meal(
            food.log_photo(
                db,
                user,
                payload.image,
                payload.media_type,
                note=payload.note,
                eaten_at=payload.eaten_at,
            )
        )
    except (body.Invalid, food.Invalid) as exc:
        raise _errors(exc) from exc


@router.patch("/meals/{meal_id}", response_model=MealOut)
def change_meal(meal_id: int, payload: MealUpdate, user: CurrentUser, db: DbSession) -> MealOut:
    try:
        before = body.get_meal(db, user, meal_id).description
        meal = body.update_meal(
            db,
            user,
            meal_id,
            eaten_at=payload.eaten_at,
            description=payload.description,
            meal_type=payload.meal_type,
            feeling=payload.feeling,
            clear_feeling=payload.clear_feeling,
        )
        if payload.clear_calories:
            meal = food.set_calories(db, user, meal_id, None)
        elif payload.calories is not None:
            meal = food.set_calories(db, user, meal_id, payload.calories)
        elif meal.description != before:
            meal = food.reestimate(db, user, meal)
        return _meal(meal)
    except (body.Invalid, body.NotFound, food.Invalid) as exc:
        raise _errors(exc) from exc


@router.delete("/meals/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meal(meal_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        body.delete_meal(db, user, meal_id)
    except body.NotFound as exc:
        raise _errors(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _calorie_plan(p: calorie_plan.Plan) -> CaloriePlanOut:
    return CaloriePlanOut(**p.__dict__)


@router.get("/calorie-plan", response_model=CaloriePlanOut | None)
def current_plan(user: CurrentUser, db: DbSession) -> CaloriePlanOut | None:
    """The calculated target in use, if they chose one and the details are complete."""
    plan = calorie_plan.for_user(db, user, user_settings.get_for_user(db, user))
    return _calorie_plan(plan) if plan else None


@router.post("/calorie-plan/preview", response_model=CaloriePlanOut)
def preview_plan(payload: CaloriePlanIn, user: CurrentUser, db: DbSession) -> CaloriePlanOut:
    """What the target would be with these details and today's routine. Saves nothing."""
    try:
        return _calorie_plan(
            calorie_plan.calculate(
                **payload.model_dump(),
                workouts_per_week=calorie_plan.workouts_per_week(db, user),
            )
        )
    except calorie_plan.Missing as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.post("/meals/{meal_id}/estimate", response_model=MealOut)
def estimate_meal(meal_id: int, user: CurrentUser, db: DbSession) -> MealOut:
    """Ask for a calorie estimate for one meal (for meals logged before tracking was on)."""
    try:
        return _meal(food.estimate_one(db, user, meal_id))
    except (body.NotFound, food.Invalid) as exc:
        raise _errors(exc) from exc
