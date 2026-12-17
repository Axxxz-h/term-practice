from app.domain.auth import User
from app.domain.deletion import DeletionOutbox
from app.services.course_service import CourseService


def test_course_service_scopes_owned_courses_and_makes_delete_idempotent(app) -> None:
    session = app.state.session_factory()
    owner = User(email="owner@example.edu", password_hash="test-hash", created_at=1)
    other = User(email="other@example.edu", password_hash="test-hash", created_at=1)
    session.add_all([owner, other])
    session.commit()
    service = CourseService(session)

    created = service.create(owner.id, "线性代数")

    assert service.get_owned(owner.id, created.id).name == "线性代数"
    assert service.get_owned(other.id, created.id) is None

    first = service.delete(owner.id, created.id)
    second = service.delete(owner.id, created.id)

    assert first.id == second.id
    assert service.get_owned(owner.id, created.id) is None
    assert session.query(DeletionOutbox).filter_by(deletion_id=first.id).one().state == "pending"
    session.close()
