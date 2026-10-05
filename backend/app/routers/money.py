from datetime import UTC, datetime
from itertools import groupby
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Expense, User
from app.schemas.money import (
    CategoryCreate,
    CategoryOut,
    CategoryTotal,
    Day,
    ExpenseMonth,
    ExpenseOut,
    ExpenseUpdate,
    MoneyToday,
    QuickLogIn,
    ReactionOut,
)
from app.services import money, reaction
from app.services.money_format import ParseError, parse_amount

router = APIRouter(prefix="/api", tags=["money"])


def _out(db: DbSession, user: User, expense: Expense) -> ExpenseOut:
    return ExpenseOut(
        id=expense.id,
        name=expense.clean_name,
        amount=expense.amount,
        category_id=expense.category_id,
        category_name=expense.category.name if expense.category else None,
        occurred_at=expense.occurred_at,
        needs_review=expense.needs_review,
        always_sort_here=money.has_rule(db, user, expense.clean_name, expense.category_id),
    )


def _not_found(exc: money.NotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(user: CurrentUser, db: DbSession) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in money.list_categories(db, user)]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(user: CurrentUser, db: DbSession, body: CategoryCreate) -> CategoryOut:
    try:
        return CategoryOut.model_validate(money.create_category(db, user, body.name))
    except money.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/expenses/quick", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def quick_log(user: CurrentUser, db: DbSession, body: QuickLogIn) -> ExpenseOut:
    try:
        expense = money.log_expense(db, user, body.text)
    except ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return _out(db, user, expense)


@router.get("/expenses", response_model=ExpenseMonth)
def list_expenses(
    user: CurrentUser,
    db: DbSession,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$", description="YYYY-MM"),
    search: str | None = Query(default=None, max_length=100),
    category_id: int | None = None,
) -> ExpenseMonth:
    today = money.local_today(user)
    year, month_number = (int(p) for p in month.split("-")) if month else (today.year, today.month)
    if not 1 <= month_number <= 12:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That month doesn't exist.")
    expenses = money.list_expenses(
        db,
        user,
        money.month_window(user, year, month_number),
        search=search,
        category_id=category_id,
    )
    tz = ZoneInfo(user.timezone)
    days = [
        Day(
            date=day,
            total=sum(e.amount for e in items),
            expenses=[_out(db, user, e) for e in items],
        )
        for day, group in groupby(expenses, key=lambda e: e.occurred_at.astimezone(tz).date())
        for items in [list(group)]
    ]
    return ExpenseMonth(
        year=year,
        month=month_number,
        total=sum(d.total for d in days),
        count=len(expenses),
        days=days,
    )


@router.get("/money/today", response_model=MoneyToday)
def money_today(user: CurrentUser, db: DbSession) -> MoneyToday:
    today = money.local_today(user, datetime.now(UTC))
    window = money.day_window(user, today)
    names = {c.id: c.name for c in money.list_categories(db, user)}
    return MoneyToday(
        today_total=money.total(db, user, window),
        week_total=money.total(db, user, money.week_window(user, today)),
        by_category=[
            CategoryTotal(
                category_id=cid, name=names.get(cid, "To sort") if cid else "To sort", amount=amount
            )
            for cid, amount in money.totals_by_category(db, user, window)
        ],
        expenses=[_out(db, user, e) for e in money.list_expenses(db, user, window)],
    )


@router.patch("/expenses/{expense_id}", response_model=ExpenseOut)
def update_expense(
    expense_id: int, user: CurrentUser, db: DbSession, body: ExpenseUpdate
) -> ExpenseOut:
    try:
        amount = parse_amount(body.amount) if body.amount is not None else None
        expense = money.update_expense(
            db,
            user,
            expense_id,
            name=body.name,
            amount=amount,
            category_id=body.category_id,
            always_sort_here=body.always_sort_here,
        )
    except ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except money.NotFound as exc:
        raise _not_found(exc) from exc
    return _out(db, user, expense)


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(expense_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        money.delete_expense(db, user, expense_id)
    except money.NotFound as exc:
        raise _not_found(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/expenses/{expense_id}/reaction", response_model=ReactionOut)
def expense_reaction(expense_id: int, user: CurrentUser, db: DbSession) -> ReactionOut:
    try:
        result = reaction.react(db, user, expense_id)
    except money.NotFound as exc:
        raise _not_found(exc) from exc
    return ReactionOut(text=result.text, source=result.source)
