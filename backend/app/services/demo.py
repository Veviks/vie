"""The public demo: "Try the demo" makes a private account full of a made-up person's life.

Each visitor gets their own account (Maya's data, in the visitor's timezone), so they can log,
edit and delete anything without seeing or disturbing anyone else. It's the real app on the real
services; only the outside world is swapped out: saved replies instead of Claude
(demo_answers.py), our own rows instead of Google Calendar (demo_calendar.py), and no push,
Gmail, WhatsApp or scheduled jobs. The account is deleted when the visitor leaves, or after
DEMO_HOURS.

Everything is dated relative to now, and Maya's budget month starts so that today is about its
18th day: far enough in for pace, projections and "ahead of pace" to have something to say.
"""

import logging
import random
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import (
    BudgetPlan,
    Category,
    CategoryRule,
    CheckIn,
    Expense,
    Manifesto,
    Meal,
    MealType,
    MoneyHarshness,
    Notification,
    NotificationType,
    Pause,
    ReminderTone,
    RoutineItem,
    SmallThing,
    SmallThingLog,
    Task,
    TaskList,
    User,
    UserSettings,
    WishItem,
    WorkoutLog,
    YearGoal,
    YearGoalLog,
)
from app.services import (
    ahead,
    calendar,
    cycles,
    day_recap,
    demo_answers,
    demo_calendar,
    demo_limits,
    food_insights,
    late_night,
    money_week,
    month_review,
    pace,
    pauses,
    pillars,
    reminders,
    tasks,
    year,
)
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

NAME = "Maya"
DEFAULT_TIMEZONE = "Asia/Jerusalem"
PAST_MONTHS = 3


class Unavailable(Exception):
    """The demo is off, or full."""


class TooMany(Exception):
    """This visitor started too many demos."""


def start(db: DbSession, visitor: str, timezone: str | None = None) -> User:
    """A new demo account, filled in and ready to sign in to."""
    settings = get_settings()
    if not settings.demo_enabled:
        raise Unavailable("The demo is off right now.")
    if not demo_limits.may_start(visitor):
        raise TooMany("You've opened a few demos already. Try again in an hour.")
    if live_count(db) >= settings.demo_max_live:
        logger.warning("The demo is full")
        raise Unavailable("The demo is full right now. Try again a bit later.")

    now = datetime.now(UTC)
    user = User(
        email=f"demo-{secrets.token_hex(8)}@demo.invalid",  # never a real address
        name=NAME,
        timezone=_known_timezone(timezone),
        onboarding_completed_at=now,
        demo_expires_at=now + timedelta(hours=settings.demo_hours),
    )
    db.add(user)
    db.flush()
    fill(db, user, now)
    logger.info("Started demo %s", user.id)
    return user


def live_count(db: DbSession) -> int:
    return db.scalar(
        select(func.count()).select_from(User).where(User.demo_expires_at.is_not(None))
    )


def remove(db: DbSession, user: User) -> None:
    """Delete a demo account and everything in it (every table cascades from users)."""
    if not user.is_demo:
        raise ValueError("Only demo accounts can be removed this way.")
    user_id = user.id
    db.execute(delete(User).where(User.id == user_id, User.demo_expires_at.is_not(None)))
    db.commit()
    demo_limits.forget([user_id])
    logger.info("Removed demo %s", user_id)


def clean_up(db: DbSession, now: datetime | None = None) -> int:
    """Every few minutes: delete the demos whose time is up."""
    gone = list(
        db.scalars(
            delete(User)
            .where(User.demo_expires_at <= (now or datetime.now(UTC)))
            .returning(User.id)
        )
    )
    db.commit()
    demo_limits.forget(gone)
    if gone:
        logger.info("Removed %s expired demos", len(gone))
    return len(gone)


def _known_timezone(name: str | None) -> str:
    try:
        ZoneInfo(name or DEFAULT_TIMEZONE)
    except (KeyError, ValueError, OSError):
        return DEFAULT_TIMEZONE
    return name or DEFAULT_TIMEZONE


# Maya's life

COFFEE, GROCERIES, OUT = "Coffee and cafés", "Groceries", "Eating out"
TRANSPORT, SHOPPING, HEALTH = "Transport", "Shopping", "Health"
FUN, BILLS = "Fun", "Bills"

BUDGETS = {  # ₪ a month
    COFFEE: 350, GROCERIES: 1600, OUT: 800, TRANSPORT: 450,
    SHOPPING: 600, HEALTH: 300, FUN: 400, BILLS: 600,
}  # fmt: skip
NEXT_MONTH = {**BUDGETS, COFFEE: 250, SHOPPING: 450}

# One ordinary month: (day of the budget month, time, what, ₪, category).
MONTH: list[tuple[int, time, str, int, str]] = [
    (1, time(18, 10), "Supermarket", 286, GROCERIES),
    (2, time(8, 5), "Bus card", 50, TRANSPORT),
    (2, time(18, 40), "Gym membership", 149, HEALTH),
    (3, time(10, 0), "Electricity", 268, BILLS),
    (3, time(20, 15), "Sushi with Noa", 118, OUT),
    (4, time(17, 30), "Fruit and vegetables", 82, GROCERIES),
    (5, time(13, 20), "T-shirt", 89, SHOPPING),
    (6, time(20, 45), "Cinema", 48, FUN),
    (6, time(23, 5), "Taxi home", 38, TRANSPORT),
    (7, time(13, 5), "Falafel", 42, OUT),
    (8, time(18, 0), "Supermarket", 241, GROCERIES),
    (9, time(19, 50), "Pizza", 76, OUT),
    (10, time(8, 5), "Bus card", 50, TRANSPORT),
    (10, time(16, 30), "A novel", 59, FUN),
    (11, time(17, 45), "Market", 64, GROCERIES),
    (12, time(9, 0), "Internet", 79, BILLS),
    (12, time(17, 15), "Pharmacy", 36, HEALTH),
    (13, time(20, 30), "Dinner out", 132, OUT),
    (14, time(23, 40), "Sweater, online", 164, SHOPPING),
    (14, time(22, 50), "Taxi home", 42, TRANSPORT),
    (15, time(18, 20), "Supermarket", 198, GROCERIES),
    (16, time(8, 5), "Bus card", 50, TRANSPORT),
    (16, time(19, 0), "Concert ticket", 120, FUN),
    (17, time(13, 10), "Burger", 68, OUT),
    (20, time(8, 5), "Bus card", 50, TRANSPORT),
    (20, time(18, 0), "Fruit and vegetables", 88, GROCERIES),
    (21, time(20, 0), "Thai takeaway", 94, OUT),
    (22, time(9, 0), "Water", 96, BILLS),
    (22, time(18, 15), "Supermarket", 254, GROCERIES),
    (23, time(12, 40), "Jeans", 199, SHOPPING),
    (23, time(23, 15), "Candles, online", 74, SHOPPING),
    (24, time(21, 0), "Drinks with friends", 64, FUN),
    (25, time(11, 30), "Brunch", 88, OUT),
    (26, time(17, 40), "Market", 110, GROCERIES),
    (27, time(22, 30), "Taxi home", 46, TRANSPORT),
    (28, time(13, 0), "Ramen", 72, OUT),
]
# This month coffee got away from her; other months she has one every other day.
COFFEE_DAYS = (1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 15, 16, 17)
COFFEE_ORDERS = [
    ("Latte", 18),
    ("Latte and croissant", 32),
    ("Iced coffee", 21),
    ("Cappuccino", 17),
]

# (time, meal, what, kcal, protein, carbs, fat, vegetable servings, how it felt)
_M = tuple[time, MealType, str, int, int, int, int, float, str]
B, L, D, S = MealType.breakfast, MealType.lunch, MealType.dinner, MealType.snack
DAYS_OF_FOOD: list[list[_M]] = [
    [
        (time(8, 20), B, "Yogurt, granola and berries", 390, 21, 52, 11, 0.5, "energized"),
        (time(13, 10), L, "Chicken, rice and salad", 610, 43, 62, 19, 2, "steady"),
        (time(16, 45), S, "Banana and almonds", 270, 7, 32, 14, 0, "energized"),
        (time(19, 40), D, "Omelette with feta and toast", 480, 29, 33, 25, 1, "steady"),
    ],
    [
        (time(9, 30), B, "Toast with avocado and egg", 420, 18, 36, 22, 0.5, "steady"),
        (time(14, 45), L, "Falafel in pita", 640, 19, 78, 27, 1, "heavy"),
        (time(21, 40), D, "Pasta with tomato sauce", 720, 22, 112, 19, 1, "heavy"),
    ],
    [
        (time(8, 5), B, "Oatmeal with banana", 340, 11, 62, 6, 0, "energized"),
        (time(12, 50), L, "Tuna salad and bread", 520, 36, 38, 22, 2.5, "energized"),
        (time(17, 0), S, "Apple and almonds", 230, 6, 26, 12, 0, "steady"),
        (time(20, 10), D, "Salmon, potatoes and broccoli", 640, 38, 48, 30, 2, "steady"),
    ],
    [
        (time(10, 40), B, "Cappuccino and croissant", 390, 10, 42, 20, 0, "tired"),
        (time(16, 30), L, "Lentil soup and bread", 460, 22, 68, 10, 1.5, "steady"),
        (time(21, 50), D, "Pizza", 780, 32, 92, 30, 0.5, "heavy"),
    ],
]


@dataclass(frozen=True)
class _Clock:
    """Turns "three days ago at 8:30" into a moment, in the visitor's timezone."""

    now: datetime
    tz: ZoneInfo

    @property
    def today(self) -> date:
        return self.now.astimezone(self.tz).date()

    def on(self, day: date, at: time) -> datetime:
        return datetime.combine(day, at, self.tz).astimezone(UTC)

    def ago(self, days: int) -> date:
        return self.today - timedelta(days=days)


def fill(db: DbSession, user: User, now: datetime) -> None:
    clock = _Clock(now, ZoneInfo(user.timezone))
    # Today is about day 18 of the budget month, whatever the date.
    cycle_day = min(clock.ago(17).day, cycles.MAX_START_DAY)
    user.settings = UserSettings(
        wake_time=time(7),
        sleep_time=time(23, 30),
        quiet_hours_start=time(23),
        quiet_hours_end=time(7),
        reminder_times=[time(9), time(14), time(20, 30)],
        reminder_tone=ReminderTone.balanced,
        money_harshness=MoneyHarshness.brutal,
        budget_cycle_day=cycle_day,
        calendar_ids=[demo_calendar.PERSONAL, demo_calendar.WORK],
        write_calendar_id=demo_calendar.PERSONAL,
        track_calories=True,
        calorie_target=1800,
        weight_kg=Decimal(62),
        weekly_workout_goal=4,
    )
    db.add(Manifesto(user_id=user.id, text=demo_answers.MANIFESTO, version=1))
    _workouts(db, user, clock)
    _meals(db, user, clock)
    _calendar(db, user, clock)
    _lists(db, user, clock)
    _small_life(db, user, clock)
    db.flush()
    _money(db, user, clock)
    db.commit()
    _alerts(db, user, clock)
    pillars.today(db, user)


def _money(db: DbSession, user: User, clock: _Clock) -> None:
    categories = {
        name: Category(user_id=user.id, name=name, monthly_budget=amount * 100, sort_order=i)
        for i, (name, amount) in enumerate(BUDGETS.items())
    }
    db.add_all(categories.values())
    db.flush()

    def expense(day: date, at: time, name: str, agorot: int, category: str | None) -> None:
        when = clock.on(day, at)
        if when > clock.now:
            return
        db.add(
            Expense(
                user_id=user.id,
                description=name,
                clean_name=name,
                amount=agorot,
                category_id=categories[category].id if category else None,
                occurred_at=when,
                category_confidence=0.95 if category else 0.4,
                needs_review=category is None,
            )
        )

    assert user.settings is not None
    this_month = cycles.containing(clock.today, user.settings.budget_cycle_day)
    for back in range(PAST_MONTHS, 0, -1):
        cycle = this_month.shifted(-back)
        varied = random.Random(back)  # the same past for every visitor
        for day, at, name, shekels, category in MONTH:
            factor = varied.uniform(0.85, 1.2)
            if category == SHOPPING and back == 1:
                factor *= 1.6  # last month's review has something to say
            amount = round(shekels * factor) * 100
            expense(cycle.start + timedelta(days=day - 1), at, name, amount, category)
        for day in range(1, 29, 2):
            name, shekels = varied.choice(COFFEE_ORDERS)
            expense(cycle.start + timedelta(days=day - 1), time(8, 35), name, shekels * 100, COFFEE)

    for day, at, name, shekels, category in MONTH:
        when = this_month.start + timedelta(days=day - 1)
        if when < clock.today:
            expense(when, at, name, shekels * 100, category)
    for i, day in enumerate(COFFEE_DAYS):
        when = this_month.start + timedelta(days=day - 1)
        if when < clock.today:
            name, shekels = COFFEE_ORDERS[i % len(COFFEE_ORDERS)]
            expense(when, time(8, 35), name, shekels * 100, COFFEE)
    expense(clock.ago(1), time(19, 20), "Kiosk", 2700, None)
    expense(clock.today, time(8, 35), "Latte and croissant", 3200, COFFEE)
    expense(clock.today, time(12, 45), "Fruit and vegetables", 7400, GROCERIES)

    db.add(CategoryRule(user_id=user.id, pattern="falafel", category_id=categories[OUT].id))
    db.add_all(
        BudgetPlan(
            user_id=user.id,
            cycle_start=this_month.end,
            category_id=categories[name].id,
            amount=amount * 100,
        )
        for name, amount in NEXT_MONTH.items()
    )
    db.add_all(
        [
            WishItem(user_id=user.id, name="Flights to Lisbon", price=115000, saved=64000),
            WishItem(user_id=user.id, name="Running shoes", price=48000, saved=12000, sort_order=1),
        ]
    )


def _workouts(db: DbSession, user: User, clock: _Clock) -> None:
    today = clock.today.weekday()
    lower = RoutineItem(
        user_id=user.id,
        weekday=today,
        workout_type="Lower body",
        time=time(18),
        duration_min=50,
        exercises=[
            {"name": "Squats", "sets": 4, "reps": "8"},
            {"name": "Romanian deadlifts", "sets": 3, "reps": "10"},
            {"name": "Walking lunges", "sets": 3, "reps": "12 each"},
            {"name": "Glute bridges", "sets": 3, "reps": "15"},
        ],
    )
    upper = RoutineItem(
        user_id=user.id,
        weekday=(today + 3) % 7,
        workout_type="Upper body",
        time=time(18),
        duration_min=45,
        exercises=[
            {"name": "Dumbbell press", "sets": 3, "reps": "10"},
            {"name": "Rows", "sets": 3, "reps": "10"},
            {"name": "Shoulder press", "sets": 3, "reps": "8"},
        ],
    )
    pilates = RoutineItem(user_id=user.id, workout_type="Pilates", duration_min=55, exercises=[])
    db.add_all([lower, upper, pilates])
    db.flush()
    done: list[tuple[int, RoutineItem | None, str, time, int, str | None]] = [
        (1, None, "Run", time(7, 10), 28, "4.5 km by the sea"),
        (3, pilates, "Pilates", time(19, 0), 55, None),
        (4, upper, "Upper body", time(18, 0), 45, None),
        (7, lower, "Lower body", time(18, 0), 50, "Squats felt light"),
        (9, None, "Run", time(7, 15), 25, None),
        (11, upper, "Upper body", time(18, 10), 40, None),
        (13, pilates, "Pilates", time(19, 0), 55, None),
    ]
    db.add_all(
        WorkoutLog(
            user_id=user.id,
            date=clock.ago(days),
            at=at,
            workout_type=name,
            duration_min=minutes,
            routine_item_id=item.id if item else None,
            notes=notes,
        )
        for days, item, name, at, minutes, notes in done
    )


def _meals(db: DbSession, user: User, clock: _Clock) -> None:
    # Two full weeks, so the last Sunday-to-Saturday week is always complete.
    for days in range(14, -1, -1):
        for at, kind, what, kcal, protein, carbs, fat, veg, feeling in DAYS_OF_FOOD[
            days % len(DAYS_OF_FOOD)
        ]:
            eaten = clock.on(clock.ago(days), at)
            if eaten <= clock.now:
                db.add(
                    Meal(
                        user_id=user.id,
                        meal_type=kind,
                        description=what,
                        eaten_at=eaten,
                        calories=kcal,
                        calories_source="estimate",
                        protein_g=protein,
                        carbs_g=carbs,
                        fat_g=fat,
                        veg_servings=Decimal(str(veg)),
                        feeling=feeling,
                    )
                )


def _calendar(db: DbSession, user: User, clock: _Clock) -> None:
    def event(
        calendar_id: str, title: str, day: date, starts: time | None, ends: time | None = None
    ) -> None:
        body = calendar._body(user, title, day, starts, ends, starts is None)
        db.add(demo_calendar.build(user, calendar_id, body))

    personal, work = demo_calendar.PERSONAL, demo_calendar.WORK
    # The month view shows whole weeks around this month and the next.
    for offset in range(-38, 63):
        day = clock.today + timedelta(days=offset)
        weekday = day.weekday()
        if weekday < 5:
            event(work, "Team standup", day, time(9, 30), time(9, 45))
        if weekday == 1:
            event(work, "Design review", day, time(14), time(15))
        if weekday == 3:
            event(work, "1:1 with Dana", day, time(11), time(11, 30))
        if weekday == 5 and day.isocalendar().week % 2:
            event(personal, "Brunch with friends", day, time(11), time(13))
        if weekday == 6:
            event(personal, "Family lunch", day, time(13), time(15))
    event(personal, "Coffee with Noa", clock.today, time(16, 30), time(17, 15))
    event(personal, "Book club", clock.today, time(20, 30), time(22))
    event(personal, "Dentist", clock.today + timedelta(days=2), time(8, 15), time(9))
    event(personal, "Dinner at Noa's", clock.today + timedelta(days=4), time(20), time(23))
    event(personal, "Mom's birthday", clock.today + timedelta(days=9), None)
    event(work, "Launch day", clock.today + timedelta(days=12), None)
    for days in (33, 34, 35, 36):
        event(personal, "Lisbon", clock.today + timedelta(days=days), None)


def _lists(db: DbSession, user: User, clock: _Clock) -> None:
    todo = TaskList(user_id=user.id, name="To do", sort_order=0)
    trip = TaskList(user_id=user.id, name="Lisbon", sort_order=1)
    db.add_all([todo, trip])
    db.flush()

    def task(to: TaskList, order: int, text: str, due: datetime | None = None) -> None:
        added = clock.now - timedelta(days=2, minutes=-order)
        row = Task(user_id=user.id, list_id=to.id, text=text, due_at=due, created_at=added)
        if due is not None:  # like the real app, a to-do with a time is in the calendar too
            starts = due.astimezone(clock.tz)
            ends = (starts + timedelta(minutes=tasks.EVENT_MINUTES)).time()
            body = calendar._body(user, text, starts.date(), starts.time(), ends, False)
            event = demo_calendar.build(user, demo_calendar.PERSONAL, body)
            db.add(event)
            db.flush()
            row.calendar_event_id, row.calendar_id = str(event.id), event.calendar_id
        db.add(row)

    task(todo, 1, "Call mom", clock.on(clock.today, time(19)))
    task(todo, 2, "Pay the water bill", clock.on(clock.ago(-1), time(10)))
    task(todo, 3, "Return the sweater")
    task(trip, 1, "Renew passport", clock.on(clock.ago(-6), time(9)))
    task(trip, 2, "Book a room in Alfama")
    task(trip, 3, "Ask Noa for her list of places")


def _small_life(db: DbSession, user: User, clock: _Clock) -> None:
    """Small things, good nights, something she's sitting on, and her goals for the year."""
    # name -> the days ago it was done; one of each is done today, so the friends have a mood
    small: dict[tuple[str, str], tuple[int, ...]] = {
        ("mind", "20 pages"): (0, 1, 2, 4, 5, 8, 9, 12, 13, 15),
        ("mind", "Phone away by ten"): (1, 3, 6, 9, 13),
        ("love", "Call mom"): (2, 5, 7, 12, 14),
        ("love", "Text a friend"): (0, 1, 4, 6, 7, 10),
    }
    things: dict[str, SmallThing] = {}
    for order, ((area, name), done) in enumerate(small.items()):
        thing = SmallThing(user_id=user.id, area=area, name=name, sort_order=order)
        db.add(thing)
        db.flush()
        things[name] = thing
        db.add_all(
            SmallThingLog(user_id=user.id, thing_id=thing.id, date=clock.ago(n)) for n in done
        )

    nights: list[tuple[int, int, str | None]] = [
        (1, 3, "Ran by the sea before work. The light was ridiculous."),
        (2, 3, "Mom laughed so hard she put the phone down."),
        (3, 2, None),
        (4, 1, "Long day. Ordered nothing, went to bed."),
        (6, 4, "Dinner with Noa, and we talked until they closed."),
    ]
    db.add_all(
        CheckIn(user_id=user.id, date=clock.ago(n), mood=mood, line=line)
        for n, mood, line in nights
    )

    asks = clock.on(clock.ago(-1), pauses.ASK_AT)
    db.add_all(
        [
            Pause(user_id=user.id, name="Running shoes", price=48000, ask_at=asks),
            Pause(
                user_id=user.id, name="Scented candle", price=12000, status="dropped",
                ask_at=clock.on(clock.ago(3), pauses.ASK_AT),
                decided_at=clock.on(clock.ago(3), time(10, 20)),
            ),
        ]
    )  # fmt: skip

    n = year.the_year(clock.today)
    starts = max(date(n, 1, 1), clock.ago(20))  # recent enough that what she logged is on pace
    calls = things["Call mom"].id
    for order, (area, title, measure, target, how, said, thing_id) in enumerate(
        [
            ("money", "Save ₪6,000 for Lisbon", "money", 600000,
             "Money moves on the 1st, first", "“Take a real trip”", None),
            ("body", "150 workouts", "workouts", 150,
             "A 15-minute version for busy weeks", "“Strong” and “Busy weeks”", None),
            ("love", "52 calls home", "thing", 52,
             "A quick call, most Sundays", "“My family” and “I call more”", calls),
        ]
    ):  # fmt: skip
        goal = YearGoal(
            user_id=user.id, year=n, area=area, title=title, measure=measure, target=target,
            how=how, said=said, starts_on=starts, thing_id=thing_id, sort_order=order,
        )  # fmt: skip
        db.add(goal)
        if measure == "money" and starts < clock.today:
            db.flush()
            db.add(YearGoalLog(user_id=user.id, goal_id=goal.id, date=clock.today, amount=50000))


def _alerts(db: DbSession, user: User, clock: _Clock) -> None:
    """The inbox. Every number comes from the same code the real alerts use."""
    today, yesterday = clock.today, clock.ago(1)

    def alert(
        kind: NotificationType, at: datetime, title: str, body: str, key: str, link: str,
        *, read: bool = True, expense_id: int | None = None,
    ) -> None:  # fmt: skip
        if at <= clock.now:
            db.add(
                Notification(
                    user_id=user.id,
                    type=kind,
                    title=title,
                    body=body,
                    dedupe_key=key,
                    deep_link=link,
                    scheduled_for=at,
                    sent_at=at,
                    read_at=at if read else None,
                    expense_id=expense_id,
                )
            )

    current = pace.compute(db, user, today)
    coffee = next(c for c in current.categories if c.name == COFFEE)
    # As it stood last night, when the alert went out.
    checked, day = clock.on(yesterday, ahead.CHECK_AT), current.day - 1
    spent = db.scalar(
        select(func.sum(Expense.amount)).where(
            Expense.user_id == user.id,
            Expense.category_id == coffee.id,
            Expense.occurred_at >= current.cycle.window(user).start,
            Expense.occurred_at <= checked,
        )
    )
    projection = spent * current.cycle.days // day // 100 * 100
    alert(
        NotificationType.ahead_of_pace,
        checked,
        f"{format_shekels(spent)} on {COFFEE.lower()}. In {day} days.",
        ahead.template(COFFEE, coffee.budget, projection, MoneyHarshness.brutal),
        f"{ahead._key(coffee.id)}:{yesterday.isoformat()}",
        "/money",
        read=False,
    )

    late = db.scalar(
        select(Expense)
        .where(Expense.user_id == user.id, Expense.clean_name == "Sweater, online")
        .order_by(Expense.occurred_at.desc())
        .limit(1)
    )
    if late is not None:
        at = late_night.clock(late.occurred_at.astimezone(clock.tz).time())
        alert(
            NotificationType.late_night,
            late.occurred_at + timedelta(minutes=1),
            f"{format_shekels(late.amount)} on {late.clean_name.lower()} at {at}.",
            "It's the hour, not the sweater. Close the app. Buy nothing in bed.",
            f"after_purchase:{late.id}",
            "/money",
            expense_id=late.id,
        )

    review = month_review.last_review(db, user)
    if review is not None and review.text:
        alert(
            NotificationType.month_review,
            clock.on(current.cycle.start, month_review.SEND_FROM),
            f"Your {review.start:%B} in money",
            review.text,
            f"{month_review.KIND}:{review.start.isoformat()}",
            "/money/history",
        )

    sunday = food_insights.last_sunday(today)
    _, week = food_insights.week_read(db, user, clock.now)
    if week:
        alert(
            NotificationType.weekly_insight,
            clock.on(sunday, food_insights.WEEK_SEND_FROM),
            "Your food this week",
            week,
            f"food_week:{sunday.isoformat()}",
            "/body",
        )

    money_text = money_week.last_week(db, user, clock.now)
    if money_text:
        alert(
            NotificationType.weekly_insight,
            clock.on(sunday, money_week.WEEK_SEND_FROM),
            f"{format_shekels(money_text[0].spent)} last week",
            money_text[1],
            f"{money_week.KIND}:{sunday.isoformat()}",
            "/money",
        )

    lines = [
        (
            time(9),
            "Lisbon, still on",
            "Coffee took the most this month. Home coffee gets you closer.",
        ),
        (time(14), "Ten minutes outside", "You wrote that you think better away from the screen."),
        (
            time(20, 30),
            "Call mom",
            "It's on your list, and the evening is quiet.",
        ),
    ]
    for day in (yesterday, today):
        for at, title, body in lines:
            alert(
                NotificationType.scheduled_reminder,
                clock.on(day, at),
                title,
                body,
                reminders.dedupe_key(day.isoformat(), at),
                "/manifesto",
                read=day != today,
            )
    recap = day_recap.gather(db, user, yesterday)
    alert(
        NotificationType.day_recap,
        clock.on(yesterday, day_recap.DEFAULT_AT),
        f"Your {yesterday:%A}",
        day_recap.words(db, user, recap),
        f"{day_recap.KIND}:{yesterday.isoformat()}",
        "/goodnight",
    )
    headline, _ = demo_answers.mail(user, clock.now)
    alert(
        NotificationType.mail_summary,
        clock.on(today, time(8)),
        "Your mail: 2 need you",
        headline,
        f"mail:{today.isoformat()}",
        "/#mail",
    )
    db.commit()
