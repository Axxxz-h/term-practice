import time

from app.core.security import token_digest
from app.domain.auth import AuthToken, User, UserSession
from tests.conftest import register_and_login
from tests.helpers import ASGITestClient


def test_unverified_users_cannot_login_and_session_cookie_is_httponly(app, client) -> None:
    response = client.post(
        "/api/auth/register",
        json={"email": "student@example.edu", "password": "a-strong-password-123"},
    )
    assert response.status_code == 201
    mail = app.state.mailer.messages[-1]
    db = app.state.session_factory()
    user = db.query(User).filter_by(email="student@example.edu").one()
    stored_token = db.query(AuthToken).filter_by(user_id=user.id, purpose="verify_email").one()
    assert user.password_hash.startswith("$argon2id$")
    assert stored_token.token_hash != mail["token"] and len(stored_token.token_hash) == 64
    db.close()

    assert client.post(
        "/api/auth/login",
        json={"email": "student@example.edu", "password": "a-strong-password-123"},
    ).status_code == 403
    assert client.post("/api/auth/verify-email", json={"token": mail["token"]}).status_code == 200

    login = client.post(
        "/api/auth/login",
        json={"email": "student@example.edu", "password": "a-strong-password-123"},
    )
    cookie = login.headers["set-cookie"].lower()
    assert login.status_code == 200
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/courses").status_code == 200
    assert client.post("/api/auth/verify-email", json={"token": mail["token"]}).status_code == 400


def test_course_endpoints_require_a_valid_session(client) -> None:
    assert client.get("/api/courses").status_code == 401
    assert client.post("/api/courses", json={"name": "私有课程"}).status_code == 401


def test_expired_email_verification_token_is_rejected(app, client) -> None:
    response = client.post(
        "/api/auth/register",
        json={"email": "expired-token@example.edu", "password": "a-strong-password-123"},
    )
    assert response.status_code == 201
    token = app.state.mailer.messages[-1]["token"]
    session = app.state.session_factory()
    session.query(AuthToken).filter_by(token_hash=token_digest(token)).update({"expires_at": int(time.time()) - 1})
    session.commit()
    session.close()

    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_wrong_password_and_expired_session_are_rejected(app, client) -> None:
    user_id = register_and_login(client, app, "expired@example.edu")

    assert client.post(
        "/api/auth/login",
        json={"email": "expired@example.edu", "password": "wrong-password-000"},
    ).status_code == 401
    session = app.state.session_factory()
    session.query(UserSession).filter_by(user_id=user_id).update({"expires_at": int(time.time()) - 1})
    session.commit()
    session.close()

    assert client.get("/api/courses").status_code == 401


def test_logout_revokes_session_and_cors_allows_only_configured_web_origin(app, client) -> None:
    register_and_login(client, app, "logout@example.edu")

    preflight = client.request(
        "OPTIONS",
        "/api/courses",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert preflight.headers["access-control-allow-credentials"] == "true"

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/courses").status_code == 401


def test_password_reset_consumes_token_and_revokes_existing_sessions(app, client) -> None:
    register_and_login(client, app, "reset@example.edu")
    assert client.post("/api/auth/password-reset/request", json={"email": "reset@example.edu"}).json() == {
        "status": "accepted"
    }
    token = app.state.mailer.messages[-1]["token"]

    reset = client.post(
        "/api/auth/password-reset/complete",
        json={"token": token, "new_password": "replacement-password-456"},
    )
    assert reset.status_code == 200
    assert client.get("/api/courses").status_code == 401
    assert client.post(
        "/api/auth/password-reset/complete",
        json={"token": token, "new_password": "another-password-789"},
    ).status_code == 400
    assert client.post(
        "/api/auth/login",
        json={"email": "reset@example.edu", "password": "a-strong-password-123"},
    ).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": "reset@example.edu", "password": "replacement-password-456"},
    ).status_code == 200


def test_production_session_cookie_is_secure(app) -> None:
    settings = app.state.settings.model_copy(
        update={
            "environment": "production",
            "session_secret": "production-secret-long-enough-123456789",
            "model_provider": "openai-compatible",
            "model_api_key": "provider-token-for-test-only",
            "model_name": "test-model",
        }
    )
    from app.main import create_app

    production_app = create_app(settings)
    production_app.state.engine.dispose()
    production_app.state.engine = app.state.engine
    production_app.state.session_factory = app.state.session_factory
    production_app.state.mailer = app.state.mailer
    client = ASGITestClient(production_app)
    registration = client.post(
        "/api/auth/register",
        json={"email": "secure@example.edu", "password": "a-strong-password-123"},
    )
    token = production_app.state.mailer.messages[-1]["token"]
    assert registration.status_code == 201
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": "secure@example.edu", "password": "a-strong-password-123"},
    )

    cookie = login.headers["set-cookie"].lower()
    assert login.status_code == 200
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
