import pytest


def register_and_login(client, app, email: str) -> str:
    registration = client.post(
        "/api/auth/register",
        json={"email": email, "password": "a-strong-password-123"},
    )
    assert registration.status_code == 201
    token = app.state.mailer.messages[-1]["token"]
    verification = client.post("/api/auth/verify-email", json={"token": token})
    assert verification.status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "a-strong-password-123"},
    )
    assert login.status_code == 200
    return registration.json()["user_id"]


def _valid_blueprint_payload(target_score: str = "2") -> dict:
    return {
        "target_score": target_score,
        "duration_minutes": 90,
        "rows": [
            {
                "type_name": "单项选择",
                "control": "single_choice",
                "scoring_mode": "automatic",
                "question_count": 1,
                "points_per_question": "2",
                "difficulty_percentages": [60, 30, 10],
            }
        ],
    }


def test_blueprint_versions_save_valid_snapshots_and_invalid_drafts(client, app) -> None:
    owner_id = register_and_login(client, app, "blueprint-owner@example.edu")
    course = client.post("/api/courses", json={"name": "线性代数"}).json()
    path = f"/api/courses/{course['id']}/blueprints"

    valid = client.post(path, json=_valid_blueprint_payload())
    invalid = client.post(path, json=_valid_blueprint_payload(target_score="3"))

    assert valid.status_code == 201
    assert (valid.json()["version"], valid.json()["status"]) == (1, "validated")
    assert valid.json()["validation"]["calculated_total"] == "2"
    assert invalid.status_code == 201
    assert (invalid.json()["version"], invalid.json()["status"]) == (2, "draft")
    assert invalid.json()["validation"]["difference"] == "1"
    assert client.get(f"{path}/latest").json()["version"] == 2
    assert client.get(f"{path}/1").json()["status"] == "validated"

    from app.services.blueprint_service import BlueprintService

    session = app.state.session_factory()
    try:
        eligible = BlueprintService(session).require_validated_version(
            owner_id, course["id"], valid.json()["version"]
        )
    finally:
        session.close()
    assert eligible["status"] == "validated"


def test_fractional_question_counts_are_saved_as_invalid_drafts(client, app) -> None:
    register_and_login(client, app, "blueprint-fraction@example.edu")
    course = client.post("/api/courses", json={"name": "离散数学"}).json()
    payload = _valid_blueprint_payload()
    payload["rows"][0]["question_count"] = 1.5
    response = client.post(f"/api/courses/{course['id']}/blueprints", json=payload)

    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert "rows[0].question_count" in {
        issue["field"] for issue in response.json()["validation"]["errors"]
    }


def test_empty_score_inputs_are_saved_as_invalid_drafts(client, app) -> None:
    register_and_login(client, app, "blueprint-empty@example.edu")
    course = client.post("/api/courses", json={"name": "数理逻辑"}).json()
    payload = _valid_blueprint_payload()
    payload["target_score"] = ""
    payload["rows"][0]["points_per_question"] = ""
    response = client.post(f"/api/courses/{course['id']}/blueprints", json=payload)

    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    fields = {issue["field"] for issue in response.json()["validation"]["errors"]}
    assert {"target_score", "rows[0].points_per_question"} <= fields


def test_blueprints_are_private_and_invalid_versions_cannot_be_required_for_exams(client, app) -> None:
    owner_id = register_and_login(client, app, "blueprint-owner-2@example.edu")
    course = client.post("/api/courses", json={"name": "概率论"}).json()
    path = f"/api/courses/{course['id']}/blueprints"
    draft = client.post(path, json=_valid_blueprint_payload(target_score="3")).json()

    from app.services.blueprint_service import BlueprintService, BlueprintVersionNotValidated

    session = app.state.session_factory()
    try:
        with pytest.raises(BlueprintVersionNotValidated):
            BlueprintService(session).require_validated_version(
                owner_id, course["id"], draft["version"]
            )
    finally:
        session.close()

    other_client = type(client)(app)
    register_and_login(other_client, app, "blueprint-other@example.edu")
    response = other_client.get(f"/api/courses/{course['id']}/blueprints/latest")

    assert response.status_code == 404
