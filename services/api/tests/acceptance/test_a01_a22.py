import json
from pathlib import Path

from tests.integration.test_attempt_submit import (
    test_attempt_is_private_to_owner as _a12_attempt_privacy,
)
from tests.integration.test_attempt_submit import (
    test_attempt_timer_versions_idempotency_and_expiry as _a18_submit_idempotency,
)
from tests.integration.test_attempt_submit import (
    test_course_deletion_revokes_attempt_and_review_access_before_purge as _a11_revoke_attempts,
)
from tests.integration.test_attempt_submit import (
    test_expired_attempt_freezes_server_answers_and_rejects_late_draft as _a13_deadline,
)
from tests.integration.test_course_isolation import (
    test_users_cannot_read_or_delete_each_others_courses as _a12_course_isolation,
)
from tests.integration.test_delete_all_layers import (
    test_purge_deletes_objects_jobs_and_derived_database_rows as _a21_full_purge,
)
from tests.integration.test_delete_deadline import (
    test_deadline_monitor_warns_at_23_hours_and_records_sla_breach as _a21_deadline,
)
from tests.integration.test_exam_jobs import (
    test_cancelled_build_is_terminal_and_late_provider_response_is_discarded as _a15_cancel,
)
from tests.integration.test_exam_jobs import (
    test_course_deletion_revokes_exam_and_build_job_access_before_purge as _a11_revoke_exam_job,
)
from tests.integration.test_exam_jobs import (
    test_new_generation_rejects_a_substantively_repeated_recent_paper as _a18_nonrepeat,
)
from tests.integration.test_exam_jobs import (
    test_published_exam_and_result_remain_snapshots_after_course_updates as _a09_exam_result_snapshot,
)
from tests.integration.test_exam_jobs import (
    test_same_generation_key_returns_one_durable_exam_job as _a18_generation_idempotency,
)
from tests.integration.test_focus_scope import (
    test_confirmed_focus_keeps_its_original_evidence_snapshot as _a09_focus_snapshot,
)
from tests.integration.test_focus_scope import (
    test_uncovered_exam_scope_is_a_gap_and_cannot_create_scope_text as _a22_scope_gap,
)
from tests.integration.test_material_upload import (
    test_timeout_marks_remaining_units_and_retry_resumes_them as _a15_parse_retry,
)
from tests.integration.test_review_fallback import (
    test_question_report_can_exclude_current_reference_score_and_blocks_future_generation as _a14_report,
)
from tests.integration.test_review_fallback import (
    test_subjective_provider_unavailable_needs_self_check_before_review_item as _a08_subjective,
)
from tests.unit.test_blueprint_validation import (
    test_default_example_blueprint_is_valid_and_reports_exact_scores_and_distribution as _a04_blueprint,
)
from tests.unit.test_blueprint_validation import (
    test_invalid_row_fields_return_field_specific_issues as _a05_custom_type,
)
from tests.unit.test_blueprint_validation import (
    test_score_mismatch_reports_calculated_target_and_five_point_difference as _a03_score_mismatch,
)
from tests.unit.test_difficulty_allocation import (
    test_default_31_question_blueprint_matches_published_row_allocations as _a17_difficulty,
)
from tests.unit.test_exam_validator import (
    test_single_question_rejects_missing_or_foreign_source_and_bad_rubric as _a07_evidence_gap,
)
from tests.unit.test_focus_evidence import (
    test_repeated_material_mentions_never_become_teacher_explicit as _a06_focus_claim,
)
from tests.unit.test_grading_rules import (
    test_numeric_grading_requires_matching_unit_and_declared_tolerance as _a16_numeric,
)
from tests.unit.test_grading_rules import (
    test_objective_grading_uses_exact_match_and_zero_for_wrong_multi_select as _a16_objective,
)
from tests.unit.test_parser_locations import (
    test_docx_preserves_heading_path_and_paragraph_numbers_without_pages as _a02_docx,
)
from tests.unit.test_parser_locations import (
    test_pdf_reports_page_locations_and_image_or_empty_gaps as _a01_mixed_pdf,
)
from tests.unit.test_parser_locations import (
    test_pptx_preserves_slide_title_and_flags_unreadable_picture as _a02_pptx,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
COURSE_FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "courses"


def test_synthetic_course_fixtures_cover_three_material_types_and_review_rubrics():
    paths = {
        "concept": COURSE_FIXTURE_DIR / "concept.json",
        "calculation": COURSE_FIXTURE_DIR / "calculation.json",
        "case": COURSE_FIXTURE_DIR / "case.json",
    }
    for category, path in paths.items():
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert fixture["category"] == category
        assert fixture["materials"]
        assert all(material["units"] for material in fixture["materials"])
        assert all(
            unit["text"].strip() and unit["location"] and unit["status"] == "parsed"
            for material in fixture["materials"]
            for unit in material["units"]
        )
        assert fixture["exam_scope"]
        assert fixture["expected_gaps"]
        assert fixture["question_types"]
        assert fixture["rubric"]


def test_a01_mixed_readable_and_scanned_pdf_is_reported_with_a_gap():
    _a01_mixed_pdf()


def test_a02_pptx_and_docx_source_locations_are_preserved():
    _a02_pptx()
    _a02_docx()


def test_a03_score_mismatch_blocks_a_paper():
    _a03_score_mismatch()


def test_a04_default_paper_matches_31_questions_and_100_points():
    _a04_blueprint()


def test_a05_custom_type_requires_supported_control_and_scoring():
    _a05_custom_type()


def test_a06_repeated_material_is_not_reported_as_teacher_certainty():
    _a06_focus_claim()


def test_a07_missing_question_evidence_stays_a_gap():
    _a07_evidence_gap()


def test_a08_subjective_scoring_failure_requires_student_review(client, app):
    _a08_subjective(client, app)


def test_a09_confirmed_focus_keeps_its_original_evidence_snapshot(client, app):
    _a09_focus_snapshot(client, app)
    _a09_exam_result_snapshot(client, app)


def test_a10_browser_autosave_scenario_is_registered():
    source = REPOSITORY_ROOT / "apps" / "web" / "tests" / "attempt.test.tsx"
    assert source.is_file()
    assert "autosaves typed answers" in source.read_text(encoding="utf-8")


def test_a11_course_deletion_revokes_attempt_access_before_purge(client, app):
    _a11_revoke_attempts(client, app)
    _a11_revoke_exam_job(client, app)


def test_a12_course_and_attempt_data_stay_private(client, app):
    _a12_course_isolation(app)
    _a12_attempt_privacy(client, app)


def test_a13_expired_attempt_uses_only_server_received_answers(client, app):
    _a13_deadline(client, app)


def test_a14_question_reports_exclude_only_the_selected_reference_score(client, app):
    _a14_report(client, app)


def test_a15_timeout_retry_and_cancel_keep_partial_work_safe(client, app, monkeypatch):
    _a15_parse_retry(app, client, monkeypatch)
    _a15_cancel(client, app)


def test_a16_objective_and_numeric_grading_follow_declared_rules():
    _a16_objective()
    _a16_numeric()


def test_a17_integer_difficulty_allocation_matches_the_five_blueprint_rows():
    _a17_difficulty()


def test_a18_repeat_submission_and_generation_keys_are_idempotent(client, app):
    _a18_submit_idempotency(client, app)
    _a18_generation_idempotency(client, app)
    _a18_nonrepeat(client, app)


def test_a19_responsive_browser_scenario_is_registered():
    source = REPOSITORY_ROOT / "apps" / "web" / "tests" / "e2e" / "responsive.spec.ts"
    assert source.is_file()
    assert "360" in source.read_text(encoding="utf-8")


def test_a20_answer_limit_browser_scenario_is_registered():
    source = REPOSITORY_ROOT / "apps" / "web" / "tests" / "e2e" / "answer-limits.spec.ts"
    assert source.is_file()
    assert "8000" in source.read_text(encoding="utf-8")


def test_a21_async_purge_clears_all_course_data_and_records_sla(client, app, caplog):
    _a21_full_purge(client, app)
    _a21_deadline(app, client, caplog)


def test_a22_uncovered_exam_scope_is_explicitly_blocked(client, app):
    _a22_scope_gap(client, app)
