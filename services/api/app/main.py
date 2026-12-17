from fastapi import FastAPI

from app.api.router import router
from app.core.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings()
    configured.validate_for_startup()
    application = FastAPI(title=configured.app_name)
    application.include_router(router)
    return application


app = create_app()
