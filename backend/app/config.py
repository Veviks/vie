from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Development-only fallbacks. Production refuses to start with these (see require_real_secrets).
DEV_SESSION_SECRET = "dev-session-secret-not-for-production"
DEV_TOKEN_ENCRYPTION_KEY = "ZGV2LXRva2VuLWtleS1ub3QtZm9yLXByb2R1Y3Rpb24="


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/vie"
    frontend_url: str = "http://localhost:5173"

    google_client_id: str = ""
    google_client_secret: str = ""
    oauth_redirect_url: str = "http://localhost:8000/api/auth/callback"

    anthropic_api_key: str = ""
    daily_ai_call_limit: int = 60
    # One model per job. Chosen by Eva from the side-by-side test (scripts/compare_models.py):
    # Sonnet sorts as accurately as Opus and keeps Hebrew names; Opus writes the best reactions.
    ai_model_categorize: str = "claude-sonnet-5-5"
    ai_model_reaction: str = "claude-opus-5-5"
    # Pillars and reminders: where writing quality shows most.
    ai_model_pillars: str = "claude-opus-5-5"
    ai_model_reminder: str = "claude-opus-5-5"
    ai_model_tip: str = "claude-opus-5-5"
    ai_model_onboarding: str = "claude-sonnet-5-5"
    ai_model_draft: str = "claude-opus-5-5"
    ai_model_food: str = "claude-sonnet-5-5"
    ai_model_food_photo: str = "claude-opus-5-5"
    # Questions on WhatsApp: Claude looks things up with read-only tools, then answers.
    ai_model_ask: str = "claude-opus-5-5"
    ai_model_mail: str = "claude-sonnet-5-5"
    # "Tell Vie anything" sorts a line into parts; the year's goals are about writing well.
    ai_model_tell: str = "claude-sonnet-5-5"
    ai_model_year: str = "claude-opus-5-5"

    # WhatsApp (services/whatsapp.py). Only "twilio" for now; Meta's Cloud API can be added as
    # another provider behind the same three functions.
    whatsapp_provider: str = "twilio"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""  # e.g. whatsapp:+14155238886 (the sandbox number)

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_contact: str = "mailto:eva.karkar@gmail.com"
    daily_push_cap: int = 8
    scheduler_enabled: bool = True

    session_secret: str = DEV_SESSION_SECRET
    token_encryption_key: str = DEV_TOKEN_ENCRYPTION_KEY
    session_days: int = 60

    # The public demo (services/demo.py). DEMO_ENABLED=false turns it off.
    demo_enabled: bool = True
    demo_hours: int = 24
    demo_max_live: int = 300  # demo accounts at once
    demo_per_visitor_hour: int = 6  # new demos from one address
    demo_max_changes: int = 400  # writes in one demo account

    # Set automatically by Railway on every deploy.
    railway_environment: str | None = None

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Railway provides postgresql://; SQLAlchemy needs the psycopg 3 driver named.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("frontend_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def require_real_secrets(self) -> "Settings":
        if self.is_production:
            missing = [
                name
                for name, value, dev in (
                    ("SESSION_SECRET", self.session_secret, DEV_SESSION_SECRET),
                    ("TOKEN_ENCRYPTION_KEY", self.token_encryption_key, DEV_TOKEN_ENCRYPTION_KEY),
                )
                if value == dev
            ]
            if missing:
                raise ValueError(f"Set {', '.join(missing)} in production.")
        return self

    @property
    def is_production(self) -> bool:
        return self.railway_environment is not None

    @property
    def push_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    @property
    def whatsapp_configured(self) -> bool:
        return bool(
            self.twilio_account_sid and self.twilio_auth_token and self.twilio_whatsapp_from
        )

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
