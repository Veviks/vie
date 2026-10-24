from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.wishes import AsideIn, BoughtOut, WishIn, WishOut
from app.services import wishes
from app.services.money_format import ParseError, parse_amount

router = APIRouter(prefix="/api/wishes", tags=["wishes"])


def _out(v: wishes.WishView) -> WishOut:
    i = v.item
    return WishOut(
        id=i.id,
        name=i.name,
        price=i.price,
        saved=i.saved,
        left=v.left,
        percent=v.percent,
        days_of_line=v.days_of_line,
        link=i.link,
        created_at=i.created_at,
    )


def _amount(text: str) -> int:
    try:
        return parse_amount(text)
    except ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


def _run(action):  # type: ignore[no-untyped-def]
    try:
        return action()
    except wishes.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except wishes.Invalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("", response_model=list[WishOut])
def list_wishes(user: CurrentUser, db: DbSession) -> list[WishOut]:
    return [_out(v) for v in wishes.wishes(db, user)]


@router.post("", response_model=list[WishOut], status_code=status.HTTP_201_CREATED)
def add_wish(body: WishIn, user: CurrentUser, db: DbSession) -> list[WishOut]:
    price = _amount(body.price)
    _run(lambda: wishes.add(db, user, body.name, price, body.link))
    return list_wishes(user, db)


@router.put("/{item_id}", response_model=list[WishOut])
def edit_wish(item_id: int, body: WishIn, user: CurrentUser, db: DbSession) -> list[WishOut]:
    price = _amount(body.price)
    _run(lambda: wishes.update(db, user, item_id, body.name, price, body.link))
    return list_wishes(user, db)


@router.post("/{item_id}/aside", response_model=list[WishOut])
def put_aside(item_id: int, body: AsideIn, user: CurrentUser, db: DbSession) -> list[WishOut]:
    amount = _amount(body.amount)
    _run(lambda: wishes.put_aside(db, user, item_id, -amount if body.take_back else amount))
    return list_wishes(user, db)


@router.post("/{item_id}/bought", response_model=BoughtOut)
def bought(item_id: int, user: CurrentUser, db: DbSession) -> BoughtOut:
    expense = _run(lambda: wishes.bought(db, user, item_id))
    return BoughtOut(
        expense_id=expense.id,
        amount=expense.amount,
        category_name=expense.category.name if expense.category else None,
    )


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(item_id: int, user: CurrentUser, db: DbSession) -> Response:
    _run(lambda: wishes.remove(db, user, item_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
