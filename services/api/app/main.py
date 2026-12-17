from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api.router import router
from app.core.database import create_database_engine
from app.core.settings import Settings
from app.domain import auth, blueprint, course, deletion, focus, material, source_chunk  # noqa: F401
from app.jobs.material_queue import RedisMaterialQueue
from app.services.email_service import EmailService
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
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[configured.web_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    application.include_router(router)
    return application


app = create_app()
