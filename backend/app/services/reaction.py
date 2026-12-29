"""The instant reaction after logging a purchase. Code computes the numbers; Claude phrases them."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session as DbSession

from app.models import Expense, MoneyHarshness, NotificationType, User
from app.services import (
    agent,
    cycles,
    late_night,
    money,
    notifications,
    pace,
    prompts,
    user_settings,
)
from app.services.money_format import format_shekels


@dataclass(frozen=True)
class Facts:
    name: str
    amount: str
    category: str | None
    today_total: str
    today_count: int
    week_total: str
    category_month_total: str | None
    # Only when budgets are set. All computed in code (services/pace.py).
    daily_line: str | None = None
    vs_daily_line: str | None = None  # e.g. "₪34 over today's line" or "₪20 left under it"
    category_budget: str | None = None
    # Only when it was bought in the user's risky hours (services/late_night.py).
    late: late_night.LatePurchase | None = None


@dataclass(frozen=True)
class Reaction:
    text: str
    source: Literal["claude", "template"]


def facts_for(
    db: DbSession, user: User, expense: Expense, late: late_night.LatePurchase | None = None
) -> Facts:
    day = money.local_today(user, expense.occurred_at)
    today_window = money.day_window(user, day)
    category_total = None
    if expense.category_id is not None:
        month = cycles.current(db, user, day).window(user)
        rows = dict(money.totals_by_category(db, user, month))
        category_total = format_shekels(rows.get(expense.category_id, 0))
    return Facts(
        name=expense.clean_name,
        amount=format_shekels(expense.amount),
        category=expense.category.name if expense.category else None,
        today_total=format_shekels(money.total(db, user, today_window)),
        today_count=len(money.list_expenses(db, user, today_window)),
        week_total=format_shekels(money.total(db, user, money.week_window(user, day))),
        category_month_total=category_total,
        late=late,
        **_budget_facts(db, user, expense),
    )


def _budget_facts(db: DbSession, user: User, expense: Expense) -> dict[str, str | None]:
    current = pace.compute(db, user, money.local_today(user, expense.occurred_at))
    if not current.has_budgets:
        return {}
    diff = current.spent_today - current.daily_line
    budget = next((c.budget for c in current.categories if c.id == expense.category_id), 0)
    return {
        "daily_line": format_shekels(current.daily_line),
        "vs_daily_line": (
            f"{format_shekels(diff)} over today's line"
            if diff > 0
            else f"{format_shekels(-diff)} left under today's line"
        ),
        "category_budget": format_shekels(budget) if budget else None,
    }


def template(facts: Facts, harshness: MoneyHarshness) -> str:
    what, today = facts.name.lower(), facts.today_total
    if facts.late:
        return _late_template(facts, facts.late, harshness)
    if harshness == MoneyHarshness.soft:
        return f"Logged {facts.amount} for {what}. {today} today so far."
    if harshness == MoneyHarshness.brutal:
        return f"{facts.amount} on {what}. {today} today. Nothing else today."
    return f"{facts.amount} on {what}. That's {today} today."


def _late_template(facts: Facts, late: late_night.LatePurchase, harshness: MoneyHarshness) -> str:
    at, since = late_night.clock(late.at), late_night.clock(late.since)
    so_far = f"{format_shekels(late.total)} after {since} in the last 30 days."
    if harshness == MoneyHarshness.soft:
        return f"It's {at}. If there's something else you want tonight, let it wait for morning."
    if harshness == MoneyHarshness.brutal:
        return f"{at}, and that's {so_far} Close the app. Nothing else tonight."
    return f"It's {at}. That's {so_far} Sleep on the next one."


def describe(facts: Facts) -> str:
    lines = [
        f"Purchase: {facts.name}, {facts.amount}",
        f"Category: {facts.category or 'not sorted'}",
        f"Spent today, including this: {facts.today_total} across {facts.today_count} purchases",
        f"Spent this week: {facts.week_total}",
    ]
    if facts.category_month_total and facts.category:
        lines.append(f"Spent on {facts.category} this month: {facts.category_month_total}")
    if facts.daily_line:
        lines.append(f"Today's daily line (what keeps the month on budget): {facts.daily_line}")
        lines.append(f"Compared with the line: {facts.vs_daily_line}")
        if facts.category_budget and facts.category:
            lines.append(f"Monthly budget for {facts.category}: {facts.category_budget}")
    else:
        lines.append("No budgets are set yet, so don't mention budgets or limits.")
    if facts.late:
        since = late_night.clock(facts.late.since)
        lines.append(f"Bought at {late_night.clock(facts.late.at)}, in their risky hours.")
        lines.append(
            f"Spent after {since} in the last 30 days, including this: "
            f"{format_shekels(facts.late.total)} across {facts.late.count} purchases"
        )
    return "\n".join(lines)


def react(db: DbSession, user: User, expense_id: int) -> Reaction:
    expense = money.get_expense(db, user, expense_id)
    settings = user_settings.get_for_user(db, user)
    harshness = settings.money_harshness
    late = late_night.check(db, user, expense) if settings.smart_late_night else None
    facts = facts_for(db, user, expense, late)
    prompt = prompts.LATE_NIGHT if late else prompts.REACTION
    text = agent.ask(
        db,
        user,
        "reaction",
        system=prompt.format(harshness=prompts.HARSHNESS[harshness.value]),
        content=describe(facts),
        max_tokens=1500,
    )
    result = Reaction(text, "claude") if text else Reaction(template(facts, harshness), "template")
    if late or settings.smart_after_purchase:
        what = f"{facts.amount} on {facts.name.lower()}"
        notifications.create(
            db,
            user,
            NotificationType.late_night if late else NotificationType.after_purchase,
            title=f"{what} at {late_night.clock(late.at)}." if late else f"{what}. Logged.",
            body=result.text,
            dedupe_key=f"after_purchase:{expense.id}",
            deep_link="/money",
            expense_id=expense.id,
            read=True,
        )
    return result
