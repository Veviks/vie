from datetime import datetime

from pydantic import BaseModel


class MailItemOut(BaseModel):
    id: str
    sender: str
    subject: str
    why: str
    needs_you: bool
    due: str | None
    amount: str | None
    received_at: datetime


class MailOut(BaseModel):
    connected: bool
    headline: str | None = None
    items: list[MailItemOut] = []
    checked_at: datetime | None = None
