from dataclasses import dataclass
from decimal import Decimal

from app.domain.question import QuestionRecord


@dataclass(frozen=True)
class RubricFeedback:
    status: str
    points_awarded: Decimal
    feedback: str


class RubricFeedbackService:
    """Provider boundary for subjective reference scoring.

    The first release keeps the answer and exposes an explicit self-check path when no
    trusted scoring provider is configured.
    """

    def evaluate(self, question: QuestionRecord, answer: object) -> RubricFeedback:
        del answer
        return RubricFeedback(
            status="needs_review",
            points_awarded=Decimal(0),
            feedback="参考评分暂不可用，请对照采分量表自勾或手动标记。",
        )
