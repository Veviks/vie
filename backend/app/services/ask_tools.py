"""Read-only tools Claude uses to answer questions on WhatsApp.

Code computes, Claude writes: every tool wraps an existing service and returns its numbers
already worked out and formatted (₪1,200), so Claude never adds anything up. Every tool is bound
to one user (see `runner`): the user comes from the linked number, never from Claude's input.
"""

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Category, User
from app.services import (
    body,
    calendar,
    food,
    history,
    manifesto,
    money,
    month_review,
    pace,
    pillars,
    tasks,
    user_settings,
    wishes,
)
from app.services.money_format import format_shekels as shekels

MAX_DAYS = 400  # the longest range one lookup covers
MAX_EXPENSES = 60  # listed one by one; the count and total always cover all of them

_DATE = {"type": "string", "description": "A date, YYYY-MM-DD, in the user's timezone."}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "money_summary",
        "description": (
            "Spending against budgets. today/week/month: this budget month's pace, the daily "
            "line (what's left per day), each category's spent, budget and projection, and the "
            "usual (the average of past months by the same day). last_month: the month that "
            "ended, by category, against its budget and the month before it, with its review. "
            "Pass category to focus on one category."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["today", "week", "month", "last_month"]},
                "category": {"type": "string", "description": "A category name, optional."},
            },
            "required": ["period"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_expenses",
        "description": (
            "Expenses logged between two dates (inclusive), newest first, with their count and "
            "total. Optional search text (matches the expense name) and category name."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "from": _DATE,
                "to": _DATE,
                "search": {"type": "string"},
                "category": {"type": "string"},
            },
            "required": ["from", "to"],
            "additionalProperties": False,
        },
    },
    {
        "name": "workouts",
        "description": (
            "Workouts logged between two dates (inclusive), and this week's progress toward "
            "the weekly goal. Workouts are flexible: nothing is ever missed or skipped."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"from": _DATE, "to": _DATE},
            "required": ["from", "to"],
            "additionalProperties": False,
        },
    },
    {
        "name": "meals",
        "description": (
            "Meals logged on one day: what, when, and how they felt after. Calorie and plate "
            "numbers are included only if the user tracks calories."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"date": _DATE},
            "required": ["date"],
            "additionalProperties": False,
        },
    },
    {
        "name": "calendar",
        "description": "Events on one day from the user's Google Calendar.",
        "input_schema": {
            "type": "object",
            "properties": {"date": _DATE},
            "required": ["date"],
            "additionalProperties": False,
        },
    },
    {
        "name": "tasks",
        "description": (
            "Open tasks on the user's to-do lists, plus the ones finished today. Pass list to "
            "see one list by name."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"list": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "wishes",
        "description": (
            "The wish list: each thing, its price, how much is put aside, what's left, and the "
            "price in days of the daily line."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "pillars_today",
        "description": "Today's pillars from the user's manifesto, and today's manifesto line.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class Invalid(ValueError):
    """A bad argument. The message goes back to Claude so it can try again."""


def _day(value: Any, what: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise Invalid(f"{what} must be a date like 2026-11-22.") from None


def _range(args: dict[str, Any]) -> tuple[date, date]:
    start, end = _day(args.get("from"), "from"), _day(args.get("to"), "to")
    if end < start:
        start, end = end, start
    if (end - start).days > MAX_DAYS:
        raise Invalid(f"Ask for at most {MAX_DAYS} days at a time.")
    return start, end


def _category(db: DbSession, user: User, name: str | None) -> Category | None:
    if not name or not name.strip():
        return None
    rows = db.scalars(select(Category).where(Category.user_id == user.id)).all()
    wanted = name.strip().casefold()
    match = next((c for c in rows if c.name.casefold() == wanted), None)
    match = match or next((c for c in rows if wanted in c.name.casefold()), None)
    if match is None:
        names = ", ".join(c.name for c in rows if not c.archived)
        raise Invalid(f"There's no category called {name!r}. The categories are: {names}.")
    return match


def _clock(dt: datetime | None, user: User) -> str | None:
    return dt.astimezone(ZoneInfo(user.timezone)).strftime("%H:%M") if dt else None


def _local(dt: datetime | None, user: User) -> str | None:
    return dt.astimezone(ZoneInfo(user.timezone)).strftime("%Y-%m-%d %H:%M") if dt else None


# The tools


def money_summary(db: DbSession, user: User, period: str, category: str | None = None) -> dict:
    only = _category(db, user, category)
    if period == "last_month":
        return _last_month(db, user, only)
    if period not in ("today", "week", "month"):
        raise Invalid("period is one of today, week, month, last_month.")

    p = pace.compute(db, user)
    usual = month_review.compare(db, user, p.today)
    usual_by_id = {c.id: c.usual for c in usual.categories}
    out: dict[str, Any] = {
        "today": p.today.isoformat(),
        "budget_month": f"{p.cycle.start.isoformat()} to {p.cycle.last_day.isoformat()}",
        "day_of_month": p.day,
        "days_left_including_today": p.days_left,
        "spent_today": shekels(p.spent_today),
        "spent_this_week": shekels(p.spent_week),
        "spent_this_month": shekels(p.spent_month),
    }
    if p.has_budgets:
        out |= {
            "month_budget": shekels(p.total_budget),
            "left_this_month": shekels(p.left),
            "over_budget": p.left < 0,
            "daily_line": shekels(p.daily_line),
            "left_today_under_the_daily_line": shekels(p.today_left),
            "week_budget": shekels(p.week_budget),
        }
    if usual.usual is not None:
        out["usual_by_this_day"] = shekels(usual.usual)
        out["usual_is_average_of_months"] = usual.months
    if p.uncategorized:
        out["not_sorted_this_month"] = shekels(p.uncategorized)

    rows = []
    for c in p.ordered():
        if only and c.id != only.id:
            continue
        row: dict[str, Any] = {"category": c.name, "spent_this_month": shekels(c.spent)}
        if c.budget:
            row |= {
                "budget": shekels(c.budget),
                "left": shekels(c.budget - c.spent),
                "month_ends_at_this_pace": shekels(c.projection),
                "ahead_of_pace": c.is_ahead(p.day),
            }
        if usual_by_id.get(c.id) is not None:
            row["usual_by_this_day"] = shekels(usual_by_id[c.id] or 0)
        rows.append(row)
    out["categories"] = rows
    if period == "today":
        day = money.day_window(user, p.today)
        out["today_expenses"] = [_expense(e, user) for e in money.list_expenses(db, user, day)]
    return out


def _last_month(db: DbSession, user: User, only: Category | None) -> dict:
    months = history.months(db, user, 2)
    if len(months) < 2:
        return {"last_month": None, "note": "Vie has no spending from last month."}
    m = months[1]
    out: dict[str, Any] = {
        "month": f"{m.cycle.start.isoformat()} to {m.cycle.last_day.isoformat()}",
        "spent": shekels(m.total),
    }
    if m.change is not None:
        out["versus_the_month_before"] = _change(m.change)
    kept = month_review.review(db, user, m.cycle.start, write=False)
    if kept:
        if kept.budget:
            out |= {"budget": shekels(kept.budget), "left": shekels(kept.budget - kept.spent)}
        if kept.text:
            out["review"] = kept.text
    out["categories"] = [
        {"category": c.name, "spent": shekels(c.spent)}
        | ({"versus_the_month_before": _change(c.change)} if c.change is not None else {})
        for c in m.categories
        if not only or c.name == only.name
    ]
    return out


def _change(amount: int) -> str:
    if amount == 0:
        return "the same"
    return f"{shekels(abs(amount))} {'more' if amount > 0 else 'less'}"


def _expense(e: Any, user: User) -> dict:
    local = e.occurred_at.astimezone(ZoneInfo(user.timezone))
    row = {
        "date": local.date().isoformat(),
        "time": local.strftime("%H:%M"),
        "name": e.clean_name or e.description,
        "amount": shekels(e.amount),
        "category": e.category.name if e.category else "Not sorted",
    }
    if e.needs_review:
        row["category_unsure"] = True
    return row


def list_expenses(
    db: DbSession,
    user: User,
    start: date,
    end: date,
    search: str | None = None,
    category: str | None = None,
) -> dict:
    only = _category(db, user, category)
    window = money._local_window(user, start, end + timedelta(days=1))
    rows = money.list_expenses(
        db, user, window, search=search, category_id=only.id if only else None
    )
    out: dict[str, Any] = {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "count": len(rows),
        "total": shekels(sum(e.amount for e in rows)),
        "expenses": [_expense(e, user) for e in rows[:MAX_EXPENSES]],
    }
    if len(rows) > MAX_EXPENSES:
        out["note"] = f"Only the newest {MAX_EXPENSES} are listed; count and total cover all."
    return out


def workouts(db: DbSession, user: User, start: date, end: date) -> dict:
    today = money.local_today(user)
    monday = body.monday_of(today)
    goal = body.weekly_goal(db, user)
    this_week = body.logs_between(db, user, monday, monday + timedelta(days=6))
    logs = body.logs_between(db, user, start, end)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "count": len(logs),
        "workouts": [
            {
                "date": w.date.isoformat(),
                "time": w.at.strftime("%H:%M") if w.at else None,
                "type": w.workout_type,
                "minutes": w.duration_min,
                "notes": w.notes,
            }
            for w in logs
        ],
        "this_week": {
            "week_starts": monday.isoformat(),
            "done": len(this_week),
            "weekly_goal": goal,
            "still_to_reach_goal": max(goal - len(this_week), 0) if goal else None,
        },
    }


def meals(db: DbSession, user: User, day: date) -> dict:
    settings = user_settings.get_for_user(db, user)
    tracking = food.tracking(settings)
    rows = body.meals_on(db, user, day)
    out: dict[str, Any] = {"date": day.isoformat(), "count": len(rows), "tracks_calories": tracking}
    items = []
    for m in rows:
        item: dict[str, Any] = {
            "meal": m.meal_type.value,
            "what": m.description,
            "time": _clock(m.eaten_at, user),
            "felt": m.feeling,
        }
        if tracking:
            item |= {
                "kcal": m.calories,
                "protein_g": m.protein_g,
                "veg_servings": float(m.veg_servings) if m.veg_servings is not None else None,
            }
        items.append(item)
    out["meals"] = items
    if tracking:
        summary = food.day(db, user, day)
        out["kcal_eaten"] = summary.eaten
        out["kcal_target"] = summary.target
        if summary.target:
            out["kcal_left_to_target"] = summary.target - summary.eaten
        if summary.unknown:
            out["meals_without_an_estimate"] = summary.unknown
    return out


def calendar_day(db: DbSession, user: User, day: date) -> dict:
    if not calendar.is_connected(db, user):
        return {"connected": False, "note": "Google Calendar isn't connected in Vie."}
    events = calendar.safe_events_on(db, user, day)
    if events is None:
        return {"connected": True, "note": "Google Calendar didn't answer just now."}
    return {
        "date": day.isoformat(),
        "events": [
            {
                "title": e.title,
                "all_day": e.all_day,
                "starts": _clock(e.start, user),
                "ends": _clock(e.end, user),
                "where": e.location,
            }
            for e in events
        ],
    }


def task_lists(db: DbSession, user: User, list_name: str | None = None) -> dict:
    all_lists = tasks.lists(db, user)
    chosen = all_lists
    if list_name and list_name.strip():
        wanted = list_name.strip().casefold()
        chosen = [lst for lst in all_lists if lst.name.casefold() == wanted] or [
            lst for lst in all_lists if wanted in lst.name.casefold()
        ]
        if not chosen:
            names = ", ".join(lst.name for lst in all_lists)
            raise Invalid(f"There's no list called {list_name!r}. The lists are: {names}.")
    out = []
    for lst in chosen:
        rows = tasks.visible(db, user, lst.id)
        out.append(
            {
                "list": lst.name,
                "open": [
                    {"task": t.text, "due": _local(t.due_at, user)}
                    for t in rows
                    if t.done_at is None
                ],
                "done_today": [t.text for t in rows if t.done_at is not None],
            }
        )
    return {"lists": out}


def wish_list(db: DbSession, user: User) -> dict:
    return {
        "wishes": [
            {
                "name": w.item.name,
                "price": shekels(w.item.price),
                "put_aside": shekels(w.item.saved),
                "left": shekels(w.left),
                "percent_saved": w.percent,
                "price_in_days_of_the_daily_line": w.days_of_line,
            }
            for w in wishes.wishes(db, user)
        ]
    }


def pillars_today(db: DbSession, user: User) -> dict:
    today = money.local_today(user)
    if manifesto.current(db, user) is None:
        return {"manifesto": None, "note": "They haven't written a manifesto yet."}
    rows = pillars.for_day(db, user, today)  # the ones already made; never makes new ones here
    if not rows:
        return {"pillars": [], "note": "Today's pillars aren't made yet; they are once Vie opens."}
    return {
        "manifesto_line": rows[0].today_line,
        "pillars": [
            {"name": p.name, "today": p.today_line, "from": p.source_quote, "because": p.reason}
            for p in rows
        ],
    }


def run(db: DbSession, user: User, name: str, args: dict[str, Any]) -> str:
    """Run one tool for this user and return its JSON."""
    if name == "money_summary":
        result = money_summary(db, user, str(args.get("period", "")), args.get("category"))
    elif name == "list_expenses":
        start, end = _range(args)
        result = list_expenses(db, user, start, end, args.get("search"), args.get("category"))
    elif name == "workouts":
        result = workouts(db, user, *_range(args))
    elif name == "meals":
        result = meals(db, user, _day(args.get("date"), "date"))
    elif name == "calendar":
        result = calendar_day(db, user, _day(args.get("date"), "date"))
    elif name == "tasks":
        result = task_lists(db, user, args.get("list"))
    elif name == "wishes":
        result = wish_list(db, user)
    elif name == "pillars_today":
        result = pillars_today(db, user)
    else:
        raise Invalid(f"There's no tool called {name}.")
    return json.dumps(result, ensure_ascii=False)


def runner(db: DbSession, user: User) -> Callable[[str, dict[str, Any]], str]:
    """The tools bound to one user. Claude only chooses the tool and its arguments."""

    def run_one(name: str, args: dict[str, Any]) -> str:
        try:
            return run(db, user, name, args)
        except Exception:
            db.rollback()  # keep the session usable for the next tool and the reply
            raise

    return run_one
