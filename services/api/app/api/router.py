from fastapi import APIRouter, Query, Request

from app.api.routes.attempts import router as attempts_router
from app.api.routes.blueprints import router as blueprints_router
from app.api.routes.courses import router as courses_router
from app.api.routes.deletions import router as deletions_router
from app.api.routes.exams import router as exams_router
from app.api.routes.focus import router as focus_router
from app.api.routes.materials import router as materials_router
from app.api.routes.question_reports import router as question_reports_router
from app.api.routes.reviews import router as reviews_router
from app.core.settings import current_model_processing_notice_version
from app.services.focus_service import scope_chapters

router = APIRouter()
router.include_router(courses_router)
router.include_router(deletions_router)
router.include_router(materials_router)
router.include_router(blueprints_router)
router.include_router(focus_router)
router.include_router(exams_router)
router.include_router(attempts_router)
router.include_router(reviews_router)
router.include_router(question_reports_router)


@router.get("/api/config/data-processing", tags=["system"])
def data_processing_config(request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    external = settings.model_provider == "openai-compatible" and settings.model_data_external
    return {
        "model_mode": settings.model_provider,
        "external_model_processing": external,
        "provider_label": settings.model_provider_label if external else None,
        "notice_version": current_model_processing_notice_version(settings),
        "material_limits": {
            "max_file_bytes": settings.material_max_file_bytes,
            "max_current_materials": settings.course_max_material_count,
            "max_total_bytes": settings.course_max_material_bytes,
        },
    }


@router.get("/api/scope", tags=["system"])
def preview_scope(scope: str = Query(max_length=2000)) -> dict:
    return {"chapters": scope_chapters(scope)}


@router.post("/api/config/model-check", tags=["system"])
def check_model(request: Request) -> dict:
    if request.app.state.settings.model_provider != "openai-compatible":
        return {"available": False, "message": "当前未配置真实出题模型。"}
    return request.app.state.model_provider.check_connection()


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
