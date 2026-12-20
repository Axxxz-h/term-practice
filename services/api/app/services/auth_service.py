import re
import time

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    LOCAL_USER_ID,
    hash_password,
    is_legacy_owner,
    new_opaque_token,
    token_digest,
    verify_password,
)
from app.core.settings import Settings
from app.domain.auth import User, UserSession

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


class AuthFailure(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class AuthService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    @staticmethod
    def normalize_email(email: str) -> str:
        normalized = email.strip().casefold()
        if len(normalized) > 320 or not EMAIL_PATTERN.match(normalized):
            raise AuthFailure(422, "请输入有效的邮箱地址。")
        return normalized

    @staticmethod
    def validate_password(password: str) -> str:
        if len(password) < MIN_PASSWORD_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
            raise AuthFailure(422, "密码长度需为 8 到 128 个字符。")
        if password.strip() != password:
            raise AuthFailure(422, "密码首尾不能包含空格。")
        return password

    def _issue_session(self, user: User) -> tuple[str, int]:
        now = int(time.time())
        token = new_opaque_token()
        expires_at = now + self.settings.session_ttl_seconds
        self.db.add(
            UserSession(
                user_id=user.id,
                token_hash=token_digest(token),
                expires_at=expires_at,
                created_at=now,
            )
        )
        return token, expires_at

    def register(self, email: str, password: str) -> tuple[User, str, int]:
        normalized_email = self.normalize_email(email)
        self.validate_password(password)
        existing = self.db.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            raise AuthFailure(409, "该邮箱已注册，请直接登录。")
        now = int(time.time())
        user = User(
            email=normalized_email,
            password_hash=hash_password(password),
            is_verified=True,
            created_at=now,
            verified_at=now,
        )
        self.db.add(user)
        try:
            self.db.flush()
            token, expires_at = self._issue_session(user)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise AuthFailure(409, "该邮箱已注册，请直接登录。") from error
        self.db.refresh(user)
        return user, token, expires_at

    def claim_legacy(self, email: str, password: str) -> tuple[User, str, int]:
        """Turn the historical single local owner into the first real account."""
        normalized_email = self.normalize_email(email)
        self.validate_password(password)
        legacy = self.db.scalar(
            select(User).where(User.id == LOCAL_USER_ID).with_for_update()
        )
        if not is_legacy_owner(legacy):
            raise AuthFailure(409, "本机旧数据已经完成认领，请直接登录或注册新账号。")
        other = self.db.scalar(select(User).where(User.email == normalized_email))
        if other is not None and other.id != LOCAL_USER_ID:
            raise AuthFailure(409, "该邮箱已注册，请直接登录或换一个邮箱认领。")
        now = int(time.time())
        assert legacy is not None
        legacy.email = normalized_email
        legacy.password_hash = hash_password(password)
        legacy.is_verified = True
        legacy.verified_at = legacy.verified_at or now
        try:
            token, expires_at = self._issue_session(legacy)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise AuthFailure(409, "该邮箱已注册，请直接登录或换一个邮箱认领。") from error
        self.db.refresh(legacy)
        return legacy, token, expires_at

    def login(self, email: str, password: str) -> tuple[User, str, int]:
        normalized_email = email.strip().casefold()
        user = self.db.scalar(select(User).where(User.email == normalized_email))
        if user is None or not verify_password(password, user.password_hash):
            raise AuthFailure(401, "邮箱或密码不正确。")
        if not user.is_verified:
            raise AuthFailure(403, "该账号尚未通过验证。")
        try:
            token, expires_at = self._issue_session(user)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise AuthFailure(503, "登录会话创建失败，请稍后重试。") from error
        return user, token, expires_at

    def logout(self, token: str | None) -> None:
        if not token:
            return
        session = self.db.scalar(
            select(UserSession).where(UserSession.token_hash == token_digest(token))
        )
        if session is not None and session.revoked_at is None:
            session.revoked_at = int(time.time())
            self.db.commit()