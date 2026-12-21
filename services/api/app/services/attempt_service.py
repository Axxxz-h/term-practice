from time import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.attempt import Attempt, AttemptAnswer, AttemptResult
from app.domain.course import Course
from app.domain.exam import Exam
from app.domain.question import QuestionRecord
from app.repos.attempt_repo import AttemptRepository


class AttemptError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class AttemptService:
    def __init__(self, db: Session, clock=time) -> None:
        self.db = db
        self.clock = clock
        self.repo = AttemptRepository(db)

    def start(self, user_id: str, course_id: str, exam_id: str) -> dict:
        exam = self._owned_exam(user_id, course_id, exam_id)
        now = int(self.clock())
        existing = self.db.scalar(
            select(Attempt)
            .where(
                Attempt.exam_id == exam.id,
                Attempt.user_id == user_id,
                Attempt.status == "in_progress",
            )
            .order_by(Attempt.started_at.desc(), Attempt.id.desc())
            .limit(1)
        )
        if existing is not None:
            if existing.deadline_at is not None and now >= existing.deadline_at:
                self._finalize(existing, idempotency_key="timer-expired", timed_out=True)
            else:
                return self.get(user_id, existing.id)
        blueprint = (exam.payload or {}).get("blueprint", {})
        deadline = now + int(blueprint.get("duration_minutes", 0)) * 60 if blueprint.get("timer_enabled") else None
        attempt = Attempt(
            id=str(uuid4()),
            exam_id=exam.id,
            user_id=user_id,
            course_id=course_id,
            status="in_progress",
            started_at=now,
            deadline_at=deadline,
            timed_out=False,
        )
        self.db.add(attempt)
        self.db.commit()
        self.db.refresh(attempt)
        return self.detail(attempt)

    def active(self, user_id: str, course_id: str) -> dict | None:
        course = self.db.scalar(
            select(Course).where(
                Course.id == course_id,
                Course.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if course is None:
            raise AttemptError(404, "课程不存在。")
        attempt = self.db.scalar(
            select(Attempt)
            .join(Exam, Exam.id == Attempt.exam_id)
            .where(
                Attempt.course_id == course_id,
                Attempt.user_id == user_id,
                Attempt.status == "in_progress",
                Exam.status == "published",
            )
            .order_by(Attempt.started_at.desc(), Attempt.id.desc())
            .limit(1)
        )
        return self.snapshot(attempt) if attempt is not None else None

    def latest_submitted(self, user_id: str, course_id: str) -> dict | None:
        course = self.db.scalar(
            select(Course).where(
                Course.id == course_id,
                Course.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if course is None:
            raise AttemptError(404, "课程不存在。")
        attempt = self.db.scalar(
            select(Attempt)
            .join(Exam, Exam.id == Attempt.exam_id)
            .where(
                Attempt.course_id == course_id,
                Attempt.user_id == user_id,
                Attempt.status == "submitted",
                Exam.status == "published",
            )
            .order_by(Attempt.submitted_at.desc(), Attempt.id.desc())
            .limit(1)
        )
        return self.snapshot(attempt) if attempt is not None else None

    def save_answer(self, user_id: str, attempt_id: str, question_id: str, answer: object) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id, lock=True)
        self._ensure_open(attempt)
        question = self.db.scalar(
            select(QuestionRecord).where(
                QuestionRecord.id == question_id,
                QuestionRecord.exam_id == attempt.exam_id,
            )
        )
        if question is None:
            raise AttemptError(404, "题目不属于当前试卷。")
        if not self._answer_within_limit(question.control, answer):
            raise AttemptError(422, "答案超过该题允许长度，请缩短后再保存；系统不会自动截断。")
        latest = self.db.scalar(
            select(AttemptAnswer)
            .where(
                AttemptAnswer.attempt_id == attempt.id,
                AttemptAnswer.question_id == question.id,
            )
            .order_by(AttemptAnswer.version.desc())
            .limit(1)
        )
        if latest is not None and latest.answer == answer:
            return self._answer_snapshot(latest)
        row = AttemptAnswer(
            id=str(uuid4()),
            attempt_id=attempt.id,
            question_id=question.id,
            version=(latest.version + 1) if latest else 1,
            answer=answer,
            saved_at=int(self.clock()),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return self._answer_snapshot(row)

    def get(self, user_id: str, attempt_id: str) -> dict:
        attempt = self._owned_attempt(user_id, attempt_id, lock=True)
        if attempt.status == "in_progress" and attempt.deadline_at is not None and int(self.clock()) >= attempt.deadline_at:
            self._finalize(attempt, idempotency_key="timer-expired", timed_out=True)
            attempt = self.db.get(Attempt, attempt.id)
        answers = self._latest_answers(attempt.id)
        return {
            **self.snapshot(attempt),
            "answers": [self._answer_snapshot(answer) for answer in answers],
            "questions": self._question_snapshots(attempt.exam_id),
            "server_time": int(self.clock()),
        }

    def detail(self, attempt: Attempt) -> dict:
        return {
            **self.snapshot(attempt),
            "answers": [],
            "questions": self._question_snapshots(attempt.exam_id),
            "server_time": int(self.clock()),
        }

    def submit(self, user_id: str, attempt_id: str, idempotency_key: str) -> dict:
        if not idempotency_key.strip() or len(idempotency_key) > 160:
            raise AttemptError(400, "请提供有效的 Idempotency-Key。")
        attempt = self._owned_attempt(user_id, attempt_id, lock=True)
        existing = self.repo.result(attempt.id)
        if existing is not None:
            return self.result_snapshot(existing)
        timed_out = attempt.deadline_at is not None and int(self.clock()) >= attempt.deadline_at
        return self._finalize(attempt, idempotency_key=idempotency_key, timed_out=timed_out)

    def _finalize(self, attempt: Attempt, idempotency_key: str, timed_out: bool) -> dict:
        existing = self.repo.result(attempt.id)
        if existing is not None:
            return self.result_snapshot(existing)
        answers = self._latest_answers(attempt.id)
        questions = list(self.db.scalars(select(QuestionRecord).where(QuestionRecord.exam_id == attempt.exam_id)))
        snapshot = [
            {
                "question_id": answer.question_id,
                "version": answer.version,
                "answer": answer.answer,
                "saved_at": answer.saved_at,
            }
            for answer in answers
        ]
        submitted_at = int(self.clock())
        result = AttemptResult(
            id=str(uuid4()),
            attempt_id=attempt.id,
            idempotency_key=idempotency_key,
            timed_out=timed_out,
            submitted_at=submitted_at,
            answers=snapshot,
            answered_count=len(answers),
            total_questions=len(questions),
        )
        attempt.status = "submitted"
        attempt.timed_out = timed_out
        attempt.submitted_at = submitted_at
        self.db.add(result)
        self.db.commit()
        self.db.refresh(result)
        return self.result_snapshot(result)

    def _ensure_open(self, attempt: Attempt) -> None:
        if attempt.status != "in_progress":
            raise AttemptError(409, "本次作答已提交，不能再修改答案。")
        if attempt.deadline_at is not None and int(self.clock()) >= attempt.deadline_at:
            self._finalize(attempt, idempotency_key="timer-expired", timed_out=True)
            raise AttemptError(409, "考试时间已到；已按服务器收到的答案提交，本机草稿只供复盘。")

    def _owned_exam(self, user_id: str, course_id: str, exam_id: str) -> Exam:
        exam = self.db.scalar(
            select(Exam).where(
                Exam.id == exam_id,
                Exam.course_id == course_id,
                Exam.user_id == user_id,
                Exam.status == "published",
            ).join(Course, Course.id == Exam.course_id).where(Course.deleted_at.is_(None))
        )
        if exam is None:
            raise AttemptError(404, "已发布试卷不存在。")
        return exam

    def _owned_attempt(self, user_id: str, attempt_id: str, lock: bool = False) -> Attempt:
        query = (
            select(Attempt)
            .join(Course, Course.id == Attempt.course_id)
            .where(
                Attempt.id == attempt_id,
                Attempt.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if lock:
            query = query.with_for_update()
        attempt = self.db.scalar(query)
        if attempt is None:
            raise AttemptError(404, "作答记录不存在。")
        return attempt

    def _latest_answers(self, attempt_id: str) -> list[AttemptAnswer]:
        return self.repo.latest_answers(attempt_id)

    def _question_snapshots(self, exam_id: str) -> list[dict]:
        questions = self.db.scalars(
            select(QuestionRecord).where(QuestionRecord.exam_id == exam_id).order_by(QuestionRecord.number)
        )
        return [
            {
                "id": question.id,
                "number": question.number,
                "type_name": question.type_name,
                "control": question.control,
                "scoring_mode": question.scoring_mode,
                "text": question.text,
                "points": question.points,
                "difficulty": question.difficulty,
                "options": question.options,
            }
            for question in questions
        ]

    @staticmethod
    def _answer_within_limit(control: str, answer: object) -> bool:
        if control in {"short_text", "numeric_text"}:
            return isinstance(answer, str) and len(answer) <= 2000
        if control == "long_text":
            return isinstance(answer, str) and len(answer) <= 8000
        if control == "single_choice":
            return isinstance(answer, str) and len(answer) <= 200
        if control in {"multi_select", "true_false"}:
            return isinstance(answer, (list, bool)) and all(
                isinstance(item, str) and len(item) <= 200 for item in answer
            ) if isinstance(answer, list) else isinstance(answer, bool)
        return False

    @staticmethod
    def _answer_snapshot(answer: AttemptAnswer) -> dict:
        return {
            "id": answer.id,
            "question_id": answer.question_id,
            "version": answer.version,
            "answer": answer.answer,
            "saved_at": answer.saved_at,
        }

    @staticmethod
    def snapshot(attempt: Attempt) -> dict:
        return {
            "id": attempt.id,
            "exam_id": attempt.exam_id,
            "course_id": attempt.course_id,
            "status": attempt.status,
            "started_at": attempt.started_at,
            "deadline_at": attempt.deadline_at,
            "submitted_at": attempt.submitted_at,
            "timed_out": attempt.timed_out,
        }

    @staticmethod
    def result_snapshot(result: AttemptResult) -> dict:
        return {
            "id": result.id,
            "attempt_id": result.attempt_id,
            "idempotency_key": result.idempotency_key,
            "timed_out": result.timed_out,
            "submitted_at": result.submitted_at,
            "answers": result.answers,
            "answered_count": result.answered_count,
            "total_questions": result.total_questions,
        }
