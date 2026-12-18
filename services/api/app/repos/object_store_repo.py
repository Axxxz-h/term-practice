from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.material import Material


class ObjectStoreRepository:
    def __init__(self, db: Session, object_store) -> None:
        self.db = db
        self.object_store = object_store

    def delete_course_files(self, course_id: str) -> int:
        keys = list(
            self.db.scalars(select(Material.object_key).where(Material.course_id == course_id))
        )
        for key in keys:
            self.object_store.delete_object(key)
        return len(keys)
