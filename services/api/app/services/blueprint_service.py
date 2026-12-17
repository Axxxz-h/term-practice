from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.domain.blueprint import (
    BlueprintInput,
    BlueprintVersion,
    validate_blueprint,
)
from app.domain.course import Course


class BlueprintVersionNotFound(ValueError):
    pass


class BlueprintVersionNotValidated(ValueError):
    pass


def _validation_snapshot(validation) -> dict:
    return {
        "valid": validation.valid,
        "target_score": str(validation.target_score),
        "calculated_total": str(validation.calculated_total),
        "difference": str(validation.difference),
        "total_questions": validation.total_questions,
        "rows": [
            {
                "row_index": row.row_index,
                "row_score": str(row.row_score),
                "score_share_percent": str(row.score_share_percent),
                "difficulty_counts": list(row.difficulty_counts),
            }
            for row in validation.rows
        ],
        "paper_difficulty_counts": list(validation.paper_difficulty_counts),
        "errors": [
            {"field": issue.field, "message": issue.message, "row_index": issue.row_index}
            for issue in validation.errors
        ],
    }


class BlueprintService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _owned_course(self, user_id: str, course_id: str, *, lock: bool = False) -> Course | None:
        query = self.db.query(Course).filter(
            Course.id == course_id,
            Course.user_id == user_id,
            Course.deleted_at.is_(None),
        )
        if lock:
            query = query.with_for_update()
        return query.first()

    def has_owned_course(self, user_id: str, course_id: str) -> bool:
        return self._owned_course(user_id, course_id) is not None

    @staticmethod
    def _snapshot(record: BlueprintVersion) -> dict:
        return {
            "id": record.id,
            "course_id": record.course_id,
            "version": record.version,
            "status": record.status,
            "payload": record.payload,
            "validation": record.validation,
            "created_at": record.created_at,
        }

    def get_latest(self, user_id: str, course_id: str) -> dict | None:
        if self._owned_course(user_id, course_id) is None:
            return None
        record = (
            self.db.query(BlueprintVersion)
            .filter(BlueprintVersion.course_id == course_id, BlueprintVersion.user_id == user_id)
            .order_by(desc(BlueprintVersion.version))
            .first()
        )
        return self._snapshot(record) if record else None

    def get_version(self, user_id: str, course_id: str, version: int) -> dict | None:
        if self._owned_course(user_id, course_id) is None:
            return None
        record = (
            self.db.query(BlueprintVersion)
            .filter(
                BlueprintVersion.course_id == course_id,
                BlueprintVersion.user_id == user_id,
                BlueprintVersion.version == version,
            )
            .first()
        )
        return self._snapshot(record) if record else None

    def save(
        self,
        user_id: str,
        course_id: str,
        payload: BlueprintInput,
        payload_snapshot: dict,
    ) -> dict | None:
        if self._owned_course(user_id, course_id, lock=True) is None:
            return None
        latest_version = (
            self.db.query(BlueprintVersion.version)
            .filter(BlueprintVersion.course_id == course_id)
            .order_by(desc(BlueprintVersion.version))
            .limit(1)
            .scalar()
        )
        result = validate_blueprint(payload)
        record = BlueprintVersion(
            course_id=course_id,
            user_id=user_id,
            version=(latest_version or 0) + 1,
            status="validated" if result.valid else "draft",
            payload=payload_snapshot,
            validation=_validation_snapshot(result),
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return self._snapshot(record)

    def require_validated_version(
        self, user_id: str, course_id: str, version: int
    ) -> dict:
        record = self.get_version(user_id, course_id, version)
        if record is None:
            raise BlueprintVersionNotFound("Blueprint version not found")
        if record["status"] != "validated":
            raise BlueprintVersionNotValidated("Blueprint version has not passed validation")
        return record
