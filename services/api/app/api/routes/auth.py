from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    SESSION_COOKIE,
    UserPrincipal,
    get_current_user,
    get_optional_user,
    legacy_claim_available,
)
from app.core.settings import Settings
from app.services.auth_service import AuthFailure, AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)


class AuthUserOutput(BaseModel):
    id: str
    email: str


def _service(request: Request, db: Session) -> AuthService:
    return AuthService(db, request.app.state.settings)


def _raise_auth_failure(error: AuthFailure) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _secure_cookie(settings: Settings) -> bool:
    if settings.session_cookie_secure is not None:
        return settings.session_cookie_secure
    origins = settings.web_origins
    return bool(origins) and all(origin.startswith("https://") for origin in origins)


def _same_site(settings: Settings) -> str:
    value = settings.session_cookie_samesite.strip().lower()
    return value if value in {"lax", "strict", "none"} else "lax"


def _can_claim_legacy(request: Request) -> bool:
    settings: Settings = request.app.state.settings
    if settings.legacy_claim_allow_remote:
        return True
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "localhost", "testclient"}


def _set_session_cookie(response: Response, settings: Settings, token: str, expires_at: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.session_ttl_seconds,
        expires=expires_at,
        httponly=True,
        secure=_secure_cookie(settings),
        samesite=_same_site(settings),
        path="/",
    )


def _auth_payload(user: UserPrincipal) -> dict:
    return {"id": user.id, "email": user.email}


@router.get("/status")
def auth_status(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[UserPrincipal | None, Depends(get_optional_user)],
) -> dict:
    return {
        "authenticated": user is not None,
        "user": _auth_payload(user) if user is not None else None,
        "needs_legacy_claim": legacy_claim_available(db),
        "can_claim_legacy": legacy_claim_available(db) and _can_claim_legacy(request),
    }


@router.get("/me", response_model=AuthUserOutput)
def me(user: Annotated[UserPrincipal, Depends(get_current_user)]) -> dict:
    return _auth_payload(user)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        user, token, expires_at = _service(request, db).register(payload.email, payload.password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    settings: Settings = request.app.state.settings
    _set_session_cookie(response, settings, token, expires_at)
    return {"user": {"id": user.id, "email": user.email}, "status": "authenticated"}


@router.post("/claim-legacy")
def claim_legacy(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if not _can_claim_legacy(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="为避免旧数据被他人认领，请由原使用者在部署本机打开页面完成认领。",
        )
    try:
        user, token, expires_at = _service(request, db).claim_legacy(payload.email, payload.password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    settings: Settings = request.app.state.settings
    _set_session_cookie(response, settings, token, expires_at)
    return {"user": {"id": user.id, "email": user.email}, "status": "authenticated"}


@router.post("/login")
def login(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        user, token, expires_at = _service(request, db).login(payload.email, payload.password)
    except AuthFailure as error:
        _raise_auth_failure(error)
    settings: Settings = request.app.state.settings
    _set_session_cookie(response, settings, token, expires_at)
    return {"user": {"id": user.id, "email": user.email}, "status": "authenticated"}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    _service(request, db).logout(request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=_secure_cookie(request.app.state.settings),
        samesite=_same_site(request.app.state.settings),
    )
    return response