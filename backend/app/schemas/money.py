from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    monthly_budget: int  # agorot
    sort_order: int


class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)


class QuickLogIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=200)


class ExpenseOut(BaseModel):
    id: int
    name: str
    amount: int  # agorot
    category_id: int | None
    category_name: str | None
    occurred_at: datetime
    needs_review: bool
    always_sort_here: bool


class ExpenseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    amount: str | None = Field(default=None, description='As typed, e.g. "40" or "₪18.50"')
    category_id: int | None = None
    # True creates the rule, False removes it, left out leaves it as is.
    always_sort_here: bool | None = None


class Day(BaseModel):
    date: date
    total: int
    expenses: list[ExpenseOut]


class ExpenseMonth(BaseModel):
    start: date
    end: date  # last day, inclusive
    offset: int  # 0 = this budget month, 1 = the one before, ...
    has_earlier: bool
    total: int
    count: int
    days: list[Day]


class CategoryTotal(BaseModel):
    category_id: int | None
    name: str
    amount: int


class MoneyToday(BaseModel):
    today_total: int
    week_total: int
    by_category: list[CategoryTotal]
    expenses: list[ExpenseOut]


class ReactionOut(BaseModel):
    text: str
    source: str  # "claude" or "template"
