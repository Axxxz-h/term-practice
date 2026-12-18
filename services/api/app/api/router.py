from fastapi import APIRouter

from app.api.routes.attempts import router as attempts_router
from app.api.routes.auth import router as auth_router
from app.api.routes.blueprints import router as blueprints_router
from app.api.routes.courses import router as courses_router
from app.api.routes.deletions import router as deletions_router
from app.api.routes.exams import router as exams_router
from app.api.routes.focus import router as focus_router
from app.api.routes.materials import router as materials_router
from app.api.routes.question_reports import router as question_reports_router
from app.api.routes.reviews import router as reviews_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(courses_router)
router.include_router(deletions_router)
router.include_router(materials_router)
router.include_router(blueprints_router)
router.include_router(focus_router)
router.include_router(exams_router)
router.include_router(attempts_router)
router.include_router(reviews_router)
router.include_router(question_reports_router)


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
