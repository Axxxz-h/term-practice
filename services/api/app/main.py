from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from app.api.router import router
from app.core.database import create_database_engine, prepare_database
from app.core.settings import Settings, current_model_processing_notice_version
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
from app.jobs.inprocess_queue import InProcessExamQueue, InProcessMaterialQueue
from app.repos.question_report_repo import QuestionReportRepository
from app.services.exam_builder import ExamBuilder
from app.services.model_provider_factory import create_model_provider
from app.services.object_store import LocalObjectStore
from app.worker import LocalBackgroundWorker

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings()
    configured.validate_for_startup()

    engine = create_database_engine(configured.resolved_database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if not configured.database_url.strip():
            configured.data_path.mkdir(parents=True, exist_ok=True)
        prepare_database(engine, session_factory)
        worker = None
        if (
            configured.background_jobs
            and configured.environment.strip().lower() != "test"
        ):
            worker = LocalBackgroundWorker(
                session_factory=session_factory,
                object_store=application.state.object_store,
                material_queue=application.state.material_queue,
                exam_queue=application.state.exam_queue,
                exam_builder=application.state.exam_builder,
                settings=configured,
            )
            worker.start()
            application.state.worker = worker
        try:
            yield
        finally:
            if worker is not None:
                worker.stop()
            close_provider = getattr(application.state.model_provider, "close", None)
            if callable(close_provider):
                close_provider()
            engine.dispose()

    application = FastAPI(title=configured.app_name, lifespan=lifespan)
    application.state.settings = configured
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.object_store = LocalObjectStore(configured)
    application.state.material_queue = InProcessMaterialQueue()
    application.state.exam_queue = InProcessExamQueue()
    application.state.model_provider = create_model_provider(configured)
    application.state.exam_builder = ExamBuilder(
        session_factory,
        lambda: application.state.model_provider,
        report_lookup=QuestionReportRepository(session_factory),
        question_timeout_seconds=configured.model_timeout_seconds,
        model_data_external=(
            configured.model_provider == "openai-compatible" and configured.model_data_external
        ),
        model_provider_label=configured.model_provider_label,
        model_processing_notice_version=current_model_processing_notice_version(configured),
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configured.web_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Model-Data-Consent"],
    )
    application.include_router(router)

    if (
        configured.serve_static
        and configured.environment.strip().lower() != "test"
        and STATIC_DIR.is_dir()
        and (STATIC_DIR / "index.html").is_file()
    ):
        application.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="web")
    return application


app = create_app()