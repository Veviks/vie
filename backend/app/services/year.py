"""The year: Vie asks what it should hold, turns the answers into goals, and counts them.

Claude listens and proposes; the user approves every goal; code does all the counting.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    CheckIn,
    Expense,
    SmallThing,
    SmallThingLog,
    User,
    WorkoutLog,
    YearGoal,
    YearGoalLog,
    YearTalk,
)
from app.services import agent, crew, money, pace, prompts, small_things
from app.services import year_questions as q

logger = logging.getLogger(__name__)

MAX_GOALS = 6
MAX_AREAS = 3
MEASURES = ("count", "money", "workouts", "no_spend", "thing")
ALLOWED = {
    "money": ("money", "no_spend", "count"),
    "body": ("workouts", "count"),
    "mind": ("thing", "count"),
    "love": ("thing", "count"),
    "work": ("count",),
    "home": ("count",),
}
MAX_TARGET = {"money": 500_000, "count": 1000, "workouts": 400, "no_spend": 300, "thing": 365}


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


def the_year(today: date) -> int:
    """In December it's the year ahead."""
    return today.year + 1 if today.month == 12 else today.year


def tab_is_open(today: date) -> bool:
    """The tab is there while the year is new: from December 26 to the end of January."""
    return (today.month == 12 and today.day >= 26) or today.month == 1


# The conversation


def talk(db: DbSession, user: User, year: int) -> dict[str, Any]:
    row = db.scalar(select(YearTalk).where(YearTalk.user_id == user.id, YearTalk.year == year))
    return dict(row.state) if row else {}


def save_talk(db: DbSession, user: User, year: int, state: dict[str, Any]) -> None:
    row = db.scalar(select(YearTalk).where(YearTalk.user_id == user.id, YearTalk.year == year))
    if row is None:
        row = YearTalk(user_id=user.id, year=year)
        db.add(row)
    row.state = state
    db.commit()


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


STRING = {"type": "string"}


def _short(value: object, limit: int) -> str:
    text = " ".join(str(value or "").split()).strip('"“”')
    return text if len(text) <= limit else ""


def hear(db: DbSession, user: User, dream: str) -> list[str]:
    """Which parts of life someone's own picture of their year is about."""
    keys = [a.key for a in q.AREAS]
    data = agent.ask_json(
        db,
        user,
        "year",
        system=prompts.YEAR_HEAR,
        content=dream,
        max_tokens=1000,
        schema=_object(areas={"type": "array", "items": {"type": "string", "enum": keys}}),
    )
    if data and isinstance(data.get("areas"), list):
        heard = [k for k in dict.fromkeys(data["areas"]) if k in q.BY_KEY]
        if heard:
            return heard[:MAX_AREAS]
    return [a.key for a in q.AREAS if re.search(a.words, dream, re.I)][:MAX_AREAS]


@dataclass(frozen=True)
class Heard:
    react: str
    follow: str | None = None
    options: tuple[str, ...] = ()


def react(db: DbSession, user: User, area: str, question: str, text: str) -> Heard:
    """Claude's reply to an answer in their own words, with a follow-up made for it."""
    if area not in q.BY_KEY:
        raise Invalid("Pick one of the areas.")
    first = question == "main"
    asked = q.BY_KEY[area].question if first else "What gets in the way, or helps"
    data = agent.ask_json(
        db,
        user,
        "year",
        system=prompts.YEAR_REACT,
        content=f"Area: {area}\nVie asked: {asked}\nThey said: {text}\n"
        f"Follow-up wanted: {'yes' if first else 'no'}",
        max_tokens=1500,
        schema=_object(react=STRING, follow=STRING, options={"type": "array", "items": STRING}),
    )
    fallback = Heard("I’ll remember you said that.")
    if not data:
        return fallback
    said = _short(data.get("react"), 90) or fallback.react
    options = tuple(o for o in (_short(x, 40) for x in data.get("options") or []) if o)[:4]
    follow = _short(data.get("follow"), 110)
    if not first or not follow or len(options) < 2:
        return Heard(said)
    return Heard(said, follow, options)


# Turning answers into goals


@dataclass(frozen=True)
class Answer:
    area: str
    main: str
    follow: str | None


@dataclass(frozen=True)
class Draft:
    area: str
    title: str  # with {n} where the number goes
    measure: str
    target: int  # shekels when measure is "money"
    step: int
    how: str
    said: str
    small_thing: str


def _said(a: Answer) -> str:
    return f"“{a.main}” and “{a.follow}”" if a.follow else f"“{a.main}”"


def _ready_made(a: Answer) -> Draft | None:
    """A tapped answer already knows what goal it is."""
    area = q.BY_KEY[a.area]
    option = next((o for o in area.options if o.text == a.main), None)
    if option is None:
        return None
    how = next((h for text, h in area.follow_options if text == a.follow), None)
    if a.follow and how is None:
        return None  # they said it their way: let Claude find the how
    return Draft(
        a.area, option.title, option.measure, option.target, option.step,
        how or "We find the how together", _said(a), option.small_thing,
    )  # fmt: skip


def _own_words(a: Answer) -> Draft:
    """Without Claude, their words are the goal, once a week."""
    option = next((o for o in q.BY_KEY[a.area].options if o.text == a.main), None)
    if option:
        return Draft(
            a.area, option.title, option.measure, option.target, option.step,
            "We plan around that, week by week", _said(a), option.small_thing,
        )  # fmt: skip
    title = a.main[:1].upper() + a.main[1:60].rstrip(". ")
    return Draft(a.area, title, "count", 52, 4, "Once a week, we do something for it", _said(a), "")


def _valid(raw: object, a: Answer) -> Draft | None:
    if not isinstance(raw, dict):
        return None
    measure = str(raw.get("measure"))
    title, how = _short(raw.get("title"), 60), _short(raw.get("how"), 90)
    try:
        target = int(raw.get("target", 0))
    except (TypeError, ValueError):
        return None
    if measure not in ALLOWED[a.area] or not title or not how or title.count("{n}") != 1:
        return None
    if not 1 <= target <= MAX_TARGET[measure]:
        return None
    thing = _short(raw.get("small_thing"), 40)
    if measure == "thing" and not thing:
        return None
    step = max(1, round(target / 12)) if measure != "money" else max(50, round(target / 1200) * 100)
    return Draft(a.area, title, measure, target, step, how, _said(a), thing)


def build(
    db: DbSession, user: User, dream: str, answers: list[Answer], room: int | None
) -> list[Draft]:
    """One proposed goal per area. Claude is asked only about answers in their own words."""
    answers = [a for a in answers if a.area in q.BY_KEY and a.main][:MAX_AREAS]
    drafts: dict[str, Draft] = {}
    open_ones: list[Answer] = []
    for a in answers:
        ready = _ready_made(a)
        if ready:
            drafts[a.area] = ready
        else:
            open_ones.append(a)
    if open_ones:
        listed = "\n".join(
            f"- {a.area}: {a.main}" + (f" / follow-up: {a.follow}" if a.follow else "")
            + f" (measures allowed: {', '.join(ALLOWED[a.area])})"
            for a in open_ones
        )  # fmt: skip
        space = q.ROOM[room][0] if room is not None else "Some"
        data = agent.ask_json(
            db,
            user,
            "year",
            system=prompts.YEAR_GOALS,
            content=f"Their year, in their words: {dream or '(skipped)'}\n"
            f"Room in their life right now: {space}\nMake one goal for each of these:\n{listed}",
            max_tokens=3000,
            schema=_object(
                goals={
                    "type": "array",
                    "items": _object(
                        area={"type": "string", "enum": [a.area for a in open_ones]},
                        title=STRING,
                        measure={"type": "string", "enum": list(MEASURES)},
                        target={"type": "integer"},
                        how=STRING,
                        small_thing=STRING,
                    ),
                }
            ),
        )
        raw = data.get("goals") if data else None
        made = {g.get("area"): g for g in raw if isinstance(g, dict)} if raw else {}
        for a in open_ones:
            drafts[a.area] = _valid(made.get(a.area), a) or _own_words(a)
    return [drafts[a.area] for a in answers]


# Goals


def goals(db: DbSession, user: User, year: int) -> list[YearGoal]:
    return list(
        db.scalars(
            select(YearGoal)
            .where(YearGoal.user_id == user.id, YearGoal.year == year)
            .order_by(YearGoal.sort_order, YearGoal.id)
        )
    )


def get(db: DbSession, user: User, goal_id: int) -> YearGoal:
    row = db.scalar(select(YearGoal).where(YearGoal.id == goal_id, YearGoal.user_id == user.id))
    if row is None:
        raise NotFound("That goal isn't in your year.")
    return row


def approve(
    db: DbSession, user: User, year: int, drafts: list[Draft], room: int | None
) -> list[YearGoal]:
    """Save what the user said yes to. With very little room, only the first starts in January."""
    if not drafts:
        raise Invalid("Keep at least one goal.")
    existing = goals(db, user, year)
    if len(existing) + len(drafts) > MAX_GOALS:
        raise Invalid(f"{MAX_GOALS} goals is plenty for one year. Let one go first.")
    today = money.local_today(user)
    for i, d in enumerate(drafts):
        if d.area not in ALLOWED or d.measure not in ALLOWED[d.area]:
            raise Invalid("That goal can't be counted that way.")
        if not 1 <= d.target <= MAX_TARGET[d.measure]:
            raise Invalid("Pick a number that fits in a year.")
        starts = date(year, 2, 1) if room == 0 and i else date(year, 1, 1)
        thing_id = None
        if d.measure == "thing":
            try:
                thing_id = small_things.add(db, user, d.area, d.small_thing or d.title).id
            except small_things.Invalid as exc:
                raise Invalid(str(exc)) from exc
        shown = f"₪{d.target:,}" if d.measure == "money" else f"{d.target:,}"
        db.add(
            YearGoal(
                user_id=user.id,
                year=year,
                area=d.area,
                title=d.title.replace("{n}", shown)[:80],
                measure=d.measure,
                target=d.target * 100 if d.measure == "money" else d.target,
                how=d.how[:120],
                said=d.said[:300],
                starts_on=max(starts, today),
                thing_id=thing_id,
                sort_order=len(existing) + i,
            )
        )
    db.commit()
    logger.info("User %s started %s goals for %s", user.id, len(drafts), year)
    return goals(db, user, year)


def add_progress(db: DbSession, user: User, goal_id: int, amount: int) -> YearGoal:
    row = get(db, user, goal_id)
    if row.measure not in ("count", "money"):
        raise Invalid("Vie counts this one for you.")
    if amount == 0 or abs(amount) > MAX_TARGET["money"] * 100:
        raise Invalid("Enter an amount, like 100.")
    if _logged(db, row) + amount < 0:
        raise Invalid("That's more than you've put in.")
    db.add(
        YearGoalLog(user_id=user.id, goal_id=row.id, date=money.local_today(user), amount=amount)
    )
    db.commit()
    return row


def remove(db: DbSession, user: User, goal_id: int) -> None:
    db.delete(get(db, user, goal_id))
    db.commit()


# Counting


def _logged(db: DbSession, goal: YearGoal) -> int:
    return (
        db.scalar(select(func.sum(YearGoalLog.amount)).where(YearGoalLog.goal_id == goal.id)) or 0
    )


def progress(db: DbSession, user: User, goal: YearGoal, today: date) -> int:
    first, last = date(goal.year, 1, 1), min(today, date(goal.year, 12, 31))
    if goal.measure in ("count", "money"):
        return _logged(db, goal)
    if last < first:
        return 0
    if goal.measure == "workouts":
        return (
            db.scalar(
                select(func.count())
                .select_from(WorkoutLog)
                .where(WorkoutLog.user_id == user.id, WorkoutLog.date.between(first, last))
            )
            or 0
        )
    if goal.measure == "thing":
        return (
            db.scalar(
                select(func.count())
                .select_from(SmallThingLog)
                .where(
                    SmallThingLog.user_id == user.id,
                    SmallThingLog.thing_id == goal.thing_id,
                    SmallThingLog.date.between(first, last),
                )
            )
            or 0
        )
    # No-spend days: finished days since the goal began, without a single expense.
    begin, end = max(first, goal.starts_on), min(today, date(goal.year + 1, 1, 1))
    days = max(0, (end - begin).days)
    return days - sum(1 for d in _spent_by_day(db, user, begin, end - timedelta(days=1)))


@dataclass(frozen=True)
class GoalView:
    goal: YearGoal
    done: int
    percent: int
    level: int  # the friend's face, 0-4, as in crew.py
    note: str


def _rate(target: int, left_days: int, measure: str) -> str:
    """'About 3 a week', for what's still to do."""
    weeks = max(1.0, left_days / 7)
    if measure == "money":
        month = max(1000, round(target / max(1.0, left_days / 30.4) / 1000) * 1000)
        return f"About ₪{month // 100:,} a month"
    per_week = target / weeks
    if per_week >= 0.9:
        n = round(per_week)
        return "About once a week" if n == 1 else f"About {n} a week"
    n = round(per_week * 4.35)
    return f"About {n} a month" if n > 1 else "About one a month"


def view(db: DbSession, user: User, goal: YearGoal, today: date) -> GoalView:
    done = max(0, progress(db, user, goal, today))
    end = date(goal.year, 12, 31)
    percent = min(100, done * 100 // goal.target)
    if done >= goal.target:
        return GoalView(goal, done, 100, 4, "Done. Look at us.")
    left = (end - max(today, goal.starts_on)).days + 1
    rate = _rate(goal.target - done, max(1, left), goal.measure)
    if today <= goal.starts_on or today < date(goal.year, 1, 1):
        when = f"{goal.starts_on.strftime('%B')} {goal.starts_on.day}"
        return GoalView(goal, done, percent, 3, f"{rate}, from {when}")
    span = (end - goal.starts_on).days + 1
    gone = (today - goal.starts_on).days / span
    if gone < 0.04 and done * 100 < goal.target * 4:  # the first two weeks: nobody is behind
        return GoalView(goal, done, percent, 3, rate)
    ratio = (done / goal.target) / gone
    if ratio >= 1.25:
        return GoalView(goal, done, percent, 4, "Ahead of the year. Lovely.")
    if ratio >= 0.86:
        return GoalView(goal, done, percent, 3, "Right on track")
    face = crew.level(done / goal.target, gone, 0)
    return GoalView(goal, done, percent, face, f"{rate} catches us up")


def _spent_by_day(db: DbSession, user: User, first: date, last: date) -> dict[date, int]:
    if last < first:
        return {}
    start, end = money.day_window(user, first).start, money.day_window(user, last).end
    day = func.date(func.timezone(user.timezone, Expense.occurred_at))
    rows = db.execute(
        select(day, func.sum(Expense.amount))
        .where(Expense.user_id == user.id, Expense.occurred_at >= start, Expense.occurred_at < end)
        .group_by(day)
    )
    return {d: total for d, total in rows}


def days(db: DbSession, user: User, year: int, today: date) -> list[str | None]:
    """One entry per day lived: the area that went best, or None for a day with nothing in it."""
    first, last = date(year, 1, 1), min(today, date(year, 12, 31))
    if last < first:
        return []
    moved = set(
        db.scalars(
            select(WorkoutLog.date).where(
                WorkoutLog.user_id == user.id, WorkoutLog.date.between(first, last)
            )
        )
    )
    # Things taken off the list since still count for the days they were done.
    areas = dict(
        db.execute(
            select(SmallThing.id, SmallThing.area).where(SmallThing.user_id == user.id)
        ).all()
    )
    listed = [t.area for t in small_things.things(db, user)]
    totals = {a: max(1, listed.count(a)) for a in small_things.AREAS}
    small: dict[tuple[date, str], int] = {}
    for thing_id, day in db.execute(
        select(SmallThingLog.thing_id, SmallThingLog.date).where(
            SmallThingLog.user_id == user.id, SmallThingLog.date.between(first, last)
        )
    ):
        if thing_id in areas:
            key = (day, areas[thing_id])
            small[key] = small.get(key, 0) + 1
    spent = _spent_by_day(db, user, first, last)
    budget = pace.compute(db, user, today).week_budget // 7
    checked = set(
        db.scalars(select(CheckIn.date).where(CheckIn.user_id == user.id, CheckIn.date >= first))
    )
    best: list[str | None] = []
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        scores = {
            "love": min(1, small.get((day, "love"), 0) / totals["love"]),
            "body": 0.9 if day in moved else 0.0,
            "mind": min(1, small.get((day, "mind"), 0) / totals["mind"]),
            "money": 0.4 if day in spent and 0 < spent[day] <= budget else 0.0,
        }
        top = max(scores, key=lambda a: scores[a])
        lived = "lived" if day in checked or day in spent else None
        best.append(top if scores[top] > 0 else lived)
    return best
