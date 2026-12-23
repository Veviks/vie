from datetime import UTC, datetime
from itertools import groupby
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import get_settings
from app.db import DbSession
from app.deps import CurrentUser, not_in_demo
from app.models import Notification, NotificationType
from app.schemas.alerts import (
    AlertDay,
    AlertOut,
    EndpointIn,
    FeedbackIn,
    Inbox,
    PushStatus,
    ReminderSlot,
    SubscriptionIn,
    TestResult,
    UnreadCount,
)
from app.services import notifications, push, reminders

router = APIRouter(prefix="/api", tags=["alerts"])


def _kind(n: Notification) -> Literal["money", "reminders", "insights", "food"]:
    for kind, types in notifications.FILTERS.items():
        if n.type in types:
            return kind  # type: ignore[return-value]
    return "reminders"


def _out(n: Notification) -> AlertOut:
    return AlertOut(
        id=n.id,
        type=n.type,
        kind=_kind(n),
        title=n.title,
        body=n.body,
        deep_link=n.deep_link,
        at=n.scheduled_for,
        read=n.read_at is not None,
        feedback=n.feedback,
        wants_feedback=n.type in notifications.MONEY and n.feedback is None,
    )


@router.get("/alerts", response_model=Inbox)
def inbox(
    user: CurrentUser,
    db: DbSession,
    kind: Literal["all", "money", "reminders", "insights", "food"] = "all",
) -> Inbox:
    tz = ZoneInfo(user.timezone)
    items = notifications.inbox(db, user, kind)
    days = [
        AlertDay(date=day, alerts=[_out(n) for n in group])
        for day, group in groupby(items, key=lambda n: n.scheduled_for.astimezone(tz).date())
    ]
    return Inbox(unread=notifications.unread_count(db, user), days=days)


@router.get("/alerts/unread", response_model=UnreadCount)
def unread(user: CurrentUser, db: DbSession) -> UnreadCount:
    return UnreadCount(unread=notifications.unread_count(db, user))


@router.post("/alerts/read-all", status_code=status.HTTP_204_NO_CONTENT)
def read_all(user: CurrentUser, db: DbSession) -> Response:
    notifications.mark_all_read(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/alerts/{alert_id}/read", response_model=AlertOut)
def read(alert_id: int, user: CurrentUser, db: DbSession) -> AlertOut:
    try:
        return _out(notifications.mark_read(db, user, alert_id))
    except notifications.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/alerts/{alert_id}/feedback", response_model=AlertOut)
def feedback(alert_id: int, body: FeedbackIn, user: CurrentUser, db: DbSession) -> AlertOut:
    try:
        return _out(notifications.give_feedback(db, user, alert_id, body.feedback))
    except notifications.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except notifications.NotAllowed as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("/push", response_model=PushStatus)
def push_status(user: CurrentUser, db: DbSession) -> PushStatus:
    settings = get_settings()
    return PushStatus(
        public_key=settings.vapid_public_key
        if settings.push_configured and not user.is_demo
        else None,
        devices=push.device_count(db, user),
    )


@router.post(
    "/push/subscriptions",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(not_in_demo)],
)
def subscribe(body: SubscriptionIn, request: Request, user: CurrentUser, db: DbSession) -> Response:
    push.subscribe(
        db, user, body.endpoint, body.keys.p256dh, body.keys.auth, request.headers.get("User-Agent")
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/push/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: EndpointIn, user: CurrentUser, db: DbSession) -> Response:
    push.unsubscribe(db, user, body.endpoint)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/push/test", response_model=TestResult)
def send_test(user: CurrentUser, db: DbSession) -> TestResult:
    now = datetime.now(UTC)
    n = notifications.create(
        db,
        user,
        NotificationType.test,
        title="Vie is on",
        body="Notifications work. This is how reminders and money alerts will reach you.",
        dedupe_key=f"test:{now.isoformat()}",
        deep_link="/alerts",
    )
    assert n is not None
    return TestResult(devices=notifications.deliver(db, user, n, now))


@router.get("/reminders/today", response_model=list[ReminderSlot])
def reminders_today(user: CurrentUser, db: DbSession) -> list[ReminderSlot]:
    return [
        ReminderSlot(
            at=slot.at,
            sent=slot.sent is not None,
            upcoming=slot.upcoming,
            title=slot.sent.title if slot.sent else None,
            body=slot.sent.body if slot.sent else None,
        )
        for slot in reminders.today(db, user)
    ]
