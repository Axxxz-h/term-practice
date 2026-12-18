from dataclasses import dataclass
from typing import Protocol


class QuestionReportLookup(Protocol):
    def is_blocked(self, question_fingerprint: str, course_id: str) -> bool: ...


@dataclass(frozen=True)
class EmptyQuestionReportLookup:
    def is_blocked(self, question_fingerprint: str, course_id: str) -> bool:
        return False
