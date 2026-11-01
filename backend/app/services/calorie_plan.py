"""A daily calorie target calculated from the user's body, goal and workout routine.

Code computes (never Claude): resting energy by the Mifflin-St Jeor equation, times an activity
factor from how many workouts the weekly routine has, then the goal's adjustment. Safety floors
keep a "lose" target from going too low. It recalculates whenever the routine or details change.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session as DbSession

from app.models import User, UserSettings
from app.services import body

# Workouts a week -> activity factor (the standard sedentary-to-very-active scale).
ACTIVITY = [
    (0, 1.2, "little exercise"),
    (1, 1.375, "light"),
    (3, 1.55, "moderate"),
    (6, 1.725, "very active"),
]
GOALS = {"lose": {"gentle": -250, "steady": -500}, "maintain": {None: 0}, "gain": {None: 300}}
FLOOR = {"female": 1200, "male": 1500}


class Missing(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    resting: int  # kcal a day at rest
    workouts_per_week: int
    activity_factor: float
    activity_label: str
    maintenance: int  # resting x activity
    adjustment: int  # the goal's change
    target: int  # rounded to 50, never under the safety floor
    floored: bool  # the floor raised it


def _activity(workouts: int) -> tuple[float, str]:
    factor, label = ACTIVITY[0][1], ACTIVITY[0][2]
    for minimum, f, name in ACTIVITY:
        if workouts >= minimum:
            factor, label = f, name
    return factor, label


def calculate(
    *,
    sex: str,
    age: int,
    height_cm: int,
    weight_kg: float | Decimal,
    goal: str,
    goal_pace: str | None,
    workouts_per_week: int,
) -> Plan:
    if sex not in FLOOR:
        raise Missing("Choose female or male for the formula.")
    if not (16 <= age <= 100 and 120 <= height_cm <= 230 and 35 <= float(weight_kg) <= 250):
        raise Missing("Check your age (16-100), height (120-230 cm) and weight (35-250 kg).")
    if goal not in GOALS:
        raise Missing("Choose a goal: lose, maintain or gain.")
    pace = goal_pace if goal == "lose" else None
    if pace not in GOALS[goal]:
        raise Missing("Choose how fast: gentle or steady.")
    resting = 10 * float(weight_kg) + 6.25 * height_cm - 5 * age + (5 if sex == "male" else -161)
    factor, label = _activity(workouts_per_week)
    maintenance = resting * factor
    adjustment = GOALS[goal][pace]
    raw = round((maintenance + adjustment) / 50) * 50
    floor = max(FLOOR[sex], round(resting / 50) * 50) if goal == "lose" else FLOOR[sex]
    return Plan(
        resting=round(resting),
        workouts_per_week=workouts_per_week,
        activity_factor=factor,
        activity_label=label,
        maintenance=round(maintenance),
        adjustment=adjustment,
        target=max(raw, floor),
        floored=raw < floor,
    )


def workouts_per_week(db: DbSession, user: User) -> int:
    """Their weekly goal; before they set one, their saved workouts with a usual day."""
    goal = body.weekly_goal(db, user)
    if goal is not None:
        return goal
    return sum(1 for i in body.routine(db, user) if i.weekday is not None)


def for_user(db: DbSession, user: User, settings: UserSettings) -> Plan | None:
    """The calculated plan, or None if they set their own number or details are missing."""
    if settings.calorie_mode != "calculated":
        return None
    try:
        return calculate(
            sex=settings.sex or "",
            age=settings.age or 0,
            height_cm=settings.height_cm or 0,
            weight_kg=settings.weight_kg or 0,
            goal=settings.goal or "",
            goal_pace=settings.goal_pace,
            workouts_per_week=workouts_per_week(db, user),
        )
    except Missing:
        return None


def target(db: DbSession, user: User, settings: UserSettings) -> int | None:
    """The target in use: calculated when chosen (and complete), else their own number."""
    plan = for_user(db, user, settings)
    return plan.target if plan else settings.calorie_target
