from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.domain.deletion import DeletionTombstone
from app.services.deletion_manifest import deletion_snapshot

router = APIRouter(tags=["deletions"])


@router.get("/api/deletions/{deletion_id}")
def get_deletion_status(
    deletion_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    tombstone = db.scalar(
        select(DeletionTombstone).where(
            DeletionTombstone.id == deletion_id,
            DeletionTombstone.user_id == user.id,
        )
    )
    if tombstone is None:
        raise HTTPException(status_code=404, detail="删除记录不存在。")
    snapshot = deletion_snapshot(db, deletion_id)
    db.commit()
    return snapshot or {}
