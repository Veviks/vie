from datetime import date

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
    days_in_month: int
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


class BudgetIn(BaseModel):
    category_id: int
    amount: str = Field(max_length=20, description='As typed: "600", "₪1,200", or "" for none')


class BudgetsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budgets: list[BudgetIn] = Field(max_length=50)
