import pytest

from app.domain.blueprint import allocate_difficulty


def test_default_31_question_blueprint_matches_published_row_allocations() -> None:
    assert [allocate_difficulty(count, (60, 30, 10)) for count in (10, 5, 10, 4, 2)] == [
        (6, 3, 1),
        (3, 2, 0),
        (6, 3, 1),
        (3, 1, 0),
        (1, 1, 0),
    ]


def test_remainder_ties_follow_basic_regular_comprehensive_order() -> None:
    assert allocate_difficulty(1, (34, 33, 33)) == (1, 0, 0)
    assert allocate_difficulty(2, (0, 50, 50)) == (0, 1, 1)


def test_zero_question_difficulty_rows_are_allowed() -> None:
    assert allocate_difficulty(0, (60, 30, 10)) == (0, 0, 0)


@pytest.mark.parametrize(
    ("question_count", "percentages"),
    [(-1, (60, 30, 10)), (1, (50, 30, 10)), (1, (-1, 50, 51)), (1, (50, 30))],
)
def test_invalid_difficulty_input_is_rejected(question_count, percentages) -> None:
    with pytest.raises(ValueError):
        allocate_difficulty(question_count, percentages)
