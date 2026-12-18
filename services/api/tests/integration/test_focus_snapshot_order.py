from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.domain import (  # noqa: F401
    attempt,
    auth,
    blueprint,
    course,
    deletion,
    exam,
    focus,
    material,
    question,
    review_item,
    source_chunk,
)
from app.domain.auth import User
from app.domain.blueprint import BlueprintVersion
from app.domain.course import Course
from app.domain.material import Material
from app.domain.source_chunk import SourceChunk
from app.services.focus_service import FocusService


def _engine_with_foreign_keys():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def test_focus_flows_flush_points_before_snapshots_with_enforced_foreign_keys() -> None:
    """PostgreSQL enforces the snapshot -> point foreign key; SQLite tests must too."""
    engine = _engine_with_foreign_keys()
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = 1_700_000_000
    try:
        with session_factory() as db:
            db.add(
                User(
                    id="u1",
                    email="u1@example.edu",
                    password_hash="x",
                    is_verified=True,
                    created_at=now,
                    verified_at=now,
                )
            )
            db.flush()
            db.add(Course(id="c1", user_id="u1", name="算法", created_at=now))
            db.flush()
            db.add(
                BlueprintVersion(
                    id="b1",
                    course_id="c1",
                    user_id="u1",
                    version=1,
                    status="validated",
                    payload={"exam_scope": "", "rows": []},
                    validation={},
                    created_at=now,
                )
            )
            db.flush()
            db.add(
                Material(
                    id="m1",
                    user_id="u1",
                    course_id="c1",
                    original_name="a.pdf",
                    normalized_name="a.pdf",
                    format="pdf",
                    content_type="application/pdf",
                    size_bytes=10,
                    sha256="x" * 64,
                    object_key="key",
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.flush()
            db.add(
                SourceChunk(
                    id="11111111-1111-1111-1111-111111111111",
                    material_id="m1",
                    unit_key="page:1",
                    chunk_index=0,
                    text="算法是解决问题的方法。",
                    status="parsed",
                    location={"page": 1},
                    error_codes=[],
                    created_at=now,
                )
            )
            db.commit()

            service = FocusService(db)
            draft = service.extract_focus("u1", "c1", ["m1"], "b1", "")
            assert draft["status"] == "draft"
            assert draft["points"] and draft["points"][0]["evidence"]

            confirmed = service.confirm_focus(
                "u1", "c1", draft["id"], [point["id"] for point in draft["points"]], []
            )
            assert confirmed["status"] == "confirmed"
            assert confirmed["points"][0]["evidence"]
    finally:
        engine.dispose()