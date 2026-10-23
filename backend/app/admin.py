"""Admin CLI. Vie is invite-only: this is the only way users are created.

python -m app.admin create-user <email> "<name>" [--admin]
python -m app.admin list-users
python -m app.admin disable-user <email>
python -m app.admin enable-user <email>
python -m app.admin rotate-token-key
"""

import argparse
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import OAuthToken
from app.services import crypto, money, users


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin", description="Manage Vie users.")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-user", help="Invite someone")
    create.add_argument("email")
    create.add_argument("name")
    create.add_argument("--admin", action="store_true", help="Make them an admin")

    commands.add_parser("list-users", help="Show everyone on the list")
    commands.add_parser(
        "rotate-token-key", help="Re-encrypt stored Google tokens with the newest key"
    )

    for name, help_text in (
        ("disable-user", "Block sign-in"),
        ("enable-user", "Allow again"),
        ("seed-categories", "Add the starter categories, with no budgets yet"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("email")

    args = parser.parse_args(argv)
    with SessionLocal() as db:
        try:
            if args.command == "create-user":
                user = users.create_user(db, args.email, args.name, is_admin=args.admin)
                role = "admin" if user.is_admin else "user"
                print(f"Added {user.email} ({user.name}) as {role}, id {user.id}.")
            elif args.command == "list-users":
                rows = users.list_users(db)
                if not rows:
                    print("No users yet.")
                for u in rows:
                    flags = ", ".join(
                        f for f, on in (("admin", u.is_admin), ("disabled", not u.is_active)) if on
                    )
                    print(f"{u.id:>4}  {u.email:<36} {u.name}" + (f"  [{flags}]" if flags else ""))
            elif args.command == "rotate-token-key":
                rows = db.scalars(select(OAuthToken)).all()
                for row in rows:
                    row.encrypted_refresh_token = crypto.rotate(row.encrypted_refresh_token)
                db.commit()
                print(f"Re-encrypted {len(rows)} stored Google tokens with the newest key.")
            elif args.command == "seed-categories":
                user = users.get_by_email(db, args.email)
                if user is None:
                    raise users.UserError(f"No user with email {args.email}.")
                added = money.seed_default_categories(db, user)
                names = ", ".join(c.name for c in added) or "nothing new"
                print(f"Added to {user.email}: {names}.")
            else:
                active = args.command == "enable-user"
                user = users.set_active(db, args.email, active=active)
                state = "enabled" if active else "disabled and signed out everywhere"
                print(f"{user.email} is {state}.")
        except users.UserError as exc:
            print(exc, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
