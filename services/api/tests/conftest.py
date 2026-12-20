import time
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.security import ensure_local_user, token_digest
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
from app.domain.auth import UserSession
from app.main import create_app
from app.repos.question_report_repo import QuestionReportRepository
from app.services.exam_builder import ExamBuilder
from app.services.model_provider import UnavailableModelProvider
from tests.helpers import ASGITestClient


@pytest.fixture(autouse=True)
def _isolate_tests_from_local_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep developer .env model settings from changing deterministic test defaults."""
    defaults = {
        "MODEL_PROVIDER": "fake",
        "MODEL_BASE_URL": "https://api.openai.com/v1",
        "MODEL_PROXY_URL": "",
        "MODEL_API_KEY": "",
        "MODEL_NAME": "",
        "MODEL_PROVIDER_LABEL": "管理员配置的模型服务",
        "MODEL_DATA_EXTERNAL": "true",
        "MODEL_TIMEOUT_SECONDS": "120",
        "MODEL_CONNECT_TIMEOUT_SECONDS": "10",
    }
    for name, value in defaults.items():
        monkeypatch.setenv(name, value)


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
    yield application
    engine.dispose()


@pytest.fixture
def client(app) -> Iterator[ASGITestClient]:
    user_id = local_user(app)
    session = app.state.session_factory()
    try:
        raw_token = f"test-session-{user_id}"
        now = int(time.time())
        session.add(
            UserSession(
                user_id=user_id,
                token_hash=token_digest(raw_token),
                expires_at=now + 3600,
                created_at=now,
            )
        )
        session.commit()
    finally:
        session.close()
    test_client = ASGITestClient(app)
    test_client.cookies.set("session", raw_token)
    yield test_client


def local_user(app) -> str:
    """Return the historical local owner id, creating the row like the app does."""
    session = app.state.session_factory()
    try:
        return ensure_local_user(session).id
    finally:
        session.close()