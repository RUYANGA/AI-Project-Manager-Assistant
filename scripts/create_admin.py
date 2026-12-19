"""Create the first administrator, or promote an existing user to admin.

Usage:
    python -m scripts.create_admin --email admin@example.com --name "Admin Name"

The password is asked for interactively (or read from the ADMIN_PASSWORD
environment variable), so it never ends up in your shell history.
"""

import argparse
import getpass
import os
import sys

from pydantic import TypeAdapter, ValidationError

from src.core.security import hash_password
from src.db.session import SessionLocal, init_db
from src.user.models import User, UserRole
from src.user.repositories import UserRepository
from src.user.schemas.auth import Password


def read_password() -> str:
    password = os.environ.get("ADMIN_PASSWORD")
    if password:
        return password
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")
    return password


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", help="Full name (required when creating a new user)")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        repo = UserRepository(db)
        user = repo.get_by_email(args.email)

        if user is not None:
            user.role = UserRole.ADMIN
            user.is_active = True
            user.is_verified = True
            repo.save(user)
            print(f"Promoted existing user {user.email} to admin.")
            return

        if not args.name:
            sys.exit("--name is required when creating a new user.")
        try:
            password = TypeAdapter(Password).validate_python(read_password())
        except ValidationError as exc:
            sys.exit(f"Invalid password: {exc.errors()[0]['msg']}")

        user = repo.add(
            User(
                email=args.email.strip().lower(),
                full_name=args.name.strip(),
                hashed_password=hash_password(password),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
        )
        print(f"Created admin {user.email} (id {user.id}).")


if __name__ == "__main__":
    main()
