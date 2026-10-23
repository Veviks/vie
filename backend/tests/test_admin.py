from typing import Any

import pytest
from sqlalchemy import select

from app.admin import main
from app.services import users


def test_create_list_disable(capsys: pytest.CaptureFixture[str], db: Any) -> None:
    assert main(["create-user", "Eva@Example.com", "Eva", "--admin"]) == 0
    assert "Added eva@example.com (Eva) as admin" in capsys.readouterr().out

    assert main(["create-user", "eva@example.com", "Eva again"]) == 1
    assert "already on the list" in capsys.readouterr().err

    main(["list-users"])
    assert "eva@example.com" in capsys.readouterr().out

    assert main(["disable-user", "eva@example.com"]) == 0
    db.expire_all()
    assert users.get_by_email(db, "eva@example.com").is_active is False

    assert main(["disable-user", "nobody@example.com"]) == 1


def test_create_user_also_creates_settings(db: Any) -> None:
    user = users.create_user(db, "eva@example.com", "Eva")
    assert user.settings is not None


def test_seed_categories(capsys: pytest.CaptureFixture[str], db: Any) -> None:
    main(["create-user", "eva@example.com", "Eva"])
    assert main(["seed-categories", "eva@example.com"]) == 0
    assert "Eating out, Groceries, Coffee and cafés, Transport, Shopping" in capsys.readouterr().out
    main(["seed-categories", "eva@example.com"])
    assert "nothing new" in capsys.readouterr().out
    assert main(["seed-categories", "nobody@example.com"]) == 1


def test_rotate_token_key(db: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    from cryptography.fernet import Fernet

    from app.config import get_settings
    from app.models import OAuthToken
    from app.services import crypto
    from tests.conftest import make_user

    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "token_encryption_key", old)
    user, _ = make_user(db, "eva@example.com", "Eva")
    db.add(
        OAuthToken(
            user_id=user.id,
            provider="google",
            encrypted_refresh_token=crypto.encrypt("refresh-eva"),
            scopes="openid",
        )
    )
    db.commit()

    # During the swap both keys are set, newest first; old tokens still decrypt.
    monkeypatch.setattr(get_settings(), "token_encryption_key", f"{new}, {old}")
    assert main(["rotate-token-key"]) == 0
    assert "Re-encrypted 1 stored Google tokens" in capsys.readouterr().out

    # After the old key is removed, the token still works.
    monkeypatch.setattr(get_settings(), "token_encryption_key", new)
    db.expire_all()
    token = db.scalar(select(OAuthToken.encrypted_refresh_token))
    assert crypto.decrypt(token) == "refresh-eva"
