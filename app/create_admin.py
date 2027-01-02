"""Create an administrator, or make an existing user one:  python -m app.create_admin EMAIL"""
import getpass
import sys

from sqlalchemy import select

from app.api.auth import Registration, normalize_email
from app.core.security import hash_password
from app.db.models import User
from app.db.session import migrate_if_local, new_session


def create_admin(email: str, ask_password=getpass.getpass) -> str:
    email = normalize_email(email)
    migrate_if_local()
    with new_session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            new = Registration(email=email, password=ask_password("Password (at least 12 characters): "))
            db.add(User(email=new.email, password_hash=hash_password(new.password), role="admin"))
            message = f"Created administrator {email}"
        else:
            user.role = "admin"
            message = f"{email} is now an administrator"
        db.commit()
    return message


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        print(create_admin(sys.argv[1]))
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
