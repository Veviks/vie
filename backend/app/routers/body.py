from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Meal, Pillar, RoutineItem, WorkoutLog
from app.schemas.body import (
    BodyToday,
    CaloriePlanIn,
    CaloriePlanOut,
    CaloriesToday,
    DayOut,
    ExerciseIn,
    FoodDayOut,
    FoodInsightsOut,
    FoodWeekOut,
    MealIn,
    MealOut,
    MealPhotoIn,
    MealUpdate,
    PlateOut,
    RoutineItemIn,
    RoutineItemOut,
    WorkoutLogIn,
    WorkoutLogOut,
    WorkoutLogUpdate,
)
from app.services import body, calorie_plan, food, food_insights, money, user_settings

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


def _log(w: WorkoutLog) -> WorkoutLogOut:
    return WorkoutLogOut(
        id=w.id,
        date=w.date,
        at=w.at,
        workout_type=w.workout_type,
        duration_min=w.duration_min,
        routine_item_id=w.routine_item_id,
        notes=w.notes,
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
        protein_g=m.protein_g,
        carbs_g=m.carbs_g,
        fat_g=m.fat_g,
        veg_servings=float(m.veg_servings) if m.veg_servings is not None else None,
    )


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, body.NotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


@router.get("/today", response_model=BodyToday)
def today(user: CurrentUser, db: DbSession) -> BodyToday:
    day = money.local_today(user)
    monday = body.monday_of(day)
    items = body.routine(db, user)
    logs = body.logs_between(db, user, monday, monday + timedelta(days=6))
    week = []
    for i in range(7):
        d = monday + timedelta(days=i)
        usual = next((it for it in items if it.weekday == i), None)
        week.append(
            DayOut(
                date=d,
                workouts=[_log(w) for w in logs if w.date == d],
                usual=_item(usual) if usual else None,
            )
        )
    plan = body.plan_for(db, user, day, items)
    line = db.scalar(
        select(Pillar.today_line).where(
            Pillar.user_id == user.id, Pillar.date == day, Pillar.name.ilike("body")
        )
    )
    return BodyToday(
        today=day,
        week=week,
        done_this_week=len(logs),
        goal=body.weekly_goal(db, user),
        suggestion=_item(plan.item) if plan.status == "planned" and plan.item else None,
        body_line=line,
        meals=[_meal(m) for m in body.meals_on(db, user, day)],
        tip=body.tip(db, user, day),
        calories=_calories(db, user, day),
    )


def _calories(db: DbSession, user: CurrentUser, day: date) -> CaloriesToday:
    d = food.day(db, user, day)
    return CaloriesToday(tracking=d.tracking, target=d.target, eaten=d.eaten, unknown=d.unknown)


@router.get("/food-insights", response_model=FoodInsightsOut)
def food_insights_view(user: CurrentUser, db: DbSession) -> FoodInsightsOut:
    """Today's food read, and the summary of the last full week once there's enough to say."""
    day, text = food_insights.today_read(db, user)
    p = day.plate
    week, week_text = food_insights.week_read(db, user)
    return FoodInsightsOut(
        today=FoodDayOut(
            meals=day.meals,
            first_at=day.first_at,
            last_at=day.last_at,
            longest_gap_h=day.longest_gap_h,
            plate=PlateOut(
                calories=p.calories,
                target=p.target,
                protein_g=p.protein_g,
                carbs_g=p.carbs_g,
                fat_g=p.fat_g,
                veg_servings=p.veg_servings,
                protein_ref=p.protein_ref,
                unestimated=p.unestimated,
            )
            if p
            else None,
            text=text,
        ),
        week=FoodWeekOut(
            start=week.start,
            end=week.end,
            days_logged=week.days_logged,
            late_start_days=week.late_start_days,
            late_days=week.late_days,
            long_gap_days=week.long_gap_days,
            avg_first=week.avg_first,
            avg_last=week.avg_last,
            tracking=week.tracking,
            avg_calories=week.avg_calories,
            target=week.target,
            near_target_days=week.near_target_days,
            avg_protein=week.avg_protein,
            protein_ref=week.protein_ref,
            protein_days=week.protein_days,
            avg_veg=week.avg_veg,
            veg_days=week.veg_days,
            text=week_text,
        )
        if week.days_logged >= food_insights.MIN_WEEK_DAYS
        else None,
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


@router.get("/workouts", response_model=list[WorkoutLogOut])
def workouts(user: CurrentUser, db: DbSession, days: int = 28) -> list[WorkoutLogOut]:
    """Workouts logged in the last `days` days, newest first."""
    end = money.local_today(user)
    start = end - timedelta(days=max(1, min(days, 120)) - 1)
    return [_log(w) for w in reversed(body.logs_between(db, user, start, end))]


@router.post("/workouts", response_model=WorkoutLogOut, status_code=status.HTTP_201_CREATED)
def log_workout(payload: WorkoutLogIn, user: CurrentUser, db: DbSession) -> WorkoutLogOut:
    try:
        return _log(
            body.log_workout(
                db,
                user,
                day=payload.date,
                workout_type=payload.workout_type,
                routine_item_id=payload.routine_item_id,
                at=payload.at,
                duration_min=payload.duration_min,
                notes=payload.notes,
            )
        )
    except (body.Invalid, body.NotFound) as exc:
        raise _errors(exc) from exc


@router.put("/workouts/{log_id}", response_model=WorkoutLogOut)
def change_workout(
    log_id: int, payload: WorkoutLogUpdate, user: CurrentUser, db: DbSession
) -> WorkoutLogOut:
    try:
        return _log(
            body.update_log(
                db,
                user,
                log_id,
                day=payload.date,
                workout_type=payload.workout_type,
                at=payload.at,
                duration_min=payload.duration_min,
                notes=payload.notes,
            )
        )
    except (body.Invalid, body.NotFound) as exc:
        raise _errors(exc) from exc


@router.delete("/workouts/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workout(log_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        body.delete_log(db, user, log_id)
    except body.NotFound as exc:
        raise _errors(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
