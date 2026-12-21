from time import time
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.core.settings import current_model_processing_notice_version
from app.services.material_service import MaterialError, MaterialService

router = APIRouter(tags=["materials"])


class MaterialOutput(BaseModel):
    id: str
    course_id: str
    original_name: str
    format: str
    version: int
    is_current: bool
    size_bytes: int
    status: str
    created_at: int
    coverage: dict[str, int]
    needs_model_consent: bool = False

    model_config = ConfigDict(from_attributes=True)


class SourceChunkOutput(BaseModel):
    id: str
    unit_key: str
    chunk_index: int
    text: str
    status: str
    location: dict[str, object]
    error_codes: list[str]
    user_transcription: str | None

    model_config = ConfigDict(from_attributes=True)


class MaterialDetailOutput(MaterialOutput):
    gaps: list[SourceChunkOutput]
    source_chunks: list[SourceChunkOutput]
    source_chunk_offset: int
    source_chunk_limit: int


class TranscriptionInput(BaseModel):
    text: str
    confirmed: bool = False


def _service(request: Request, db: Session) -> MaterialService:
    return MaterialService(
        db,
        request.app.state.settings,
        request.app.state.object_store,
        request.app.state.material_queue,
    )


def _output(service: MaterialService, material) -> dict:
    return {
        "id": material.id,
        "course_id": material.course_id,
        "original_name": material.original_name,
        "format": material.format,
        "version": material.version,
        "is_current": material.is_current,
        "size_bytes": material.size_bytes,
        "status": material.status,
        "created_at": material.created_at,
        "coverage": service.coverage(material.id),
        "needs_model_consent": service.needs_model_consent(material),
    }


def _raise_material_error(error: MaterialError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@router.get("/api/courses/{course_id}/materials", response_model=list[MaterialOutput])
def list_materials(
    course_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict]:
    service = _service(request, db)
    try:
        return [_output(service, item) for item in service.list_current(user.id, course_id)]
    except MaterialError as error:
        _raise_material_error(error)


@router.post(
    "/api/courses/{course_id}/materials",
    response_model=MaterialOutput,
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_material(
    course_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File()],
    model_data_consent: Annotated[str | None, Header(alias="X-Model-Data-Consent")] = None,
) -> dict:
    service = _service(request, db)
    try:
        settings = request.app.state.settings
        notice_version = current_model_processing_notice_version(settings)
        if (
            settings.model_provider == "openai-compatible"
            and settings.model_data_external
            and model_data_consent != notice_version
        ):
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="上传前请确认已阅读外部模型材料处理说明。",
            )
        service.require_course(user.id, course_id)
        service.clean_filename(file.filename or "")
        content = file.file.read(request.app.state.settings.material_max_file_bytes + 1)
        external_processing = (
            settings.model_provider == "openai-compatible" and settings.model_data_external
        )
        material = service.upload(
            user.id,
            course_id,
            file.filename or "",
            content,
            model_processing_provider_label=settings.model_provider_label if external_processing else None,
            model_processing_notice_version=notice_version if external_processing else None,
            model_processing_consented_at=int(time()) if external_processing else None,
        )
        return _output(service, material)
    except MaterialError as error:
        _raise_material_error(error)


@router.post("/api/materials/{material_id}/consent", response_model=MaterialOutput)
def consent_material_to_model_processing(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    model_data_consent: Annotated[str | None, Header(alias="X-Model-Data-Consent")] = None,
) -> dict:
    service = _service(request, db)
    try:
        settings = request.app.state.settings
        external_processing = (
            settings.model_provider == "openai-compatible" and settings.model_data_external
        )
        if external_processing:
            notice_version = current_model_processing_notice_version(settings)
            if model_data_consent != notice_version:
                raise HTTPException(
                    status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                    detail="确认前请先阅读当前的外部模型材料处理说明。",
                )
        material = service.reconsent_model_processing(user.id, material_id)
        return _output(service, material)
    except MaterialError as error:
        _raise_material_error(error)


@router.get("/api/materials/{material_id}", response_model=MaterialDetailOutput)
def get_material(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    service = _service(request, db)
    material = service.get_owned(user.id, material_id)
    if material is None:
        raise HTTPException(status_code=404, detail="材料不存在。")
    chunks = service.list_chunks(material_id, limit, offset)
    return {
        **_output(service, material),
        "gaps": [chunk for chunk in chunks if chunk.status in {"needs_confirmation", "failed"}],
        "source_chunks": chunks,
        "source_chunk_offset": offset,
        "source_chunk_limit": limit,
    }


@router.post("/api/materials/{material_id}/retry", response_model=MaterialOutput, status_code=202)
def retry_material(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    service = _service(request, db)
    try:
        return _output(service, service.retry(user.id, material_id))
    except MaterialError as error:
        _raise_material_error(error)


@router.post("/api/materials/{material_id}/reparse", response_model=MaterialOutput, status_code=202)
def reparse_material(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    service = _service(request, db)
    try:
        return _output(service, service.reparse(user.id, material_id))
    except MaterialError as error:
        _raise_material_error(error)


@router.post("/api/materials/{material_id}/cancel", response_model=MaterialOutput)
def cancel_material(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    service = _service(request, db)
    try:
        return _output(service, service.cancel(user.id, material_id))
    except MaterialError as error:
        _raise_material_error(error)


@router.post(
    "/api/materials/{material_id}/chunks/{chunk_id}/transcription",
    response_model=SourceChunkOutput,
)
def add_transcription(
    material_id: str,
    chunk_id: str,
    payload: TranscriptionInput,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> object:
    if not payload.confirmed:
        raise HTTPException(status_code=422, detail="请确认补充文字与原材料一致后再保存。")
    try:
        return _service(request, db).transcribe(user.id, material_id, chunk_id, payload.text)
    except MaterialError as error:
        _raise_material_error(error)


@router.delete("/api/materials/{material_id}")
def remove_material(
    material_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int | bool | None]:
    try:
        restored_version = _service(request, db).remove(user.id, material_id)
        return {"removed": True, "restored_version": restored_version}
    except MaterialError as error:
        _raise_material_error(error)
