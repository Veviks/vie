from app.config import Settings


def test_railway_url_gets_psycopg_driver() -> None:
    settings = Settings(database_url="postgresql://u:p@host:5432/railway")
    assert settings.database_url == "postgresql+psycopg://u:p@host:5432/railway"
