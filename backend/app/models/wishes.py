from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class WishItem(Base):
    """Something the user wants to buy, with money put aside toward it (in agorot).

    Putting money aside is a promise to yourself, not a transfer: it doesn't touch budgets.
    Buying it logs a real expense.
    """

    __tablename__ = "wish_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    price: Mapped[int] = mapped_column(Integer)  # agorot
    saved: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # agorot
    link: Mapped[str | None] = mapped_column(String(500))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bought_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expense_id: Mapped[int | None] = mapped_column(ForeignKey("expenses.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
