from time import time
from uuid import uuid4

from app.domain.attempt import Attempt, AttemptAnswer, AttemptResult
from app.domain.blueprint import BlueprintVersion
from app.domain.exam import Exam, ExamBuildJob
from app.domain.focus import FocusEvidenceSnapshot, FocusPoint, FocusVersion
from app.domain.material import Material, MaterialParseJob
from app.domain.question import QuestionRecord
from app.domain.review_item import AttemptScore, QuestionReport, ReviewItem
from app.domain.source_chunk import SourceChunk


def add_course_content(app, user_id: str, course_id: str) -> dict:
    session = app.state.session_factory()
    now = int(time())
    material_id = str(uuid4())
    blueprint_id = str(uuid4())
    focus_id = str(uuid4())
    build_job_id = str(uuid4())
    chunk_id = str(uuid4())
    exam_id = str(uuid4())
    question_id = str(uuid4())
    attempt_id = str(uuid4())
    material = Material(
        id=material_id,
        user_id=user_id,
        course_id=course_id,
        original_name="lecture.pdf",
        normalized_name="lecture.pdf",
        format="pdf",
        content_type="application/pdf",
        size_bytes=32,
        sha256="a" * 64,
        object_key=f"courses/{course_id}/lecture.pdf",
        version=1,
        is_current=True,
        status="queued",
        total_units=1,
        parsed_units=0,
        needs_confirmation_units=0,
        failed_units=0,
        created_at=now,
        updated_at=now,
    )
    material_job = MaterialParseJob(
        id=str(uuid4()), material_id=material_id, status="queued", attempts=0,
        created_at=now, updated_at=now,
    )
    chunk = SourceChunk(
        id=chunk_id, material_id=material_id, unit_key="page:1", chunk_index=0,
        text="敏感课程内容示例", status="parsed", location={"page": 1},
        error_codes=[], created_at=now,
    )
    blueprint = BlueprintVersion(
        id=blueprint_id, course_id=course_id, user_id=user_id, version=1,
        status="validated", payload={}, validation={"valid": True}, created_at=now,
    )
    focus = FocusVersion(
        id=focus_id, course_id=course_id, user_id=user_id, blueprint_version_id=blueprint_id,
        version=1, status="confirmed", exam_scope="", material_version_ids=[material_id],
        gaps=[], created_at=now,
    )
    point = FocusPoint(
        id=str(uuid4()), focus_version_id=focus_id, title="敏感重点", chapter="第一章",
        explanation="重点解释", applicable_question_types=["判断题"], priority="priority",
        reason="teacher_explicit", evidence_ids=[chunk_id], confirmation_status="confirmed",
        teacher_confirmation=True, validation_errors=[],
    )
    focus_evidence = FocusEvidenceSnapshot(
        id=str(uuid4()), focus_point_id=point.id, source_chunk_id=chunk_id,
        material_name="lecture.pdf", unit_key="page:1", location={"page": 1},
        text="敏感课程内容示例",
    )
    exam = Exam(
        id=exam_id, course_id=course_id, user_id=user_id, blueprint_version_id=blueprint_id,
        focus_version_id=focus_id, generation_key=str(uuid4()), status="published",
        total_score="1", question_count=1, payload={"sensitive": "敏感试卷内容"}, created_at=now,
    )
    question = QuestionRecord(
        id=question_id, exam_id=exam_id, number=1, type_name="判断题", control="true_false",
        scoring_mode="automatic", text="敏感试卷题目", points="1", difficulty="基础",
        answer=True, options=[], explanation="敏感参考解析", focus_id=point.id, rubric=[],
        evidence=[{"source_chunk_id": chunk_id}], fingerprint="a" * 64,
    )
    attempt = Attempt(
        id=attempt_id, exam_id=exam_id, user_id=user_id, course_id=course_id,
        status="submitted", started_at=now - 60, submitted_at=now, timed_out=False,
    )
    answer = AttemptAnswer(
        id=str(uuid4()), attempt_id=attempt_id, question_id=question_id, version=1,
        answer="敏感学生答案", saved_at=now - 1,
    )
    result = AttemptResult(
        id=str(uuid4()), attempt_id=attempt_id, idempotency_key="submitted", timed_out=False,
        submitted_at=now, answers=[{"question_id": question_id, "answer": "敏感学生答案"}],
        answered_count=1, total_questions=1,
    )
    score = AttemptScore(
        id=str(uuid4()), attempt_id=attempt_id, question_id=question_id, points_awarded="1",
        max_points="1", status="graded", feedback="敏感评分反馈", source_evidence_ids=[],
        excluded=False, created_at=now,
    )
    review_item = ReviewItem(
        id=str(uuid4()), attempt_id=attempt_id, question_id=question_id,
        review_reason="manual", status="active", created_at=now,
    )
    report = QuestionReport(
        id=str(uuid4()), question_id=question_id, course_id=course_id, user_id=user_id,
        attempt_id=attempt_id, question_fingerprint=question.fingerprint,
        reason="敏感问题举报", exclude_from_attempt_score=False, status="active", created_at=now,
    )
    build_job = ExamBuildJob(
        id=build_job_id, course_id=course_id, user_id=user_id,
        blueprint_version_id=blueprint_id, focus_version_id=focus_id,
        generation_key=str(uuid4()), material_version_ids=[material_id],
        blueprint_snapshot={}, focus_snapshot={}, status="queued", completed_questions=0,
        total_questions=1, retry_counts={}, progress={}, gaps=[], created_at=now,
        updated_at=now, exam_id=exam_id,
    )
    session.add_all([
        material, material_job, chunk, blueprint, focus, point, focus_evidence, exam, question,
        attempt, answer, result, score, review_item, report, build_job,
    ])
    session.commit()
    session.close()
    return {
        "material_id": material_id,
        "object_key": material.object_key,
        "build_job_id": build_job_id,
        "chunk_id": chunk_id,
        "exam_id": exam_id,
        "question_id": question_id,
        "attempt_id": attempt_id,
        "attempt_answer_id": answer.id,
        "attempt_result_id": result.id,
        "attempt_score_id": score.id,
        "review_item_id": review_item.id,
        "question_report_id": report.id,
        "focus_point_id": point.id,
        "focus_evidence_id": focus_evidence.id,
    }
