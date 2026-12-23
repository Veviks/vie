from datetime import datetime

from pydantic import BaseModel, Field


class DemoIn(BaseModel):
    # The visitor's own timezone, so "today" in the demo is their today.
    timezone: str | None = Field(default=None, max_length=64)


class DemoOut(BaseModel):
    token: str
    expires_at: datetime
