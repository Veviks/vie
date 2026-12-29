from datetime import date

from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.year import (
    ApproveIn,
    AreaOut,
    BuildIn,
    DraftIO,
    HearIn,
    HearOut,
    OptionOut,
    ProgressIn,
    ReactIn,
    ReactOut,
    TalkIn,
    YearGoalOut,
    YearOut,
    YearTabOut,
)
from app.services import money, year
from app.services import year_questions as q
from app.services.money_format import ParseError, parse_amount

router = APIRouter(prefix="/api/year", tags=["year"])

AREAS = [
    AreaOut(
        key=a.key,
        question=a.question,
        options=[OptionOut(text=o.text, react=o.react) for o in a.options],
        follow=a.follow,
        follow_options=[OptionOut(text=t, react=f"{how}. Deal.") for t, how in a.follow_options],
    )
    for a in q.AREAS
]


@router.get("/tab", response_model=YearTabOut)
def tab(user: CurrentUser) -> YearTabOut:
    today = money.local_today(user)
    return YearTabOut(year=year.the_year(today), open=year.tab_is_open(today))


@router.get("", response_model=YearOut)
def read(user: CurrentUser, db: DbSession) -> YearOut:
    today = money.local_today(user)
    n = year.the_year(today)
    return YearOut(
        year=n,
        tab_open=year.tab_is_open(today),
        day=max(0, (today - date(n, 1, 1)).days + 1),
        days_in_year=(date(n, 12, 31) - date(n, 1, 1)).days + 1,
        days=year.days(db, user, n, today),
        goals=[
            YearGoalOut(
                id=v.goal.id,
                area=v.goal.area,
                title=v.goal.title,
                measure=v.goal.measure,
                target=v.goal.target,
                done=v.done,
                percent=v.percent,
                level=v.level,
                note=v.note,
                how=v.goal.how,
                said=v.goal.said,
            )
            for v in (year.view(db, user, g, today) for g in year.goals(db, user, n))
        ],
        talk=year.talk(db, user, n),
        areas=AREAS,
        sparks=list(q.SPARKS),
        room=[OptionOut(text=t, react=r) for t, r in q.ROOM],
    )


@router.put("/talk", status_code=status.HTTP_204_NO_CONTENT)
def save_talk(body: TalkIn, user: CurrentUser, db: DbSession) -> Response:
    year.save_talk(db, user, year.the_year(money.local_today(user)), body.model_dump())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/hear", response_model=HearOut)
def hear(body: HearIn, user: CurrentUser, db: DbSession) -> HearOut:
    return HearOut(areas=year.hear(db, user, body.dream))


@router.post("/react", response_model=ReactOut)
def react(body: ReactIn, user: CurrentUser, db: DbSession) -> ReactOut:
    heard = year.react(db, user, body.area, body.question, body.text)
    return ReactOut(react=heard.react, follow=heard.follow, options=list(heard.options))


@router.post("/build", response_model=list[DraftIO])
def build(body: BuildIn, user: CurrentUser, db: DbSession) -> list[DraftIO]:
    """Proposals only. Nothing is saved until the user approves them."""
    answers = [year.Answer(a.area, a.main, a.follow) for a in body.answers]
    return [DraftIO(**vars(d)) for d in year.build(db, user, body.dream, answers, body.room)]


@router.post("/goals", response_model=YearOut, status_code=status.HTTP_201_CREATED)
def approve(body: ApproveIn, user: CurrentUser, db: DbSession) -> YearOut:
    drafts = [year.Draft(**g.model_dump()) for g in body.goals]
    try:
        year.approve(db, user, year.the_year(money.local_today(user)), drafts, body.room)
    except year.Invalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return read(user, db)


@router.post("/goals/{goal_id}/progress", response_model=YearOut)
def progress(goal_id: int, body: ProgressIn, user: CurrentUser, db: DbSession) -> YearOut:
    try:
        goal = year.get(db, user, goal_id)
        amount = parse_amount(body.amount)
        if goal.measure != "money":
            amount //= 100  # the parser reads shekels; here it's a plain count
        year.add_progress(db, user, goal_id, -amount if body.take_back else amount)
    except year.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (year.Invalid, ParseError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return read(user, db)


@router.delete("/goals/{goal_id}", response_model=YearOut)
def remove(goal_id: int, user: CurrentUser, db: DbSession) -> YearOut:
    try:
        year.remove(db, user, goal_id)
    except year.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return read(user, db)
