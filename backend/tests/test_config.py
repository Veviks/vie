import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services import crypto


def test_railway_url_gets_psycopg_driver() -> None:
    settings = Settings(database_url="postgresql://u:p@host:5432/railway")
    assert settings.database_url == "postgresql+psycopg://u:p@host:5432/railway"


def test_production_refuses_dev_secrets() -> None:
    with pytest.raises(ValidationError, match="SESSION_SECRET, TOKEN_ENCRYPTION_KEY"):
        Settings(railway_environment="production")


def test_dev_encryption_key_round_trips() -> None:
    assert crypto.decrypt(crypto.encrypt("hello")) == "hello"
