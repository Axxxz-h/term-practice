import logging
import time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, new_opaque_token, token_digest, verify_password
from app.core.settings import Settings
from app.domain.auth import AuthToken, User, UserSession
from app.services.email_service import EmailDeliveryError, Mailer

logger = logging.getLogger(__name__)


class AuthFailure(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class AuthService:
    def __init__(self, db: Session, settings: Settings, mailer: Mailer) -> None:
        self.db = db
        self.settings = settings
        self.mailer = mailer

    def register(self, email: str, password: str) -> User:
        normalized_email = email.strip().lower()
        if self.db.query(User.id).filter(User.email == normalized_email).first():
            raise AuthFailure(409, "An account with this email already exists")

        now = int(time.time())
        user = User(email=normalized_email, password_hash=hash_password(password), created_at=now)
        token = new_opaque_token()
        self.db.add(user)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise AuthFailure(409, "An account with this email already exists") from error
        self.db.add(
            AuthToken(
                user_id=user.id,
                purpose="verify_email",
                token_hash=token_digest(token),
                expires_at=now + self.settings.email_verification_ttl_seconds,
                created_at=now,
            )
        )
        try:
            self.mailer.send_verification(user.email, token)
            self.db.commit()
        except EmailDeliveryError as error:
            self.db.rollback()
            raise AuthFailure(503, "Email delivery is temporarily unavailable") from error
        except IntegrityError as error:
            self.db.rollback()
            raise AuthFailure(409, "An account with this email already exists") from error
        self.db.refresh(user)
        return user

    def verify_email(self, token: str) -> None:
        now = int(time.time())
        record = self._valid_token(token, "verify_email", now)
        if record is None:
            raise AuthFailure(400, "Invalid or expired token")
        user = self.db.get(User, record.user_id)
        if user is None:
            raise AuthFailure(400, "Invalid or expired token")
        record.consumed_at = now
        user.is_verified = True
        user.verified_at = now
        self.db.commit()

    def login(self, email: str, password: str) -> tuple[User, str, int]:
        user = self.db.query(User).filter(User.email == email.strip().lower()).first()
        if user is None or not verify_password(password, user.password_hash):
            raise AuthFailure(401, "Email or password is incorrect")
        if not user.is_verified:
            raise AuthFailure(403, "Verify your email before signing in")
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
        self.db.commit()
        return user, token, expires_at

    def logout(self, token: str | None) -> None:
        if token:
            session = self.db.query(UserSession).filter(UserSession.token_hash == token_digest(token)).first()
            if session and session.revoked_at is None:
                session.revoked_at = int(time.time())
                self.db.commit()

    def request_password_reset(self, email: str) -> None:
        normalized_email = email.strip().lower()
        user = self.db.query(User).filter(User.email == normalized_email, User.is_verified.is_(True)).first()
        if user is None:
            return
        now = int(time.time())
        self.db.query(AuthToken).filter(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "password_reset",
            AuthToken.consumed_at.is_(None),
        ).update({AuthToken.consumed_at: now}, synchronize_session=False)
        token = new_opaque_token()
        self.db.add(
            AuthToken(
                user_id=user.id,
                purpose="password_reset",
                token_hash=token_digest(token),
                expires_at=now + self.settings.password_reset_ttl_seconds,
                created_at=now,
            )
        )
        try:
            self.mailer.send_password_reset(user.email, token)
            self.db.commit()
        except EmailDeliveryError:
            self.db.rollback()
            logger.warning("Password reset email delivery failed")

    def complete_password_reset(self, token: str, new_password: str) -> None:
        now = int(time.time())
        record = self._valid_token(token, "password_reset", now)
        if record is None:
            raise AuthFailure(400, "Invalid or expired token")
        user = self.db.get(User, record.user_id)
        if user is None:
            raise AuthFailure(400, "Invalid or expired token")
        user.password_hash = hash_password(new_password)
        self.db.query(AuthToken).filter(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "password_reset",
            AuthToken.consumed_at.is_(None),
        ).update({AuthToken.consumed_at: now}, synchronize_session=False)
        self.db.query(UserSession).filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        ).update({UserSession.revoked_at: now}, synchronize_session=False)
        self.db.commit()

    def _valid_token(self, token: str, purpose: str, now: int) -> AuthToken | None:
        return (
            self.db.query(AuthToken)
            .filter(
                AuthToken.token_hash == token_digest(token),
                AuthToken.purpose == purpose,
                AuthToken.expires_at > now,
                AuthToken.consumed_at.is_(None),
            )
            .with_for_update()
            .first()
        )
