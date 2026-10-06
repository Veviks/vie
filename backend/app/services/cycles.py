"""Budget cycles: the user's "month", which may start on any day from the 1st to the 28th.

With a start day of 10, the cycle containing Oct 6 is Sep 10 - Oct 9, and the next one
is Oct 10 - Nov 9. Days are the user's local days.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import User, UserSettings
from app.services import money

MAX_START_DAY = 28  # every month has a 28th, so cycles never skip


def _add_months(d: date, months: int) -> date:
    index = d.year * 12 + d.month - 1 + months
    return d.replace(year=index // 12, month=index % 12 + 1)


@dataclass(frozen=True)
class Cycle:
    start: date  # first day
    end: date  # first day of the next cycle (exclusive)

    @property
    def last_day(self) -> date:
        return self.end - timedelta(days=1)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    def day_index(self, day: date) -> int:
        """1 on the first day of the cycle."""
        return (day - self.start).days + 1

    def days_left(self, day: date) -> int:
        """Including the given day."""
        return (self.end - day).days

    def shifted(self, cycles: int) -> "Cycle":
        start = _add_months(self.start, cycles)
        return Cycle(start, _add_months(start, 1))

    def window(self, user: User) -> money.Window:
        return money._local_window(user, self.start, self.end)


def containing(day: date, start_day: int) -> Cycle:
    start_day = min(max(start_day, 1), MAX_START_DAY)
    start = day.replace(day=start_day)
    if day.day < start_day:
        start = _add_months(start, -1)
    return Cycle(start, _add_months(start, 1))


def start_day_for(db: DbSession, user: User) -> int:
    value = db.scalar(select(UserSettings.budget_cycle_day).where(UserSettings.user_id == user.id))
    return value or 1


def current(db: DbSession, user: User, today: date | None = None) -> Cycle:
    return containing(today or money.local_today(user), start_day_for(db, user))
