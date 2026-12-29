from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field


class CategoryPaceOut(BaseModel):
    id: int
    name: str
    budget: int
    spent: int
    projection: int
    ahead: bool
    over: bool


class PaceOut(BaseModel):
    today: date
    cycle_start: date
    cycle_end: date  # last day, inclusive
    days_in_cycle: int
    day_of_cycle: int
    last_cycle_same_point: int | None
    days_left: int
    has_budgets: bool
    total_budget: int
    spent_month: int
    left: int
    daily_line: int
    spent_today: int
    today_left: int
    spent_week: int
    week_budget: int
    uncategorized: int
    categories: list[CategoryPaceOut]
    next_start: date  # first day of next month
    next_total: int | None  # next month's planned total, if there's a plan


class BudgetRowOut(BaseModel):
    id: int
    name: str
    budget: int
    spent: int
    ahead: bool
    projection: int
    pushback: str | None
    suggestion: int | None


class BudgetsOut(BaseModel):
    data_days: int
    suggestions_after_days: int
    rows: list[BudgetRowOut]


class NextBudgetRowOut(BaseModel):
    id: int
    name: str
    budget: int  # this month's
    planned: int | None  # next month's, if planned
    spent: int  # this month so far
    projection: int  # this month at its current pace


class NextBudgetsOut(BaseModel):
    start: date
    end: date  # last day, inclusive
    planned: bool
    rows: list[NextBudgetRowOut]


class DeletedCategory(BaseModel):
    moved: int  # expenses this month that went to "Not sorted"


class BudgetIn(BaseModel):
    category_id: int
    amount: str = Field(max_length=20, description='As typed: "600", "₪1,200", or "" for none')


class BudgetsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budgets: list[BudgetIn] = Field(max_length=50)


class CategoryLineOut(BaseModel):
    name: str
    spent: int
    change: int | None


class MonthSummaryOut(BaseModel):
    start: date
    end: date  # last day, inclusive
    current: bool
    total: int
    change: int | None
    categories: list[CategoryLineOut]
    budget: int | None = None  # what that month's budgets added up to, once it ended
    review: str | None = None  # Claude's read of the month, once it ended


class HistoryOut(BaseModel):
    cycle_day: int
    months: list[MonthSummaryOut]


class CompareRowOut(BaseModel):
    id: int | None
    name: str
    spent: int
    usual: int | None


class ReviewOut(BaseModel):
    start: date
    end: date  # last day, inclusive
    spent: int
    budget: int
    text: str | None


class WeekOut(BaseModel):
    """Last week, Sunday to Saturday. Amounts in agorot."""

    start: date
    end: date  # last day, inclusive
    spent: int
    usual: int | None  # average of up to 4 weeks before
    biggest_day: str
    biggest_day_spent: int
    no_spend_days: int
    late_total: int
    late_count: int
    workout_day: int | None  # a typical day with a workout, when it clearly differs
    other_day: int | None
    text: str


class RiskyHoursOut(BaseModel):
    start: time | None
    learned: bool


class CompareOut(BaseModel):
    day: int
    months: int  # past months behind "usual"
    spent: int
    usual: int | None
    categories: list[CompareRowOut]
    last_month: ReviewOut | None
