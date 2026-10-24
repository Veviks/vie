from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WishOut(BaseModel):
    id: int
    name: str
    price: int  # agorot
    saved: int  # agorot put aside
    left: int  # agorot still to go
    percent: int
    days_of_line: int | None  # the price in days of today's daily line
    link: str | None
    created_at: datetime


class WishIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    price: str = Field(max_length=20)  # "450", "₪1,200"
    link: str | None = Field(default=None, max_length=500)


class AsideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(max_length=20)  # "100"; take back with take_back=true
    take_back: bool = False


class BoughtOut(BaseModel):
    expense_id: int
    amount: int
    category_name: str | None
