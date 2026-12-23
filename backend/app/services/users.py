from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import User, UserSettings
from app.services.sessions import revoke_all


class UserError(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_by_email(db: DbSession, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def create_user(db: DbSession, email: str, name: str, *, is_admin: bool = False) -> User:
    email = normalize_email(email)
    if "@" not in email:
        raise UserError(f"'{email}' doesn't look like an email address.")
    if get_by_email(db, email):
        raise UserError(f"{email} is already on the list.")
    user = User(email=email, name=name.strip(), is_admin=is_admin)
    user.settings = UserSettings()
    db.add(user)
    db.commit()
    return user


def list_users(db: DbSession) -> list[User]:
    """Everyone invited; demo accounts aren't people."""
    return list(db.scalars(select(User).where(User.demo_expires_at.is_(None)).order_by(User.id)))


def set_active(db: DbSession, email: str, *, active: bool) -> User:
    user = get_by_email(db, email)
    if user is None:
        raise UserError(f"No user with email {normalize_email(email)}.")
    user.is_active = active
    if not active:
        # Disabling signs the user out everywhere.
        revoke_all(db, user.id)
    db.commit()
    return user
