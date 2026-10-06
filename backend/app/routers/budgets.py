from fastapi import APIRouter, HTTPException, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.budgets import BudgetRowOut, BudgetsIn, BudgetsOut, CategoryPaceOut, PaceOut
from app.services import budgets, pace
from app.services.money_format import ParseError, parse_budget

router = APIRouter(prefix="/api", tags=["budgets"])


@router.get("/money/pace", response_model=PaceOut)
def money_pace(user: CurrentUser, db: DbSession) -> PaceOut:
    p = pace.compute(db, user)
    day = p.today.day
    return PaceOut(
        today=p.today,
        days_in_month=p.days_in_month,
        days_left=p.days_left,
        has_budgets=p.has_budgets,
        total_budget=p.total_budget,
        spent_month=p.spent_month,
        left=p.left,
        daily_line=p.daily_line,
        spent_today=p.spent_today,
        today_left=p.today_left,
        spent_week=p.spent_week,
        week_budget=p.week_budget,
        uncategorized=p.uncategorized,
        categories=[
            CategoryPaceOut(
                id=c.id,
                name=c.name,
                budget=c.budget,
                spent=c.spent,
                projection=c.projection,
                ahead=c.is_ahead(day),
                over=c.over,
            )
            for c in p.ordered()
        ],
    )


@router.get("/budgets", response_model=BudgetsOut)
def get_budgets(user: CurrentUser, db: DbSession) -> BudgetsOut:
    return BudgetsOut(
        data_days=pace.data_days(db, user),
        suggestions_after_days=budgets.SUGGEST_AFTER_DAYS,
        rows=[BudgetRowOut(**r.__dict__) for r in budgets.rows(db, user)],
    )


@router.put("/budgets", response_model=BudgetsOut)
def save_budgets(body: BudgetsIn, user: CurrentUser, db: DbSession) -> BudgetsOut:
    try:
        amounts = {b.category_id: parse_budget(b.amount) for b in body.budgets}
        budgets.save(db, user, amounts)
    except ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except budgets.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return get_budgets(user, db)
