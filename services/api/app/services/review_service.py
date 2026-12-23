from decimal import Decimal
from time import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.attempt import Attempt, AttemptResult
from app.domain.course import Course
from app.domain.exam import Exam as ExamRecord
from app.domain.material import Material
from app.domain.question import QuestionRecord
from app.domain.review_item import AttemptScore, QuestionReport, ReviewItem
from app.repos.attempt_repo import AttemptRepository
from app.services.objective_grader import grade_objective
from app.services.rubric_feedback import RubricFeedbackService


class ReviewError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class ReviewService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.attempts = AttemptRepository(db)
        self.rubric = RubricFeedbackService()

    def _deck(self, user_id: str, course_id: str):
        return (
            select(ReviewItem, QuestionRecord)
            .join(Attempt, ReviewItem.attempt_id == Attempt.id)
            .join(Course, Course.id == Attempt.course_id)
            .join(QuestionRecord, QuestionRecord.id == ReviewItem.question_id)
            .join(AttemptScore, (AttemptScore.attempt_id == Attempt.id)
                  & (AttemptScore.question_id == ReviewItem.question_id))
            .where(
                Course.user_id == user_id, Course.id == course_id, Course.deleted_at.is_(None),
                Attempt.user_id == user_id, Attempt.status == "submitted",
                QuestionRecord.exam_id == Attempt.exam_id, AttemptScore.excluded.is_(False),
            )
            .order_by(ReviewItem.created_at.desc(), ReviewItem.id)
        )

    def course_review(self, user_id: str, course_id: str) -> list[dict]:
        rows = self.db.execute(self._deck(user_id, course_id)).all()
        names = self._material_names(question for _, question in rows)
        cards = {}
        for item, question in rows:
            if question.id not in cards:
                cards[question.id] = {
                    "id": question.id, "text": question.text, "options": question.options,
                    "control": question.control, "reference_answer": question.answer,
                    "explanation": question.explanation, "mastered": True,
                    "sources": list(dict.fromkeys(
                        names[e["material_id"]] for e in question.evidence or []
                        if isinstance(e, dict) and e.get("material_id") in names
                    )),
                }
            if item.status == "active":
                cards[question.id]["mastered"] = False
        return list(cards.values())

    def mark_review(self, user_id: str, course_id: str, question_id: str, mastered: bool):
        items = list(self.db.scalars(
            self._deck(user_id, course_id).where(ReviewItem.question_id == question_id)
        ))
        if not items:
            raise ReviewError(404, "未找到该复习题。")
        for item in items:
            item.status = "mastered" if mastered else "active"
        self.db.commit()
        return {"mastered": mastered}

    def result(self, user_id: str, attempt_id: str) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id)
        result = self.db.scalar(select(AttemptResult).where(AttemptResult.attempt_id == attempt.id))
        if result is None:
            raise ReviewError(409, "请先交卷，再查看参考评分。")
        self._ensure_scores(attempt, result)
        scores = list(
            self.db.scalars(
                select(AttemptScore)
                .where(AttemptScore.attempt_id == attempt.id)
                .order_by(AttemptScore.question_id)
            )
        )
        review_items = list(
            self.db.scalars(
                select(ReviewItem)
                .where(ReviewItem.attempt_id == attempt.id, ReviewItem.status == "active")
                .order_by(ReviewItem.created_at)
            )
        )
        counted = [score for score in scores if not score.excluded]
        question_by_id = {
            question.id: question
            for question in self.db.scalars(
                select(QuestionRecord).where(QuestionRecord.exam_id == attempt.exam_id)
            )
        }
        answers_by_question = {
            str(item["question_id"]): item.get("answer")
            for item in (result.answers or [])
            if isinstance(item, dict) and item.get("question_id")
        }
        material_names = self._material_names(question_by_id.values())
        return {
            "attempt": {
                "id": attempt.id,
                "status": attempt.status,
                "timed_out": attempt.timed_out,
                "submitted_at": attempt.submitted_at,
            },
            "result": {
                "id": result.id,
                "answers": result.answers,
                "answered_count": result.answered_count,
                "total_questions": result.total_questions,
            },
            "total_awarded": _sum(score.points_awarded for score in counted),
            "total_max": _sum(score.max_points for score in counted),
            "scores": [
                self._score_snapshot(
                    score,
                    question_by_id.get(score.question_id),
                    answers_by_question.get(score.question_id),
                    material_names,
                )
                for score in scores
            ],
            "review_items": [self._review_snapshot(item) for item in review_items],
        }

    def create_review_item(
        self, user_id: str, attempt_id: str, question_id: str, reason: str
    ) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id)
        if attempt.status != "submitted":
            raise ReviewError(409, "请先交卷，再加入复习清单。")
        if reason not in {"manual", "objective_wrong"}:
            raise ReviewError(422, "复习原因不受支持。")
        self._question(attempt, question_id)
        existing = self.db.scalar(
            select(ReviewItem).where(
                ReviewItem.attempt_id == attempt.id,
                ReviewItem.question_id == question_id,
                ReviewItem.review_reason == reason,
            )
        )
        if existing is not None:
            existing.status = "active"
            self.db.commit()
            return self._review_snapshot(existing)
        item = ReviewItem(
            id=str(uuid4()),
            attempt_id=attempt.id,
            question_id=question_id,
            review_reason=reason,
            status="active",
            created_at=int(time()),
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return self._review_snapshot(item)

    def self_check(
        self, user_id: str, attempt_id: str, question_id: str, checks: list[bool]
    ) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id)
        if attempt.status != "submitted":
            raise ReviewError(409, "请先交卷，再进行量表自评。")
        question = self._question(attempt, question_id)
        rubric = question.rubric or []
        if (
            not rubric
            or len(checks) != len(rubric)
            or any(type(value) is not bool for value in checks)
        ):
            raise ReviewError(422, "自评选项必须逐项对应题目量表。")
        awarded = sum(
            (
                Decimal(str(item["points"]))
                for item, checked in zip(rubric, checks, strict=True)
                if checked
            ),
            start=Decimal(0),
        )
        score = self.db.scalar(
            select(AttemptScore).where(
                AttemptScore.attempt_id == attempt.id, AttemptScore.question_id == question.id
            )
        )
        if score is None:
            self.result(user_id, attempt_id)
            score = self.db.scalar(
                select(AttemptScore).where(
                    AttemptScore.attempt_id == attempt.id, AttemptScore.question_id == question.id
                )
            )
        score.self_checks = checks
        score.self_awarded_points = str(awarded)
        existing = self.db.scalar(
            select(ReviewItem).where(
                ReviewItem.attempt_id == attempt.id,
                ReviewItem.question_id == question.id,
                ReviewItem.review_reason == "self_check",
            )
        )
        if any(not checked for checked in checks) and existing is None:
            self.db.add(
                ReviewItem(
                    id=str(uuid4()),
                    attempt_id=attempt.id,
                    question_id=question.id,
                    review_reason="self_check",
                    status="active",
                    created_at=int(time()),
                )
            )
        elif all(checks) and existing is not None:
            self.db.delete(existing)
        elif existing is not None:
            existing.status = "active"
        self.db.commit()
        return {
            "question_id": question.id,
            "self_checks": checks,
            "self_awarded_points": str(awarded),
            "max_points": question.points,
            "needs_review": any(not checked for checked in checks),
        }

    def report_question(
        self, user_id: str, attempt_id: str, question_id: str, reason: str, exclude: bool
    ) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id)
        question = self._question(attempt, question_id)
        if not reason.strip():
            raise ReviewError(422, "请填写题目存在的问题。")
        existing = self.db.scalar(
            select(QuestionReport).where(
                QuestionReport.attempt_id == attempt.id,
                QuestionReport.question_id == question.id,
                QuestionReport.status == "active",
            )
        )
        if existing is not None:
            return self._report_snapshot(existing)
        existing = QuestionReport(
                id=str(uuid4()),
                question_id=question.id,
                course_id=attempt.course_id,
                user_id=user_id,
                attempt_id=attempt.id,
                question_fingerprint=question.fingerprint,
                reason=reason.strip(),
                exclude_from_attempt_score=exclude,
                status="active",
                created_at=int(time()),
        )
        self.db.add(existing)
        score = self.db.scalar(
            select(AttemptScore).where(
                AttemptScore.attempt_id == attempt.id, AttemptScore.question_id == question.id
            )
        )
        if score is not None and exclude:
            score.excluded = True
            score.points_awarded = "0"
            score.max_points = "0"
            score.status = "excluded"
        self.db.commit()
        self.db.refresh(existing)
        return self._report_snapshot(existing)

    def _ensure_scores(self, attempt: Attempt, result: AttemptResult) -> None:
        existing = {
            row.question_id: row
            for row in self.db.scalars(
                select(AttemptScore).where(AttemptScore.attempt_id == attempt.id)
            )
        }
        answers = {item["question_id"]: item.get("answer") for item in result.answers}
        questions = list(
            self.db.scalars(select(QuestionRecord).where(QuestionRecord.exam_id == attempt.exam_id))
        )
        exam = self.db.get(ExamRecord, attempt.exam_id)
        rows = ((exam.payload or {}).get("blueprint") or {}).get("rows", []) if exam else []
        for question in questions:
            if question.id in existing:
                continue
            report = self.db.scalar(
                select(QuestionReport).where(
                    QuestionReport.attempt_id == attempt.id,
                    QuestionReport.question_id == question.id,
                    QuestionReport.status == "active",
                )
            )
            if report is not None and report.exclude_from_attempt_score:
                score = AttemptScore(
                    id=str(uuid4()),
                    attempt_id=attempt.id,
                    question_id=question.id,
                    points_awarded="0",
                    max_points="0",
                    status="excluded",
                    feedback="本题按你的选择从本次参考分排除。",
                    excluded=True,
                    source_evidence_ids=[],
                    created_at=int(time()),
                )
            elif question.control in {
                "single_choice",
                "multi_select",
                "true_false",
                "numeric_text",
            }:
                graded = grade_objective(
                    question.control,
                    answers.get(question.id),
                    question.answer,
                    question.points,
                    expected_unit=_numeric_rule(rows, question, "numeric_unit"),
                    tolerance=_numeric_rule(rows, question, "numeric_tolerance"),
                )
                score = AttemptScore(
                    id=str(uuid4()),
                    attempt_id=attempt.id,
                    question_id=question.id,
                    points_awarded=str(graded.points_awarded),
                    max_points=str(graded.max_points),
                    status=graded.status,
                    feedback=graded.feedback,
                    excluded=False,
                    source_evidence_ids=question.evidence or [],
                    created_at=int(time()),
                )
                if graded.status == "graded" and graded.points_awarded == 0:
                    self._create_objective_review(attempt.id, question.id)
            else:
                feedback = self.rubric.evaluate(question, answers.get(question.id))
                score = AttemptScore(
                    id=str(uuid4()),
                    attempt_id=attempt.id,
                    question_id=question.id,
                    points_awarded=str(feedback.points_awarded),
                    max_points=question.points,
                    status=feedback.status,
                    feedback=feedback.feedback,
                    excluded=False,
                    source_evidence_ids=question.evidence or [],
                    created_at=int(time()),
                )
            self.db.add(score)
        self.db.commit()

    def _create_objective_review(self, attempt_id: str, question_id: str) -> None:
        exists = self.db.scalar(
            select(ReviewItem).where(
                ReviewItem.attempt_id == attempt_id,
                ReviewItem.question_id == question_id,
                ReviewItem.review_reason == "objective_wrong",
            )
        )
        if exists is None:
            self.db.add(
                ReviewItem(
                    id=str(uuid4()),
                    attempt_id=attempt_id,
                    question_id=question_id,
                    review_reason="objective_wrong",
                    status="active",
                    created_at=int(time()),
                )
            )

    def _owned_attempt(self, user_id: str, attempt_id: str) -> Attempt:
        attempt = self.db.scalar(
            select(Attempt)
            .join(Course, Course.id == Attempt.course_id)
            .where(
                Attempt.id == attempt_id,
                Attempt.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if attempt is None:
            raise ReviewError(404, "作答记录不存在。")
        return attempt

    def _question(self, attempt: Attempt, question_id: str) -> QuestionRecord:
        question = self.db.scalar(
            select(QuestionRecord).where(
                QuestionRecord.id == question_id, QuestionRecord.exam_id == attempt.exam_id
            )
        )
        if question is None:
            raise ReviewError(404, "题目不属于当前试卷。")
        return question

    def _material_names(self, questions) -> dict[str, str]:
        material_ids = {
            str(item.get("material_id"))
            for question in questions
            for item in (question.evidence or [])
            if isinstance(item, dict) and item.get("material_id")
        }
        if not material_ids:
            return {}
        return {
            material.id: material.original_name
            for material in self.db.scalars(select(Material).where(Material.id.in_(material_ids)))
        }

    @staticmethod
    def _score_snapshot(
        score: AttemptScore,
        question: QuestionRecord | None = None,
        user_answer: object = None,
        material_names: dict[str, str] | None = None,
    ) -> dict:
        evidence = []
        for item in (question.evidence or []) if question is not None else []:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            material_id = entry.get("material_id")
            if material_id and material_names:
                entry["material_name"] = material_names.get(str(material_id), "")
            evidence.append(entry)
        return {
            "id": score.id,
            "question_id": score.question_id,
            "number": question.number if question is not None else None,
            "type_name": question.type_name if question is not None else "",
            "control": question.control if question is not None else "",
            "text": question.text if question is not None else "",
            "options": list(question.options or []) if question is not None else [],
            "reference_answer": question.answer if question is not None else None,
            "explanation": question.explanation if question is not None else "",
            "evidence": evidence,
            "user_answer": user_answer,
            "points_awarded": score.points_awarded,
            "max_points": score.max_points,
            "status": score.status,
            "feedback": score.feedback,
            "excluded": score.excluded,
            "source_evidence_ids": score.source_evidence_ids or [],
            "self_checks": score.self_checks,
            "self_awarded_points": score.self_awarded_points,
            "rubric": question.rubric if question is not None else [],
        }

    @staticmethod
    def _review_snapshot(item: ReviewItem) -> dict:
        return {
            "id": item.id,
            "question_id": item.question_id,
            "status": item.status,
            "review_reason": item.review_reason,
            "created_at": item.created_at,
        }

    @staticmethod
    def _report_snapshot(report: QuestionReport) -> dict:
        return {
            "id": report.id,
            "question_id": report.question_id,
            "reason": report.reason,
            "exclude_from_attempt_score": report.exclude_from_attempt_score,
            "status": report.status,
        }


def _sum(values) -> str:
    return str(sum((Decimal(value) for value in values), start=Decimal(0)))


def _numeric_rule(rows: list, question: QuestionRecord, field: str) -> str | None:
    if question.control != "numeric_text":
        return None
    row = next(
        (
            item
            for item in rows
            if item.get("control") == question.control
            and item.get("type_name") == question.type_name
        ),
        {},
    )
    value = row.get(field)
    return str(value) if value is not None else None
