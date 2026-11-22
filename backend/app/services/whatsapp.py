"""The WhatsApp provider behind three functions: verify_signature, parse_incoming, send_text.

Only Twilio for now (its sandbox to start). Meta's WhatsApp Cloud API can be added as another
Provider and chosen with WHATSAPP_PROVIDER; nothing else in Vie talks to the provider directly.
Never log message text, numbers or credentials: ids and counts only.
"""

import base64
import hashlib
import hmac
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

MAX_TEXT = 1500  # WhatsApp allows 1,600 characters per message on Twilio; keep a margin
_E164 = re.compile(r"^\+[1-9]\d{6,14}$")


@dataclass(frozen=True)
class Incoming:
    sender: str  # E.164, like +972501234567
    text: str
    message_id: str


def normalize_number(raw: str) -> str | None:
    """'whatsapp:+972 50-123-4567' -> '+972501234567', or None if it isn't a number."""
    number = raw.strip().removeprefix("whatsapp:")
    number = "+" + re.sub(r"\D", "", number) if number.startswith("+") else ""
    return number if _E164.match(number) else None


class Provider(Protocol):
    def verify_signature(self, url: str, params: Mapping[str, str], signature: str) -> bool: ...

    def parse_incoming(self, params: Mapping[str, str]) -> Incoming | None: ...

    def send_text(self, to: str, text: str) -> bool: ...


class Twilio:
    API = "https://api.twilio.com/2010-04-01"

    def verify_signature(self, url: str, params: Mapping[str, str], signature: str) -> bool:
        """Twilio signs the full webhook URL plus every POST parameter, sorted by name."""
        token = get_settings().twilio_auth_token
        if not token or not signature:
            return False
        payload = url + "".join(k + params[k] for k in sorted(params))
        digest = hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()
        return hmac.compare_digest(base64.b64encode(digest).decode(), signature)

    def parse_incoming(self, params: Mapping[str, str]) -> Incoming | None:
        sender = normalize_number(params.get("From", ""))
        message_id = params.get("MessageSid", "")
        if sender is None or not message_id:
            return None
        return Incoming(sender, params.get("Body", "").strip(), message_id)

    def send_text(self, to: str, text: str) -> bool:
        settings = get_settings()
        if not settings.whatsapp_configured:
            logger.info("WhatsApp isn't configured; not sending")
            return False
        try:
            response = httpx.post(
                f"{self.API}/Accounts/{settings.twilio_account_sid}/Messages.json",
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                data={
                    "From": settings.twilio_whatsapp_from,
                    "To": f"whatsapp:{to}",
                    "Body": text[:MAX_TEXT],
                },
                timeout=15.0,
            )
        except httpx.HTTPError as exc:
            logger.warning("WhatsApp send failed: %s", type(exc).__name__)
            return False
        if response.status_code >= 400:
            # Twilio's error code says why (e.g. 63016: outside the 24-hour window).
            code = response.json().get("code") if response.content else None
            logger.warning("WhatsApp send refused: HTTP %s, code %s", response.status_code, code)
            return False
        return True


_PROVIDERS: dict[str, Provider] = {"twilio": Twilio()}


def provider() -> Provider:
    return _PROVIDERS[get_settings().whatsapp_provider]


def verify_signature(url: str, params: Mapping[str, str], signature: str) -> bool:
    return provider().verify_signature(url, params, signature)


def parse_incoming(params: Mapping[str, str]) -> Incoming | None:
    return provider().parse_incoming(params)


def send_text(to: str, text: str) -> bool:
    return provider().send_text(to, text)


def display_number() -> str | None:
    """The number people message, for the Account screen: '+14155238886'."""
    return normalize_number(get_settings().twilio_whatsapp_from)
