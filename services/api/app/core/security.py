import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domain.auth import User

LOCAL_USER_ID = "00000000-0000-0000-0000-000000000001"
LOCAL_USER_EMAIL = "local@term-practice.local"


@dataclass(frozen=True)
class UserPrincipal:
    id: str
    email: str


def ensure_local_user(db: Session) -> User:
    """Return the built-in single local owner, creating it on first use.

    Accounts were removed from this local app; every request acts as this one user.
    """
    user = db.get(User, LOCAL_USER_ID)
    if user is not None:
        return user
    now = int(time.time())
    user = User(
        id=LOCAL_USER_ID,
        email=LOCAL_USER_EMAIL,
        password_hash="!local-user-without-password",
        is_verified=True,
        created_at=now,
        verified_at=now,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        user = db.get(User, LOCAL_USER_ID)
        if user is None:
            raise
    return user


def get_current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserPrincipal:
    del request
    user = ensure_local_user(db)
    return UserPrincipal(id=user.id, email=user.email)