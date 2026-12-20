from tests.conftest import local_user
from tests.helpers import ASGITestClient


def test_no_account_is_required_to_create_list_and_read_courses(app) -> None:
    local_user(app)
    client_a = ASGITestClient(app)
    client_b = ASGITestClient(app)

    course = client_a.post("/api/courses", json={"name": "数学"}).json()

    assert client_b.get("/api/courses").json() == [course]
    assert client_b.get(f"/api/courses/{course['id']}").status_code == 200
    assert client_b.get("/api/courses/does-not-exist").status_code == 404


def test_account_endpoints_are_removed(app) -> None:
    client = ASGITestClient(app)

    assert client.get("/api/auth/status").status_code == 404
    assert client.get("/api/auth/me").status_code == 404
    for path in (
        "/api/auth/register",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/claim-legacy",
    ):
        assert client.post(path, json={}).status_code == 404


def test_existing_local_courses_are_visible_without_login(app) -> None:
    owner_id = local_user(app)
    session = app.state.session_factory()
    try:
        from app.domain.course import Course

        session.add(Course(user_id=owner_id, name="旧版课程", created_at=1))
        session.commit()
    finally:
        session.close()

    client = ASGITestClient(app)
    courses = client.get("/api/courses").json()
    assert [item["name"] for item in courses] == ["旧版课程"]
    assert client.get(f"/api/courses/{courses[0]['id']}").status_code == 200


def test_delete_revokes_course_access_and_repeated_delete_returns_same_tombstone(app) -> None:
    client = ASGITestClient(app)
    local_user(app)
    course = client.post("/api/courses", json={"name": "数据结构"}).json()

    first = client.delete(f"/api/courses/{course['id']}")
    second = client.delete(f"/api/courses/{course['id']}")

    assert first.status_code == second.status_code == 202
    assert first.json()["deletion_id"] == second.json()["deletion_id"]
    assert client.get(f"/api/courses/{course['id']}").status_code == 404
    assert client.get("/api/courses").json() == []