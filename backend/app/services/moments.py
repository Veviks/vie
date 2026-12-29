"""What's really going on in someone's day, for the reminders to talk about.

Code finds the moments (an event tonight, a task that's been waiting, a call that hasn't
happened, what's left to spend) and words each one plainly. Claude may only reword one of them.
So a reminder is always about something real, and never something anyone else could get.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.models import SmallThing, SmallThingLog, User, WishItem
from app.services import body, calendar, manifesto, money, pace, pauses, small_things, tasks, year
from app.services.money_format import format_shekels

NOON, EVENING = time(12), time(18)
SOON = timedelta(hours=6)  # an event further away than this isn't on their mind yet
WAITING_DAYS = 2  # a task this old has been "waiting"


@dataclass(frozen=True)
class Moment:
    topic: str  # "task:12": stored with the reminder, so the next one is about something else
    weight: int  # how much it matters right now; the highest goes first
    title: str  # what goes out when Claude can't word it
    body: str
    facts: str  # everything Claude may use, already computed
    link: str


def clock(t: datetime | time) -> str:
    return t.strftime("%-I:%M %p").replace(":00 ", " ")


def ago(then: date, today: date) -> str:
    days = (today - then).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    return then.strftime("%A") if days < 7 else f"{days} days ago"


def _events(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    events = calendar.safe_events_on(db, user, local.date()) or []
    ahead = [e for e in events if e.start and e.start > local and not e.is_workout]
    if not ahead or ahead[0].start is None or ahead[0].start - local > SOON:
        return
    first, starts = ahead[0], ahead[0].start
    before = [e for e in events if e.start and e.end and e.start <= local < e.end]
    then = f"After that, {ahead[1].title} at {clock(ahead[1].start)}." if (
        len(ahead) > 1 and ahead[1].start
    ) else "It's the last thing on your calendar today."  # fmt: skip
    free = (
        "" if before else f" Until then nothing is booked, so the time to {clock(starts)} is free."
    )
    yield Moment(
        f"event:{first.id}"[:80], 80, f"{first.title} at {clock(starts)}", then,
        f"Next on their calendar: {first.title} at {clock(starts)}. {then}{free}", "/calendar",
    )  # fmt: skip


def _tasks(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    tz, today = ZoneInfo(user.timezone), local.date()
    waiting = [t for t in tasks.visible(db, user) if t.done_at is None]
    for task in waiting:  # timed ones have their own reminder; these are only worth a heads-up
        if task.due_at is None:
            continue
        due = task.due_at.astimezone(tz)
        if local < due and due.date() == today and due - local > timedelta(hours=1):
            yield Moment(
                f"task:{task.id}", 60, f"{task.text} at {clock(due)}",
                "It's on your list for today. I'll tell you when it's time.",
                f"A to-do with a time today: {task.text} at {clock(due)}.", "/",
            )  # fmt: skip
            break
    untimed = [t for t in waiting if t.due_at is None]
    for n, task in enumerate(untimed[:3]):  # oldest first
        since = task.created_at.astimezone(tz).date()
        days = (today - since).days
        if days == 0:
            when, weight = "You added it today.", 40
        elif days < WAITING_DAYS:
            when, weight = f"You wrote it down {ago(since, today)}.", 66
        else:
            when, weight = f"It's been on your list since {_since(since, today)}.", 70
        if local.time() >= time(21):
            weight -= 30  # too late in the day for errands
        yield Moment(
            f"task:{task.id}", weight - n * 6, task.text, when,
            f"An open to-do: {task.text}. {when} Open to-dos in all: {len(untimed)}.", "/",
        )  # fmt: skip


def _since(then: date, today: date) -> str:
    return then.strftime("%A") if (today - then).days < 7 else f"{then.strftime('%B')} {then.day}"


def _small(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    today = local.date()
    done = small_things.done_on(db, user, today)
    last: dict[int, date] = {
        row.thing_id: row.day
        for row in db.execute(
            select(SmallThingLog.thing_id, func.max(SmallThingLog.date).label("day"))
            .join(SmallThing, SmallThing.id == SmallThingLog.thing_id)
            .where(SmallThingLog.user_id == user.id, SmallThing.archived.is_(False))
            .group_by(SmallThingLog.thing_id)
        )
    }
    for thing in small_things.things(db, user):
        if thing.id in done:
            continue
        seen = last.get(thing.id)
        gap = (today - seen).days if seen else 0
        line = f"Last time was {ago(seen, today)}." if seen else "Today would be the first time."
        love = thing.area == "love"
        weight = (68 if love else 58) + min(gap, 6) * 3 - (0 if local.time() >= NOON else 20)
        yield Moment(
            f"thing:{thing.id}", weight, thing.name, line,
            f"A small thing for {'the people they love' if love else 'their own head'}, meant for "
            f"most days: {thing.name}. Not done today. {line}", "/",
        )  # fmt: skip


def _body(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    today = local.date()
    monday = body.monday_of(today)
    week = body.logs_between(db, user, monday, today)
    goal = body.weekly_goal(db, user)
    count = f"{len(week)} of {goal} this week" if goal else ""
    done = [w for w in week if w.date == today]
    if done:
        names = ", ".join(w.workout_type for w in done)
        yield Moment(
            f"moved:{today.isoformat()}", 52 if local.time() >= EVENING else 34,
            f"{names}, done", f"That's {count}." if goal else "Logged for today.",
            f"They did {names} today. {f'Workouts: {count}.' if goal else ''}", "/body",
        )  # fmt: skip
        return
    plan = body.plan_for(db, user, today)
    if plan.item is None or plan.status != "planned":
        return
    starts = body.starts_at(user, plan)
    if starts and starts <= local:
        return
    name, when = plan.item.workout_type, f" at {clock(starts)}" if starts else " today"
    month = body.logs_between(db, user, today - timedelta(days=30), today - timedelta(days=1))
    before = [
        w for w in month
        if w.workout_type.lower() == name.lower()
    ]  # fmt: skip
    last = max((w.date for w in before), default=None)
    parts = [
        f"Last time was {ago(last, today)}." if last else "",
        f"You're at {count}." if goal else "",
    ]
    said = " ".join(p for p in parts if p) or "Only if you feel like it."
    yield Moment(
        f"workout:{today.isoformat()}", 64, f"{name}{when}", said,
        f"Their usual workout today, if they feel like it: {name}{when}. {said}", "/body",
    )  # fmt: skip


def _money(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    today = local.date()
    now = pace.compute(db, user, today)
    late = local.time() >= EVENING
    if not now.has_budgets:
        if now.spent_today and late:
            spent = format_shekels(now.spent_today)
            yield Moment(
                "money", 36, f"{spent} so far today", "Anything missing? Tell me and I'll add it.",
                f"Spent today: {spent}. No budgets set.", "/money",
            )  # fmt: skip
        return
    spent, left = format_shekels(now.spent_today), format_shekels(abs(now.today_left))
    if now.spent_today == 0:
        if late:
            yield Moment(
                "money", 56, "Nothing spent today", f"All {left} of today is still here.",
                f"Nothing spent today. Their daily line was {left}.", "/money",
            )  # fmt: skip
    elif now.today_left < 0:
        yield Moment(
            "money", 62, f"{spent} today", f"That's {left} over what today had. Enough for now.",
            f"Spent today: {spent}, which is {left} over the daily line.", "/money",
        )  # fmt: skip
    else:
        yield Moment(
            "money", 48, f"{left} left today", f"You've used {spent} so far.",
            f"Spent today: {spent}. Left of today's line: {left}.", "/money",
        )  # fmt: skip


def _wants(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    for p in [v.pause for v in pauses.waiting(db, user)[:1]]:
        price = format_shekels(p.price)
        yield Moment(
            f"pause:{p.id}", 54 if local.time() >= EVENING else 30, f"{p.name}, still waiting",
            f"{price} you haven't spent yet. No need to decide yet.",
            f"They're sitting on a purchase before deciding: {p.name}, {price}.", f"/sit/{p.id}",
        )  # fmt: skip
    # Without wishes.wishes(): this only needs what's been put aside.
    saving = db.scalars(
        select(WishItem).where(
            WishItem.user_id == user.id, WishItem.bought_at.is_(None), WishItem.saved > 0
        )
    ).all()
    if saving:
        w = max(saving, key=lambda i: i.saved / max(1, i.price))
        aside, left = format_shekels(w.saved), format_shekels(max(0, w.price - w.saved))
        yield Moment(
            f"wish:{w.id}", 44, f"{left} to go for {w.name}" if w.saved < w.price else w.name,
            f"{aside} is already put aside.",
            f"They're saving for {w.name}: {aside} put aside, {left} to go.", "/money",
        )  # fmt: skip


def _year(db: DbSession, user: User, local: datetime) -> Iterator[Moment]:
    today = local.date()
    if year.the_year(today) != today.year:
        return
    views = [year.view(db, user, g, today) for g in year.goals(db, user, today.year)]
    for v in sorted((v for v in views if v.percent < 100), key=lambda v: v.level)[:1]:
        amount = format_shekels if v.goal.measure == "money" else str
        so_far = f"{amount(v.done)} of {amount(v.goal.target)}"
        yield Moment(
            f"goal:{v.goal.id}", 50 if local.weekday() in (0, 6) else 38, v.goal.title,
            f"{so_far} so far. {v.note.rstrip('.')}.",
            f"One of their goals for {today.year}: {v.goal.title}. {so_far} so far. {v.note}.",
            "/year",
        )  # fmt: skip


def now_for(db: DbSession, user: User, now: datetime | None = None) -> list[Moment]:
    """Every moment worth mentioning right now, the most pressing first."""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(user.timezone))
    found = [
        m for source in (_events, _tasks, _small, _body, _money, _wants, _year)
        for m in source(db, user, local)
    ]  # fmt: skip
    return sorted(found, key=lambda m: -m.weight)


def own_words(db: DbSession, user: User, turn: int) -> Moment | None:
    """A sentence from their manifesto, as they wrote it: for days when nothing else is going on."""
    current = manifesto.current(db, user)
    lines = manifesto.sentences(current.text) if current else []
    if not current or not lines:
        return None
    line = lines[turn % len(lines)]
    written = money.local_today(user, current.updated_at)
    return Moment(
        f"words:{turn % len(lines)}", 0, "You wrote this", line,
        f"A sentence from their manifesto, written {written.strftime('%B')} {written.day}: {line}",
        "/manifesto",
    )  # fmt: skip
