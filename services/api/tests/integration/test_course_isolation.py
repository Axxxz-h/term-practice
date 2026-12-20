from tests.conftest import local_user
from tests.helpers import ASGITestClient


def register(app, email: str, password: str = "study-pass-123") -> ASGITestClient:
    client = ASGITestClient(app)
    response = client.post("/api/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return client


def test_course_endpoints_require_login(app) -> None:
    anonymous = ASGITestClient(app)

    assert anonymous.get("/api/courses").status_code == 401
    assert anonymous.post("/api/courses", json={"name": "数学"}).status_code == 401
    assert anonymous.get("/api/auth/me").status_code == 401


def test_two_accounts_have_isolated_courses(app) -> None:
    client_a = register(app, "alice@example.com")
    client_b = register(app, "bob@example.com")

    course = client_a.post("/api/courses", json={"name": "数学"}).json()

    assert client_a.get("/api/courses").json() == [course]
    assert client_b.get("/api/courses").json() == []
    assert client_b.get(f"/api/courses/{course['id']}").status_code == 404
    assert client_b.delete(f"/api/courses/{course['id']}").status_code == 404
    assert client_a.get(f"/api/courses/{course['id']}").status_code == 200


def test_register_login_logout_session_lifecycle(app) -> None:
    client = register(app, "Alice@Example.com")
    assert client.get("/api/auth/me").json()["email"] == "alice@example.com"

    duplicate = ASGITestClient(app).post(
        "/api/auth/register",
        json={"email": "alice@example.com", "password": "another-pass-123"},
    )
    assert duplicate.status_code == 409

    anonymous = ASGITestClient(app)
    wrong = anonymous.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrong-password"},
    )
    assert wrong.status_code == 401

    login = anonymous.post(
        "/api/auth/login",
        json={"email": "ALICE@example.com", "password": "study-pass-123"},
    )
    assert login.status_code == 200
    assert anonymous.get("/api/auth/me").status_code == 200

    assert anonymous.post("/api/auth/logout").status_code == 204
    assert anonymous.get("/api/auth/me").status_code == 401
    # The original browser session remains valid when another session logs out.
    assert client.get("/api/auth/me").status_code == 200


def test_password_policy_rejects_short_passwords(app) -> None:
    client = ASGITestClient(app)
    response = client.post(
        "/api/auth/register",
        json={"email": "short@example.com", "password": "1234567"},
    )
    assert response.status_code == 422


def test_first_account_can_claim_existing_local_courses(app) -> None:
    owner_id = local_user(app)
    legacy_client = ASGITestClient(app)
    legacy_client.cookies.set("session", "not-a-real-session")
    session = app.state.session_factory()
    try:
        from app.domain.course import Course

        session.add(Course(user_id=owner_id, name="旧版课程", created_at=1))
        session.commit()
    finally:
        session.close()

    anonymous = ASGITestClient(app)
    status = anonymous.get("/api/auth/status").json()
    assert status["needs_legacy_claim"] is True
    assert status["authenticated"] is False

    claimed = anonymous.post(
        "/api/auth/claim-legacy",
        json={"email": "az@example.com", "password": "claim-pass-123"},
    )
    assert claimed.status_code == 200, claimed.text
    assert [item["name"] for item in anonymous.get("/api/courses").json()] == ["旧版课程"]
    assert anonymous.get("/api/auth/status").json()["needs_legacy_claim"] is False

    second = ASGITestClient(app)
    again = second.post(
        "/api/auth/claim-legacy",
        json={"email": "other@example.com", "password": "claim-pass-123"},
    )
    assert again.status_code == 409

    newcomer = register(app, "new@example.com")
    assert newcomer.get("/api/courses").json() == []
    assert anonymous.get("/api/auth/me").json()["email"] == "az@example.com"


def test_remote_visitor_cannot_claim_legacy_data_by_default(app) -> None:
    local_user(app)
    remote = ASGITestClient(app, client=("203.0.113.10", 50000))

    status = remote.get("/api/auth/status").json()
    assert status["needs_legacy_claim"] is True
    assert status["can_claim_legacy"] is False
    response = remote.post(
        "/api/auth/claim-legacy",
        json={"email": "attacker@example.com", "password": "claim-pass-123"},
    )
    assert response.status_code == 403

    local = ASGITestClient(app)
    assert local.get("/api/auth/status").json()["can_claim_legacy"] is True


def test_delete_revokes_course_access_and_repeated_delete_returns_same_tombstone(app) -> None:
    client = register(app, "delete@example.com")
    course = client.post("/api/courses", json={"name": "数据结构"}).json()

    first = client.delete(f"/api/courses/{course['id']}")
    second = client.delete(f"/api/courses/{course['id']}")

    assert first.status_code == second.status_code == 202
    assert first.json()["deletion_id"] == second.json()["deletion_id"]
    assert client.get(f"/api/courses/{course['id']}").status_code == 404
    assert client.get("/api/courses").json() == []