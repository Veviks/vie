from datetime import datetime

from pydantic import BaseModel


class WhatsAppStatus(BaseModel):
    available: bool  # the server has a WhatsApp number set up
    connected: bool
    number: str | None  # the user's linked number
    vie_number: str | None  # the number to message


class WhatsAppCode(BaseModel):
    code: str
    expires_at: datetime
    vie_number: str | None
    link: str | None  # opens WhatsApp with the code typed in
