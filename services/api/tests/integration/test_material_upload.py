from sqlalchemy import select

from app.domain.material import Material, MaterialParseJob
from app.domain.source_chunk import ParserErrorCode
from app.jobs.parse_material import PARSERS, run_material_job
from app.services.parsers.common import ParsedSourceUnit
from tests.conftest import local_user


class FakeObjectStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, key: str, body: bytes, content_type: str) -> None:
        self.objects[key] = body

    def get_object(self, key: str) -> bytes:
        return self.objects[key]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)


class FakeTaskQueue:
    def __init__(self) -> None:
        self.material_ids: list[str] = []

    def enqueue(self, material_id: str) -> None:
        self.material_ids.append(material_id)

    def clear_dispatch(self, material_id: str) -> None:
        pass


def _create_course(client, name: str = "线性代数") -> str:
    response = client.post("/api/courses", json={"name": name})
    assert response.status_code == 201
    return response.json()["id"]


def _upload(client, course_id: str, filename: str = "week-1.pdf", content: bytes = b"%PDF fake"):
    return client.post(
        f"/api/courses/{course_id}/materials",
        files={"file": (filename, content, "application/octet-stream")},
    )


def test_upload_queues_private_material_and_exposes_parse_state(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    user_id = local_user(app)
    course_id = _create_course(client)

    response = _upload(client, course_id)

    assert response.status_code == 202
    material = response.json()
    assert material["status"] == "queued"
    assert material["version"] == 1
    assert material["original_name"] == "week-1.pdf"
    assert len(app.state.object_store.objects) == 1
    assert next(iter(app.state.object_store.objects)).startswith(
        f"users/{user_id}/courses/{course_id}/materials/{material['id']}/"
    )
    assert app.state.material_queue.material_ids == [material["id"]]
    assert client.get(f"/api/materials/{material['id']}").json()["coverage"]["total_units"] == 0


def test_external_model_data_processing_is_publicly_disclosed_and_upload_requires_consent(
    app, client
) -> None:
    app.state.settings.model_provider = "openai-compatible"
    app.state.settings.model_api_key = "provider-secret-must-not-be-public"
    app.state.settings.model_name = "test-model"
    app.state.settings.model_provider_label = "校方配置的模型服务"
    app.state.settings.model_data_external = True
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)

    policy = client.get("/api/config/data-processing")
    assert policy.status_code == 200
    assert policy.json()["external_model_processing"] is True
    assert policy.json()["provider_label"] == "校方配置的模型服务"
    assert policy.json()["notice_version"].startswith("model-processing-v1-")
    assert "provider-secret-must-not-be-public" not in policy.text

    missing_consent = _upload(client, course_id)
    assert missing_consent.status_code == 428
    assert not app.state.object_store.objects
    assert not app.state.material_queue.material_ids

    stale_notice_upload = client.post(
        f"/api/courses/{course_id}/materials",
        headers={"X-Model-Data-Consent": policy.json()["notice_version"]},
        files={"file": ("week-1.pdf", b"%PDF stale notice", "application/pdf")},
    )
    assert stale_notice_upload.status_code == 202

    app.state.settings.model_provider_label = "更新后的模型服务"
    app.state.settings.model_base_url = "https://new-provider.example/v1"
    current_policy = client.get("/api/config/data-processing")
    assert current_policy.json()["notice_version"] != policy.json()["notice_version"]

    stale_upload_id = stale_notice_upload.json()["id"]
    listed = client.get(f"/api/courses/{course_id}/materials").json()
    assert next(item for item in listed if item["id"] == stale_upload_id)["needs_model_consent"] is True
    assert client.post(f"/api/materials/{stale_upload_id}/consent").status_code == 428
    reconsented = client.post(
        f"/api/materials/{stale_upload_id}/consent",
        headers={"X-Model-Data-Consent": current_policy.json()["notice_version"]},
    )
    assert reconsented.status_code == 200
    assert reconsented.json()["needs_model_consent"] is False

    stale_consent = client.post(
        f"/api/courses/{course_id}/materials",
        headers={"X-Model-Data-Consent": policy.json()["notice_version"]},
        files={"file": ("stale.pdf", b"%PDF stale", "application/pdf")},
    )
    assert stale_consent.status_code == 428

    accepted = client.post(
        f"/api/courses/{course_id}/materials",
        headers={"X-Model-Data-Consent": current_policy.json()["notice_version"]},
        files={"file": ("week-1.pdf", b"%PDF fake", "application/pdf")},
    )
    assert accepted.status_code == 202
    with app.state.session_factory() as db:
        material = db.get(Material, accepted.json()["id"])
        assert material.model_processing_provider_label == "更新后的模型服务"
        assert material.model_processing_notice_version == current_policy.json()["notice_version"]
        assert material.model_processing_consented_at is not None


def test_upload_rejects_unsupported_extension_and_file_over_30_mib(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)

    unsupported = _upload(client, course_id, "week-1.ppt")
    oversized = _upload(client, course_id, "week-2.pdf", b"x" * (30 * 1024 * 1024 + 1))

    assert unsupported.status_code == 422
    assert oversized.status_code == 413
    assert not app.state.object_store.objects
    assert not app.state.material_queue.material_ids


def test_same_filename_creates_a_version_and_current_course_quota_is_enforced(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    app.state.settings.course_max_material_count = 3
    local_user(app)
    course_id = _create_course(client)

    first = _upload(client, course_id).json()
    second = _upload(client, course_id, content=b"%PDF second").json()
    assert second["version"] == 2
    assert first["id"] != second["id"]
    assert len(app.state.object_store.objects) == 2

    for index in range(2):
        result = _upload(client, course_id, f"lecture-{index}.pdf", b"%PDF x")
        assert result.status_code == 202
    overflow = _upload(client, course_id, "overflow.pdf", b"%PDF x")
    assert overflow.status_code == 409
    assert "重新上传同名课件" in overflow.json()["detail"] or "同名课件" in overflow.json()["detail"]

    # Re-uploading an existing current file replaces it instead of consuming a new slot.
    replacement = _upload(client, course_id, "lecture-0.pdf", b"%PDF replaced")
    assert replacement.status_code == 202
    assert replacement.json()["version"] == 2


def test_retry_requeues_only_failed_work_and_cancel_is_terminal(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]

    with app.state.session_factory() as db:
        job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
        assert job is not None
        job.status = "failed"
        db.scalar(select(Material).where(Material.id == material_id)).status = "failed"
        db.commit()

    retried = client.post(f"/api/materials/{material_id}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert app.state.material_queue.material_ids == [material_id, material_id]

    canceled = client.post(f"/api/materials/{material_id}/cancel")
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "canceled"
    assert client.post(f"/api/materials/{material_id}/retry").status_code == 409


def test_reparse_replaces_chunks_with_current_parser_output(app, client, monkeypatch) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]

    assert client.post(f"/api/materials/{material_id}/reparse").status_code == 409

    version = {"value": "old parser output"}
    monkeypatch.setitem(
        PARSERS,
        "pdf",
        lambda _content: [ParsedSourceUnit("page:1", version["value"], {"page": 1}, "parsed")],
    )
    assert run_material_job(app.state.session_factory, app.state.object_store, material_id)

    version["value"] = "OCR upgraded output"
    reparsed = client.post(f"/api/materials/{material_id}/reparse")
    assert reparsed.status_code == 202
    assert reparsed.json()["status"] == "queued"
    assert reparsed.json()["coverage"]["total_units"] == 0
    assert app.state.material_queue.material_ids == [material_id, material_id]

    assert run_material_job(app.state.session_factory, app.state.object_store, material_id)
    detail = client.get(f"/api/materials/{material_id}").json()
    assert detail["status"] == "completed"
    assert [chunk["text"] for chunk in detail["source_chunks"]] == ["OCR upgraded output"]


def test_upload_accepts_standalone_png_and_ocrs_it(app, client) -> None:
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageFont

    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)

    image = Image.new("RGB", (1200, 260), "white")
    ImageDraw.Draw(image).text(
        (50, 90),
        "Screenshot note: BFS visits level by level",
        fill="black",
        font=ImageFont.load_default(size=44),
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    uploaded = _upload(client, course_id, "lecture-screenshot.png", buffer.getvalue())
    assert uploaded.status_code == 202
    material = uploaded.json()
    assert material["format"] == "image"

    assert run_material_job(app.state.session_factory, app.state.object_store, material["id"])
    detail = client.get(f"/api/materials/{material['id']}").json()
    assert detail["status"] == "completed"
    assert "BFS visits level by level" in detail["source_chunks"][0]["text"]
    assert detail["source_chunks"][0]["location"]["image"] is True


def test_course_total_size_quota_is_checked_before_object_storage(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    app.state.settings.course_max_material_bytes = 10
    local_user(app)
    course_id = _create_course(client)

    assert _upload(client, course_id, "one.pdf", b"123456").status_code == 202
    overflow = _upload(client, course_id, "two.pdf", b"12345")

    assert overflow.status_code == 409
    assert len(app.state.object_store.objects) == 1


def test_student_transcription_closes_gap_only_after_explicit_confirmation(app, client, monkeypatch) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]

    def parser(_content: bytes) -> list[ParsedSourceUnit]:
        return [
            ParsedSourceUnit(
                "page:1",
                "",
                {"page": 1},
                "needs_confirmation",
                (ParserErrorCode.UNREADABLE_IMAGE.value,),
            )
        ]

    monkeypatch.setitem(PARSERS, "pdf", parser)
    run_material_job(app.state.session_factory, app.state.object_store, material_id)
    before = client.get(f"/api/materials/{material_id}").json()
    chunk = before["source_chunks"][0]

    unconfirmed = client.post(
        f"/api/materials/{material_id}/chunks/{chunk['id']}/transcription",
        json={"text": "图片中的公式是 A = B", "confirmed": False},
    )
    assert unconfirmed.status_code == 422
    confirmed = client.post(
        f"/api/materials/{material_id}/chunks/{chunk['id']}/transcription",
        json={"text": "图片中的公式是 A = B", "confirmed": True},
    )

    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "transcribed"
    assert confirmed.json()["user_transcription"] == "图片中的公式是 A = B"
    after = client.get(f"/api/materials/{material_id}").json()
    assert after["status"] == "completed"
    assert after["coverage"]["parsed_units"] == 1
    assert after["coverage"]["needs_confirmation_units"] == 0


def test_removing_current_version_restores_previous_material_version(app, client) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    first = _upload(client, course_id, content=b"%PDF first").json()
    current = _upload(client, course_id, content=b"%PDF current").json()

    removed = client.delete(f"/api/materials/{current['id']}")

    assert removed.status_code == 200
    assert removed.json() == {"removed": True, "restored_version": 1}
    assert client.get(f"/api/materials/{current['id']}").status_code == 404
    listed = client.get(f"/api/courses/{course_id}/materials").json()
    assert [item["id"] for item in listed] == [first["id"]]
    assert listed[0]["is_current"] is True
    assert len(app.state.object_store.objects) == 1


def test_worker_retry_resumes_failed_units_and_keeps_completed_checkpoints(app, client, monkeypatch) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]
    attempts = 0

    def parser(_content: bytes) -> list[ParsedSourceUnit]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return [
                ParsedSourceUnit("page:1", "original text", {"page": 1}, "parsed"),
                ParsedSourceUnit(
                    "page:2",
                    "",
                    {"page": 2},
                    "failed",
                    (ParserErrorCode.UNIT_PARSE_FAILED.value,),
                ),
            ]
        return [
            ParsedSourceUnit("page:1", "changed text", {"page": 1}, "parsed"),
            ParsedSourceUnit("page:2", "recovered text", {"page": 2}, "parsed"),
        ]

    monkeypatch.setitem(PARSERS, "pdf", parser)
    assert run_material_job(app.state.session_factory, app.state.object_store, material_id)
    assert client.get(f"/api/materials/{material_id}").json()["status"] == "partial"
    assert client.post(f"/api/materials/{material_id}/retry").status_code == 202
    assert run_material_job(app.state.session_factory, app.state.object_store, material_id)

    detail = client.get(f"/api/materials/{material_id}").json()
    assert detail["status"] == "completed"
    assert detail["coverage"] == {
        "total_units": 2,
        "parsed_units": 2,
        "needs_confirmation_units": 0,
        "failed_units": 0,
        "percent": 100,
    }
    assert {chunk["unit_key"]: chunk["text"] for chunk in detail["source_chunks"]} == {
        "page:1": "original text",
        "page:2": "recovered text",
    }


def test_canceled_job_is_not_processed_by_worker(app, client, monkeypatch) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]

    assert client.post(f"/api/materials/{material_id}/cancel").json()["status"] == "canceled"
    called = False

    def parser(_content: bytes) -> list[ParsedSourceUnit]:
        nonlocal called
        called = True
        return []

    monkeypatch.setitem(PARSERS, "pdf", parser)
    assert not run_material_job(app.state.session_factory, app.state.object_store, material_id)
    assert not called
    assert client.get(f"/api/materials/{material_id}").json()["source_chunks"] == []


def test_timeout_marks_remaining_units_and_retry_resumes_them(app, client, monkeypatch) -> None:
    app.state.object_store = FakeObjectStore()
    app.state.material_queue = FakeTaskQueue()
    local_user(app)
    course_id = _create_course(client)
    material_id = _upload(client, course_id).json()["id"]
    parsed_units = [
        ParsedSourceUnit("page:1", "first", {"page": 1}, "parsed"),
        ParsedSourceUnit("page:2", "second", {"page": 2}, "parsed"),
    ]
    monkeypatch.setitem(PARSERS, "pdf", lambda _content: parsed_units)

    assert run_material_job(app.state.session_factory, app.state.object_store, material_id, timeout_seconds=0)
    timed_out = client.get(f"/api/materials/{material_id}").json()
    assert timed_out["status"] == "partial"
    assert timed_out["coverage"]["failed_units"] == 2
    assert all(chunk["error_codes"] == [ParserErrorCode.PARSE_TIMEOUT.value] for chunk in timed_out["gaps"])

    assert client.post(f"/api/materials/{material_id}/retry").status_code == 202
    assert run_material_job(app.state.session_factory, app.state.object_store, material_id)
    resumed = client.get(f"/api/materials/{material_id}").json()
    assert resumed["status"] == "completed"
    assert {chunk["text"] for chunk in resumed["source_chunks"]} == {"first", "second"}
