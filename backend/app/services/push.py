"""Web Push delivery. On iPhone this only reaches a PWA opened from the Home Screen."""

import json
import logging

from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.config import get_settings
from app.models import Notification, PushSubscription, User

logger = logging.getLogger(__name__)


def subscribe(
    db: DbSession, user: User, endpoint: str, p256dh: str, auth: str, user_agent: str | None
) -> PushSubscription:
    """Save this device. An endpoint belongs to one device, so it moves to whoever signed in."""
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=endpoint)
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth = user.id, p256dh, auth
    sub.user_agent = (user_agent or "")[:400] or None
    db.commit()
    return sub


def unsubscribe(db: DbSession, user: User, endpoint: str) -> None:
    db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user.id, PushSubscription.endpoint == endpoint
        )
    )
    db.commit()


def device_count(db: DbSession, user: User) -> int:
    return len(
        db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == user.id)).all()
    )


def _send_one(sub: PushSubscription, payload: str) -> None:
    settings = get_settings()
    webpush(
        subscription_info={
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        },
        data=payload,
        vapid_private_key=settings.vapid_private_key,
        vapid_claims={"sub": settings.vapid_contact},
        ttl=60 * 60 * 4,
        timeout=10,
    )


def send(db: DbSession, notification: Notification) -> int:
    """Push to every device of the notification's user. Returns how many it reached."""
    if not get_settings().push_configured:
        return 0
    payload = json.dumps(
        {
            "id": notification.id,
            "title": notification.title,
            "body": notification.body,
            "url": notification.deep_link or "/alerts",
        }
    )
    subs = db.scalars(
        select(PushSubscription).where(PushSubscription.user_id == notification.user_id)
    ).all()
    reached = 0
    for sub in subs:
        try:
            _send_one(sub, payload)
            reached += 1
        except WebPushException as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (404, 410):
                # The device unsubscribed or the app was removed from the Home Screen.
                db.delete(sub)
                logger.info("Removed expired push subscription %s", sub.id)
            else:
                logger.warning("Push to subscription %s failed: %s", sub.id, status)
    db.commit()
    return reached
