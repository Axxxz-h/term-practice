from tests.conftest import register_and_login
from tests.helpers import ASGITestClient


def test_users_cannot_read_or_delete_each_others_courses(app) -> None:
    client_a = ASGITestClient(app)
    client_b = ASGITestClient(app)
    register_and_login(client_a, app, "alice@example.edu")
    register_and_login(client_b, app, "bob@example.edu")

    course_a = client_a.post("/api/courses", json={"name": "数学"}).json()
    course_b = client_b.post("/api/courses", json={"name": "物理"}).json()

    assert client_a.get("/api/courses").json() == [course_a]
    assert client_b.get("/api/courses").json() == [course_b]
    assert client_a.get(f"/api/courses/{course_b['id']}").status_code == 404
    assert client_a.delete(f"/api/courses/{course_b['id']}").status_code == 404
    assert client_b.get(f"/api/courses/{course_b['id']}").status_code == 200


def test_delete_revokes_course_access_and_repeated_delete_returns_same_tombstone(app) -> None:
    client = ASGITestClient(app)
    register_and_login(client, app, "carol@example.edu")
    course = client.post("/api/courses", json={"name": "数据结构"}).json()

    first = client.delete(f"/api/courses/{course['id']}")
    second = client.delete(f"/api/courses/{course['id']}")

    assert first.status_code == second.status_code == 202
    assert first.json()["deletion_id"] == second.json()["deletion_id"]
    assert client.get(f"/api/courses/{course['id']}").status_code == 404
    assert client.get("/api/courses").json() == []
