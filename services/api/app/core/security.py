import secrets
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domain.auth import User, UserSession

SESSION_COOKIE = "session"
PASSWORD_HASHER = PasswordHasher(type=Type.ID)


@dataclass(frozen=True)
class UserPrincipal:
    id: str
    email: str


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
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


def get_current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserPrincipal:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    session = (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == token_digest(token),
            UserSession.expires_at > current_time(),
            UserSession.revoked_at.is_(None),
        )
        .first()
    )
    user = db.get(User, session.user_id) if session else None
    if user is None or not user.is_verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return UserPrincipal(id=user.id, email=user.email)
