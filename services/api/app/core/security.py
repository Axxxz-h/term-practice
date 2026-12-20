import secrets
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domain.auth import User, UserSession

SESSION_COOKIE = "session"
PASSWORD_HASHER = PasswordHasher(type=Type.ID)

LOCAL_USER_ID = "00000000-0000-0000-0000-000000000001"
LOCAL_USER_EMAIL = "local@term-practice.local"
LOCAL_USER_PASSWORD_PLACEHOLDER = "!local-user-without-password"


@dataclass(frozen=True)
class UserPrincipal:
    id: str
    email: str


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash or password_hash.startswith("!"):
        return False
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def current_time() -> int:
    return int(time.time())


def is_legacy_owner(user: User | None) -> bool:
    return bool(
        user is not None
        and user.id == LOCAL_USER_ID
        and user.password_hash == LOCAL_USER_PASSWORD_PLACEHOLDER
    )


def ensure_local_user(db: Session) -> User:
    """Return the historical built-in local owner row, creating it on first use.

    The row is created with a non-verifiable placeholder password so the first
    real account can claim existing local courses instead of losing them.
    """
    user = db.get(User, LOCAL_USER_ID)
    if user is not None:
        return user
    now = int(time.time())
    user = User(
        id=LOCAL_USER_ID,
        email=LOCAL_USER_EMAIL,
        password_hash=LOCAL_USER_PASSWORD_PLACEHOLDER,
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


def legacy_claim_available(db: Session) -> bool:
    return is_legacy_owner(db.get(User, LOCAL_USER_ID))


def user_from_request(request: Request, db: Session) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_digest(token),
            UserSession.expires_at > current_time(),
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        return None
    user = db.get(User, session.user_id)
    if user is None or not user.is_verified:
        return None
    return user


def get_optional_user(
    request: Request, db: Annotated[Session, Depends(get_db)]
) -> UserPrincipal | None:
    user = user_from_request(request, db)
    return UserPrincipal(id=user.id, email=user.email) if user is not None else None


def get_current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserPrincipal:
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="请先登录后再继续。",
        )
    return UserPrincipal(id=user.id, email=user.email)