"""The evening summary: how the day went, told before bed and at the top of the good night screen.

Code gathers the day (money, workouts, small things, to-dos, calendar) and works out every number;
Claude says it once in a sentence or two (kept in `insights`, kind "day", until the facts change).
Nothing written in the good night check-in is used here: those words never leave Vie.
"""

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from app.models import Insight, NotificationType, Task, User, UserSettings
from app.services import (
    agent,
    body,
    calendar,
    check_ins,
    crew,
    money,
    notifications,
    pace,
    prompts,
    small_things,
    tasks,
    user_settings,
)
from app.services.money_format import format_shekels

logger = logging.getLogger(__name__)

KIND = "day"
DEFAULT_AT = time(21, 30)
EARLIEST, LATEST = time(check_ins.EVENING), time(23, 30)
BEFORE_BED = timedelta(hours=1)
BEFORE_QUIET = timedelta(minutes=15)  # it would be held once quiet hours start
WINDOW = timedelta(minutes=30)
NAMED = 3  # to-dos named one by one; the rest are counted


@dataclass(frozen=True)
class Row:
    area: str  # money, body, mind, love, todo
    level: int  # the friend's face, 0-4
    title: str
    note: str = ""


@dataclass(frozen=True)
class Day:
    date: date
    rows: list[Row]
    facts: list[str] = field(default_factory=list)  # everything Claude may use
    plain: list[str] = field(default_factory=list)  # what goes out when Claude can't word it


def _names(items: list[str]) -> str:
    shown, rest = items[:NAMED], len(items) - NAMED
    if rest > 0:
        return f"{', '.join(shown)} and {rest} more"
    return " and ".join([", ".join(shown[:-1]), shown[-1]] if len(shown) > 1 else shown)


def _money(db: DbSession, user: User, day: date, face: int) -> tuple[Row, list[str], list[str]]:
    now = pace.compute(db, user, day)
    spent = now.spent_today
    if not spent:
        # Nothing logged may also mean nothing was written down, so it isn't praised as saving.
        return Row("money", face, "No spending logged"), [], []
    s = format_shekels
    note = fact = ""
    if now.has_budgets:
        left = now.today_left
        note = f"{s(abs(left))} {'over' if left < 0 else 'under'} the day's line"
        fact = f" That's {note} ({s(now.daily_line)})."
    top = max(
        money.list_expenses(db, user, money.day_window(user, day)), key=lambda e: (e.amount, -e.id)
    )
    name = (top.clean_name or top.description).strip()
    facts = [f"Spent: {s(spent)}.{fact} The biggest: {name}, {s(top.amount)}."]
    plain = f"{s(spent)} spent today" + (f", {note}." if note else ".")
    return Row("money", face, f"{s(spent)} spent", note), facts, [plain]


def _moved(db: DbSession, user: User, day: date) -> tuple[Row, list[str], list[str]]:
    week = body.logs_between(db, user, body.monday_of(day), day)
    goal = body.weekly_goal(db, user)
    count = f"{len(week)} of {goal} this week" if goal else ""
    done = [w for w in week if w.date == day]
    if not done:
        # Nothing is ever missed: a day without a workout is a rest day.
        return Row("body", 3, "A rest day", count), [], []
    names = _names(
        [w.workout_type + (f", {w.duration_min} min" if w.duration_min else "") for w in done]
    )
    facts = [f"Moved: {names}." + (f" That makes {count}." if count else "")]
    return Row("body", 4, names, count), facts, [f"You moved: {names}."]


def _small(
    db: DbSession, user: User, day: date, area: str, face: int
) -> tuple[Row, list[str], list[str]] | None:
    things = small_things.things(db, user, area)
    if not things:
        return None
    ticked = small_things.done_on(db, user, day)
    done = [t.name for t in things if t.id in ticked]
    count = f"{len(done)} of {len(things)}"
    if not done:
        return Row(area, face, "Tomorrow's another go", count), [], []
    whose = "for the people they love" if area == "love" else "for their own head"
    names = _names(done)
    return (
        Row(area, face, names, count),
        [f"Small things done {whose}: {names}."],
        [f"{names}: done."],
    )


def _todos(db: DbSession, user: User, day: date) -> tuple[Row, list[str], list[str]] | None:
    window = money.day_window(user, day)
    finished = list(
        db.scalars(
            select(Task)
            .where(Task.user_id == user.id, Task.done_at >= window.start, Task.done_at < window.end)
            .order_by(Task.done_at)
        )
    )
    late = [
        t.text for t in tasks.timed_between(db, user, window.start, window.end) if not t.done_at
    ]
    if not finished and not late:
        return None
    facts, plain = [], []
    if finished:
        names = _names([t.text for t in finished])
        facts.append(f"To-dos finished: {names}.")
        plain.append(f"Finished: {names}.")
    if late:
        facts.append(f"Meant for today and still open: {_names(late)}.")
        plain.append(f"Still open: {_names(late)}.")
    title = f"{len(finished)} finished" if finished else "Still open"
    note = f"Still open: {_names(late)}" if finished and late else _names(
        [t.text for t in finished] or late
    )  # fmt: skip
    return Row("todo", 4 if finished and not late else 2, title, note), facts, plain


def gather(db: DbSession, user: User, day: date) -> Day:
    # The faces as they'd be at the end of that day, also when it's already past midnight.
    night = datetime.combine(day, time(22), ZoneInfo(user.timezone))
    faces = {f.area: f.level for f in crew.friends(db, user, night)}
    parts = [
        _money(db, user, day, faces["money"]),
        _moved(db, user, day),
        _small(db, user, day, "mind", faces["mind"]),
        _small(db, user, day, "love", faces["love"]),
        _todos(db, user, day),
    ]
    rows, facts, plain = [], [], []
    for part in parts:
        if part:
            rows.append(part[0])
            facts += part[1]
            plain += part[2]
    events = [e.title for e in calendar.safe_events_on(db, user, day) or [] if e.start]
    if events:
        facts.append(f"On their calendar today: {_names(events)}.")
        plain.append(f"Your day had {_names(events)}.")
    return Day(day, rows, facts, plain)


def facts_text(d: Day) -> str:
    return "\n".join([f"The day: {d.date:%A, %B %-d}.", *d.facts])


def words(db: DbSession, user: User, d: Day) -> str:
    """Claude's words for this day, asked for once. The plain facts if Claude can't."""
    if not d.facts:
        return "A quiet day in here. That's allowed."
    tone = user_settings.get_for_user(db, user).reminder_tone.value
    facts = facts_text(d)
    key = hashlib.sha256(f"{tone}\n{facts}".encode()).hexdigest()
    period = d.date.isoformat()
    row = db.scalar(
        select(Insight).where(
            Insight.user_id == user.id, Insight.kind == KIND, Insight.period == period
        )
    )
    if row is not None and row.key == key:
        return row.text
    text = agent.ask(
        db,
        user,
        "day",
        system=prompts.DAY.format(tone=prompts.REMINDER_TONES[tone]),
        content=facts,
        max_tokens=1500,
    )
    if not text:
        return " ".join(d.plain[:2])
    text = " ".join(text.split())
    # The notification and the screen can both ask at once, so the second one updates the first.
    new = {"text": text, "key": key}
    db.execute(
        insert(Insight)
        .values(user_id=user.id, kind=KIND, period=period, data={}, **new)
        .on_conflict_do_update(index_elements=["user_id", "kind", "period"], set_=new)
    )
    db.commit()
    return text


def send_at(settings: UserSettings) -> time:
    """An hour before bed, before quiet hours start, and always in the evening."""
    any_day = date(2000, 1, 1)

    def earlier(t: time, by: timedelta) -> time:
        # Midnight and after count as the end of the evening.
        at = (datetime.combine(any_day, t) - by).time()
        return LATEST if at < time(check_ins.NIGHT_ENDS) else at

    at = earlier(settings.sleep_time, BEFORE_BED) if settings.sleep_time else DEFAULT_AT
    if settings.quiet_hours_start:
        at = min(at, earlier(settings.quiet_hours_start, BEFORE_QUIET))
    return max(EARLIEST, min(at, LATEST))


def send_due(db: DbSession, user: User, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(user.timezone))
    starts = datetime.combine(local.date(), send_at(user_settings.get_for_user(db, user)))
    if not starts <= local.replace(tzinfo=None) < starts + WINDOW:
        return False
    day = local.date()
    key = f"{KIND}:{day.isoformat()}"
    if notifications.exists(db, user, key) or check_ins.on(db, user, day):
        return False  # already told, or they've said good night
    recap = gather(db, user, day)
    if not recap.facts:
        return False  # nothing of theirs to talk about
    created = notifications.create(
        db,
        user,
        NotificationType.day_recap,
        title=f"Your {day:%A}",
        body=words(db, user, recap),
        dedupe_key=key,
        deep_link="/goodnight",
        scheduled_for=now,
    )
    if created is None:
        return False
    notifications.deliver(db, user, created, now)
    logger.info("Sent the evening summary to user %s", user.id)
    return True


def run(db: DbSession, now: datetime | None = None) -> int:
    """Every 5 minutes."""
    now = now or datetime.now(UTC)
    users = db.scalars(
        select(User)
        .join(UserSettings, UserSettings.user_id == User.id)
        .where(User.gets_jobs(), UserSettings.smart_day_recap.is_(True))
    ).all()
    sent = 0
    for user in users:
        try:
            sent += send_due(db, user, now)
        except Exception:
            logger.exception("Evening summary failed for user %s", user.id)
            db.rollback()
    return sent
