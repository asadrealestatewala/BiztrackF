#!/usr/bin/env python3
"""Create or update ONE console owner. Touches no tenants or other data.

Reads CONSOLE_OWNER_EMAIL, CONSOLE_OWNER_USERNAME, CONSOLE_OWNER_PASSWORD from the
environment. Optional: DISABLE_DEFAULT_ADMIN=true deactivates the well-known
default account (superadmin@system.com) from seed.py.
"""
import os
import sys

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

backend_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, backend_dir)
load_dotenv(os.path.join(backend_dir, ".env"))

DEFAULT_EMAIL = "superadmin@system.com"
DEFAULT_PASSWORD = "SuperAdmin@123"


def main():
    email = os.environ.get("CONSOLE_OWNER_EMAIL", "").strip().lower()
    username = os.environ.get("CONSOLE_OWNER_USERNAME", "").strip()
    password = os.environ.get("CONSOLE_OWNER_PASSWORD", "")
    disable_default = os.environ.get("DISABLE_DEFAULT_ADMIN", "").lower() == "true"

    if not email or "@" not in email or not username or len(password) < 12:
        sys.exit("CONSOLE_OWNER_EMAIL, CONSOLE_OWNER_USERNAME and a CONSOLE_OWNER_PASSWORD of 12+ characters are required.")

    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL not found")

    from src.core.auth import get_password_hash, verify_password

    engine = create_engine(url)
    with engine.begin() as conn:
        # Read-only check: is the public default login live?
        default_row = conn.execute(
            text('SELECT id, "hashedPassword", "isActive" FROM users '
                 'WHERE lower(email) = :e AND "userRole" = \'super_admin\' AND tenant_id IS NULL'),
            {"e": DEFAULT_EMAIL},
        ).first()
        if default_row is not None:
            try:
                works = verify_password(DEFAULT_PASSWORD, default_row[1])
            except Exception:
                works = False
            print(f"DEFAULT ACCOUNT {DEFAULT_EMAIL}: exists, active={default_row[2]}, "
                  f"public default password still works={works}")
        else:
            print(f"Default account {DEFAULT_EMAIL}: not present")

        row = conn.execute(
            text('SELECT id, "userRole", tenant_id FROM users WHERE lower(email) = :e'),
            {"e": email},
        ).first()
        name_row = conn.execute(
            text('SELECT id FROM users WHERE "userName" = :u'), {"u": username}
        ).first()

        hashed = get_password_hash(password)
        if row is not None:
            if row[1] != "super_admin" or row[2] is not None:
                sys.exit("That email already belongs to a regular (non-console-owner) user. Nothing changed.")
            conn.execute(
                text('UPDATE users SET "hashedPassword" = :h, "isActive" = true, '
                     '"updatedAt" = NOW() WHERE id = :id'),
                {"h": hashed, "id": row[0]},
            )
            print(f"Updated password for existing console owner {email}.")
        else:
            if name_row is not None:
                sys.exit("That username is already taken. Nothing changed.")
            import uuid
            conn.execute(
                text('INSERT INTO users (id, "tenant_id", "userName", email, "firstName", "lastName", '
                     '"hashedPassword", "userRole", "isActive", "createdAt", "updatedAt") '
                     "VALUES (:id, NULL, :u, :e, 'Platform', 'Owner', :h, 'super_admin', true, NOW(), NOW())"),
                {"id": str(uuid.uuid4()), "u": username, "e": email, "h": hashed},
            )
            print(f"Created console owner {email}.")

        if disable_default and default_row is not None and email != DEFAULT_EMAIL:
            conn.execute(
                text('UPDATE users SET "isActive" = false, "updatedAt" = NOW() WHERE id = :id'),
                {"id": default_row[0]},
            )
            print(f"Deactivated default account {DEFAULT_EMAIL}.")


if __name__ == "__main__":
    main()
