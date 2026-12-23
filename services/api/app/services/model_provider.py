import json
import re
from typing import Any, Protocol

from app.domain.question import EvidenceChunk, QuestionDraft


class ModelProviderError(RuntimeError):
    pass


class ModelProvider(Protocol):
    def generate_json(
        self,
        schema: dict[str, Any],
        evidence_chunks: list[EvidenceChunk],
        blueprint_row: dict[str, Any],
    ) -> QuestionDraft: ...


class UnavailableModelProvider:
    def generate_json(
        self,
        schema: dict[str, Any],
        evidence_chunks: list[EvidenceChunk],
        blueprint_row: dict[str, Any],
    ) -> QuestionDraft:
        raise ModelProviderError("尚未配置出题模型服务")


class FakeModelProvider:
    def __init__(
        self, responses: list[dict[str, Any]] | None = None, *, timeout: bool = False
    ) -> None:
        self.responses = list(responses or [])
        self.calls: list[tuple[dict[str, Any], list[EvidenceChunk], dict[str, Any]]] = []
        self.timeout = timeout

    def generate_json(
        self,
        schema: dict[str, Any],
        evidence_chunks: list[EvidenceChunk],
        blueprint_row: dict[str, Any],
    ) -> QuestionDraft:
        self.calls.append((schema, list(evidence_chunks), dict(blueprint_row)))
        if self.timeout:
            raise ModelProviderError("模型响应超时")
        if self.responses:
            response = self.responses.pop(0)
        else:
            source = evidence_chunks[0]
            control = blueprint_row["control"]
            focus = blueprint_row.get("focus_point") or {}
            excerpt = focus.get("explanation", "")
            text = excerpt if excerpt and excerpt in source.text else source.text
            if control in {"single_choice", "multi_select"}:
                text = text[:200]
            answer: Any = True if control == "true_false" else text
            options = (
                [
                    text,
                    "材料未提及的内容",
                    "与材料无关的说法",
                    "无法从材料推出的结论",
                ]
                if control in {"single_choice", "multi_select"}
                else []
            )
            if control == "multi_select":
                # Demo selections must be distinct excerpts, even for a single sentence.
                parts = list(dict.fromkeys(
                    part.strip()[:200] for part in re.split(r"[。！？；，,;\n]", source.text)
                    if len(re.sub(r"\W", "", part)) >= 2
                ))
                parts.sort(key=lambda part: part not in text)
                if len(parts) < 2:
                    text = text.strip().rstrip("。")
                    parts = [text[:len(text) // 2], text[len(text) // 2:]]
                answer = parts[:2]
                text = "。".join(answer)
                options = [answer[0], "材料未提及的内容", answer[1], "与材料无关的说法"]
            response = {
                "type_name": blueprint_row["type_name"],
                "control": control,
                "text": (f"根据材料，关于“{answer[0][:3]}…”的内容，哪些片段出自原文？"
                         if control == "multi_select" else f"根据材料回答：{text[:30]}"),
                "points": str(blueprint_row["points_per_question"]),
                "difficulty": blueprint_row.get("difficulty", "基础"),
                "answer": answer,
                "explanation": text,
                "focus_id": blueprint_row.get("focus_id"),
                "evidence_ids": [source.id],
                "answer_evidence_ids": [source.id],
                "explanation_evidence_ids": [source.id],
                "options": options,
                "rubric": [{"name": "要点", "points": str(blueprint_row["points_per_question"])}]
                if blueprint_row.get("scoring_mode") == "rubric"
                else [],
            }
        try:
            if isinstance(response, str):
                response = json.loads(response)
            return QuestionDraft.from_json(response, {chunk.id for chunk in evidence_chunks})
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            raise ModelProviderError(f"模型响应无效：{error}") from error


def call_with_timeout(
    provider: ModelProvider,
    schema: dict[str, Any],
    evidence_chunks: list[EvidenceChunk],
    row: dict[str, Any],
    timeout_seconds: float,
) -> QuestionDraft:
    # The provider owns its transport deadline; this boundary normalizes timeout errors.
    try:
        return provider.generate_json(schema, evidence_chunks, row)
    except TimeoutError as error:
        raise ModelProviderError("模型响应超时") from error
