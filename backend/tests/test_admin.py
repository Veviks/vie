from typing import Any

import pytest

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
