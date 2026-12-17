from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from app.api.router import router
from app.core.database import create_database_engine
from app.core.settings import Settings
from app.domain import auth, course, deletion  # noqa: F401
from app.services.email_service import EmailService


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
