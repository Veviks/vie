from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.budgets import (
    BudgetRowOut,
    BudgetsIn,
    BudgetsOut,
    CategoryLineOut,
    CategoryPaceOut,
    CompareOut,
    CompareRowOut,
    DeletedCategory,
    HistoryOut,
    MonthSummaryOut,
    NextBudgetRowOut,
    NextBudgetsOut,
    PaceOut,
    ReviewOut,
    RiskyHoursOut,
    WeekOut,
)
from app.services import (
    budget_plans,
    budgets,
    cycles,
    history,
    late_night,
    money_week,
    month_review,
    pace,
)
from app.services.money_format import ParseError, parse_budget

router = APIRouter(prefix="/api", tags=["budgets"])


@router.get("/money/pace", response_model=PaceOut)
def money_pace(user: CurrentUser, db: DbSession) -> PaceOut:
    p = pace.compute(db, user)
    day = p.day
    return PaceOut(
        today=p.today,
        cycle_start=p.cycle.start,
        cycle_end=p.cycle.last_day,
        days_in_cycle=p.cycle.days,
        day_of_cycle=p.day,
        last_cycle_same_point=p.last_cycle_same_point,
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
        next_start=p.cycle.shifted(1).start,
        next_total=budget_plans.planned_total(db, user),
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


@router.get("/budgets/next", response_model=NextBudgetsOut)
def get_next_budgets(user: CurrentUser, db: DbSession) -> NextBudgetsOut:
    plan = budget_plans.next_month(db, user)
    p = pace.compute(db, user)
    return NextBudgetsOut(
        start=plan.start,
        end=plan.last_day,
        planned=bool(plan.planned),
        rows=[
            NextBudgetRowOut(
                id=c.id,
                name=c.name,
                budget=c.budget,
                planned=plan.planned.get(c.id),
                spent=c.spent,
                projection=c.projection,
            )
            for c in p.categories
        ],
    )


@router.put("/budgets/next", response_model=NextBudgetsOut)
def save_next_budgets(body: BudgetsIn, user: CurrentUser, db: DbSession) -> NextBudgetsOut:
    try:
        amounts = {b.category_id: parse_budget(b.amount) for b in body.budgets}
        budget_plans.save_next(db, user, amounts)
    except ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except budget_plans.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return get_next_budgets(user, db)


@router.delete("/budgets/next", response_model=NextBudgetsOut)
def clear_next_budgets(user: CurrentUser, db: DbSession) -> NextBudgetsOut:
    budget_plans.clear_next(db, user)
    return get_next_budgets(user, db)


@router.get("/money/history", response_model=HistoryOut)
def money_history(user: CurrentUser, db: DbSession) -> HistoryOut:
    reviews = month_review.kept_reviews(db, user)
    return HistoryOut(
        cycle_day=cycles.start_day_for(db, user),
        months=[
            MonthSummaryOut(
                start=m.cycle.start,
                end=m.cycle.last_day,
                current=m.current,
                total=m.total,
                change=m.change,
                categories=[CategoryLineOut(**c.__dict__) for c in m.categories],
                budget=r.budget if (r := reviews.get(m.cycle.start)) else None,
                review=r.text if r else None,
            )
            for m in history.months(db, user)
        ],
    )


@router.get("/money/compare", response_model=CompareOut)
def money_compare(user: CurrentUser, db: DbSession) -> CompareOut:
    c = month_review.compare(db, user)
    r = month_review.last_review(db, user)
    return CompareOut(
        day=c.day,
        months=c.months,
        spent=c.spent,
        usual=c.usual,
        categories=[CompareRowOut(**row.__dict__) for row in c.categories],
        last_month=(
            ReviewOut(start=r.start, end=r.last_day, spent=r.spent, budget=r.budget, text=r.text)
            if r
            else None
        ),
    )


@router.get("/money/week", response_model=WeekOut | None)
def money_last_week(user: CurrentUser, db: DbSession) -> WeekOut | None:
    week = money_week.last_week(db, user)
    if week is None:
        return None
    f, text = week
    return WeekOut(
        start=f.start,
        end=f.last_day,
        spent=f.spent,
        usual=f.usual,
        biggest_day=f.biggest_day[0],
        biggest_day_spent=f.biggest_day[1],
        no_spend_days=f.no_spend_days,
        late_total=f.late_total,
        late_count=f.late_count,
        workout_day=f.workout_day,
        other_day=f.other_day,
        text=text,
    )


@router.get("/money/risky-hours", response_model=RiskyHoursOut)
def money_risky_hours(user: CurrentUser, db: DbSession) -> RiskyHoursOut:
    hours = late_night.risky_hours(db, user, datetime.now(UTC))
    return RiskyHoursOut(start=hours.start, learned=hours.learned)


@router.delete("/categories/{category_id}", response_model=DeletedCategory)
def delete_category(category_id: int, user: CurrentUser, db: DbSession) -> DeletedCategory:
    try:
        return DeletedCategory(moved=budgets.delete_category(db, user, category_id))
    except budgets.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
