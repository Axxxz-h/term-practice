from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import SESSION_COOKIE
from app.core.settings import Settings
from app.services.auth_service import AuthFailure, AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class VerifyEmailInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class PasswordResetInput(BaseModel):
    email: EmailStr


class PasswordResetCompleteInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=12, max_length=128)


def _service(request: Request, db: Session) -> AuthService:
    return AuthService(db, request.app.state.settings, request.app.state.mailer)


def _raise_auth_failure(error: AuthFailure) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _secure_cookie(settings: Settings) -> bool:
    return settings.environment.strip().lower() in {"prod", "production"}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: Credentials, request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    try:
        user = _service(request, db).register(str(payload.email), payload.password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    return {"user_id": user.id, "status": "verification_required"}


@router.post("/verify-email")
def verify_email(payload: VerifyEmailInput, request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    try:
        _service(request, db).verify_email(payload.token)
    except AuthFailure as error:
        _raise_auth_failure(error)
    return {"status": "verified"}


@router.post("/login")
def login(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    try:
        user, token, expires_at = _service(request, db).login(str(payload.email), payload.password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    settings: Settings = request.app.state.settings
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.session_ttl_seconds,
        expires=expires_at,
        httponly=True,
        secure=_secure_cookie(settings),
        samesite="lax",
        path="/",
    )
    return {"user_id": user.id, "email": user.email, "status": "authenticated"}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Annotated[Session, Depends(get_db)]) -> Response:
    _service(request, db).logout(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=_secure_cookie(request.app.state.settings),
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: PasswordResetInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    _service(request, db).request_password_reset(str(payload.email))
    return {"status": "accepted"}


@router.post("/password-reset/complete")
def complete_password_reset(
    payload: PasswordResetCompleteInput,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    try:
        _service(request, db).complete_password_reset(payload.token, payload.new_password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    return {"status": "password_reset"}
