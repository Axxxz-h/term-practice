from app.services.attempt_service import AttemptService


def test_answer_limits_count_unicode_code_points_without_truncating() -> None:
    assert AttemptService._answer_within_limit("short_text", "中" * 2000)
    assert not AttemptService._answer_within_limit("short_text", "中" * 2001)
    assert AttemptService._answer_within_limit("long_text", "中" * 8000)
    assert not AttemptService._answer_within_limit("long_text", "中" * 8001)
    assert not AttemptService._answer_within_limit("short_text", 123)


def test_choice_answers_have_bounded_shape() -> None:
    assert AttemptService._answer_within_limit("single_choice", "A")
    assert AttemptService._answer_within_limit("multi_select", ["A", "B"])
    assert AttemptService._answer_within_limit("true_false", True)
    assert not AttemptService._answer_within_limit("multi_select", "A")
    assert not AttemptService._answer_within_limit("multi_select", ["A" * 201])
