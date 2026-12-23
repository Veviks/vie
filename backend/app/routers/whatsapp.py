import logging
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status

from app.config import get_settings
from app.db import DbSession, SessionLocal
from app.deps import CurrentUser, not_in_demo
from app.schemas.whatsapp import WhatsAppCode, WhatsAppStatus
from app.services import whatsapp, whatsapp_chat

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])

EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'


def public_url(request: Request) -> str:
    """The URL the provider called, as it signed it. Railway's proxy terminates HTTPS, so the
    scheme and host come from the forwarded headers when they're there."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    url = f"{proto}://{host}{request.url.path}"
    return f"{url}?{request.url.query}" if request.url.query else url


def _handle(incoming: whatsapp.Incoming) -> None:
    # Runs after the reply to the provider, with its own database session.
    with SessionLocal() as db:
        try:
            whatsapp_chat.handle(db, incoming)
        except Exception:
            logger.exception("WhatsApp message %s failed", incoming.message_id)


@router.post("/webhook", include_in_schema=False)
async def webhook(request: Request, background: BackgroundTasks) -> Response:
    params = dict(parse_qsl((await request.body()).decode(), keep_blank_values=True))
    signature = request.headers.get("x-twilio-signature", "")
    if not whatsapp.verify_signature(public_url(request), params, signature):
        logger.warning("WhatsApp webhook with a bad signature was rejected")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid signature.")
    incoming = whatsapp.parse_incoming(params)
    if incoming is not None:
        background.add_task(_handle, incoming)
    # Answer the provider at once; the reply goes out through the API when it's ready.
    return Response(EMPTY_TWIML, media_type="text/xml")


def _status(user: CurrentUser) -> WhatsAppStatus:
    return WhatsAppStatus(
        available=get_settings().whatsapp_configured and not user.is_demo,
        connected=user.whatsapp_number is not None,
        number=user.whatsapp_number,
        vie_number=whatsapp.display_number(),
    )


@router.get("", response_model=WhatsAppStatus)
def read_status(user: CurrentUser) -> WhatsAppStatus:
    return _status(user)


@router.post("/code", response_model=WhatsAppCode, dependencies=[Depends(not_in_demo)])
def new_code(user: CurrentUser, db: DbSession) -> WhatsAppCode:
    if not get_settings().whatsapp_configured:
        raise HTTPException(status.HTTP_409_CONFLICT, "WhatsApp isn't set up on Vie yet.")
    code = whatsapp_chat.new_code(db, user)
    vie = whatsapp.display_number()
    return WhatsAppCode(
        code=code.code,
        expires_at=code.expires_at,
        vie_number=vie,
        link=f"https://wa.me/{vie.lstrip('+')}?text={code.code}" if vie else None,
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(user: CurrentUser, db: DbSession) -> None:
    whatsapp_chat.unlink(db, user)
