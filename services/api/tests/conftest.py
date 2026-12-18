from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.settings import Settings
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
from app.main import create_app
from app.repos.question_report_repo import QuestionReportRepository
from app.services.exam_builder import ExamBuilder
from app.services.model_provider import UnavailableModelProvider
from tests.helpers import ASGITestClient


class FakeMailer:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send_verification(self, email: str, token: str) -> None:
        self.messages.append({"kind": "verification", "email": email, "token": token})

    def send_password_reset(self, email: str, token: str) -> None:
        self.messages.append({"kind": "password_reset", "email": email, "token": token})


@pytest.fixture
def app() -> Iterator:
    settings = Settings(
        database_url="sqlite+pysqlite://",
        environment="test",
        session_secret="test-session-secret-that-is-long-enough-123",
    )
    application = create_app(settings)
    engine = create_engine(
        settings.database_url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    application.state.engine.dispose()
    application.state.engine = engine
    application.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    application.state.model_provider = UnavailableModelProvider()
    application.state.exam_builder = ExamBuilder(
        application.state.session_factory,
        lambda: application.state.model_provider,
        report_lookup=QuestionReportRepository(application.state.session_factory),
    )
    Base.metadata.create_all(engine)
    application.state.mailer = FakeMailer()
    yield application
    engine.dispose()


@pytest.fixture
def client(app) -> Iterator[ASGITestClient]:
    yield ASGITestClient(app)


def register_and_login(client: ASGITestClient, app, email: str) -> str:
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
