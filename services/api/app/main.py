from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api.router import router
from app.core.database import create_database_engine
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
from app.jobs.exam_queue import RedisExamQueue
from app.jobs.material_queue import RedisMaterialQueue
from app.repos.question_report_repo import QuestionReportRepository
from app.services.email_service import EmailService
from app.services.exam_builder import ExamBuilder
from app.services.model_provider import FakeModelProvider, UnavailableModelProvider
from app.services.object_store import S3ObjectStore


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings()
    configured.validate_for_startup()

    engine = create_database_engine(configured.database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        yield
        engine.dispose()

    application = FastAPI(title=configured.app_name, lifespan=lifespan)
    application.state.settings = configured
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.mailer = EmailService(configured)
    application.state.object_store = S3ObjectStore(configured)
    application.state.material_queue = RedisMaterialQueue(configured.redis_url)
    application.state.exam_queue = RedisExamQueue(configured.redis_url)
    application.state.model_provider = (
        UnavailableModelProvider()
        if configured.environment.strip().lower() in {"production", "prod"}
        else FakeModelProvider()
    )
    application.state.exam_builder = ExamBuilder(
        session_factory,
        lambda: application.state.model_provider,
        report_lookup=QuestionReportRepository(session_factory),
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[configured.web_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )
    application.include_router(router)
    return application


app = create_app()
