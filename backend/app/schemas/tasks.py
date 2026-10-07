from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    text: str
    done_at: datetime | None
    due_at: datetime | None
    in_calendar: bool


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=200)
    due_at: datetime | None = None

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Write what the task is.")
        return value


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, min_length=1, max_length=200)
    done: bool | None = None
    due_at: datetime | None = None
    clear_time: bool = False
