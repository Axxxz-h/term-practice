import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

from app.domain.blueprint import allocate_difficulty
from app.domain.grading import OBJECTIVE_CONTROLS
from app.domain.question import Exam, Question, QuestionDraft, ValidationError
from app.domain.question_report import EmptyQuestionReportLookup, QuestionReportLookup

DIFFICULTIES = ("基础", "常规", "综合")
MIN_GROUNDED_BIGRAM_COVERAGE = 0.65
MIN_GROUNDED_ANCHOR_CHARS = 4
MIN_STEM_BIGRAM_COVERAGE = 0.14
_FRAMING_PHRASES = tuple(
    sorted(
        (
            "根据所引材料",
            "根据所引片段",
            "综上所述",
            "由此可知",
            "可以看出",
            "定义表明",
            "定义说明",
            "数学条件",
            "充要条件",
            "结论",
            "过程",
            "依据",
            "答案",
            "解析",
            "步骤",
            "理由",
            "证明",
            "分析",
            "表明",
            "具体包括",
            "包括如下",
            "列出了",
            "列举了",
            "明确列出",
            "明确写出",
            "明确说明",
            "明确提到",
            "明确指出",
            "根据材料",
            "根据原文",
            "材料指出",
            "原文指出",
            "片段指出",
            "材料说明",
            "原文说明",
            "片段说明",
            "材料明确",
            "原文明确",
            "材料原句",
            "原句",
            "原话",
            "列表中",
            "列表",
            "表中",
            "表格中",
            "学习要点",
            "知识点",
            "主要内容",
            "具体内容",
            "如下所示",
            "材料中",
            "原文中",
            "片段中",
            "这表明",
            "这说明",
            "总之",
            "可见",
            "因此",
            "所以",
            "综上",
            "其中",
            "之一",
            "以及",
            "并且",
            "而且",
            "同时",
            "另外",
            "此外",
            "材料",
            "原文",
            "片段",
            "课件",
            "讲义",
            "教材",
            "课本",
            "幻灯片",
            "页面",
            "文本",
            "文中",
            "题干",
            "题目",
            "明确",
            "列出",
            "指出",
            "提到",
            "说明",
            "写明",
            "写道",
            "内容",
            "要点",
            "如下",
            "以下",
            "包括",
            "包含",
            "这",
            "的",
            "是",
            "了",
            "有",
            "为",
            "即",
            "等",
            "和",
            "与",
            "及",
        ),
        key=len,
        reverse=True,
    )
)
_CLAUSE_SPLIT_PATTERN = re.compile(r"[，,。；;：:！!？?\n、]+")
_ENUMERATION_MARKER_PATTERN = re.compile(
    r"(?:第\s*[（(]?\d+[)）]?\s*(?:条|项|点)|[（(]\s*\d+\s*[)）])"
)
_STEM_FRAMING_PHRASES = tuple(
    sorted(
        (
            "根据课程材料",
            "根据所给材料",
            "根据所提供的",
            "根据提供的",
            "根据材料",
            "根据原文",
            "结合材料",
            "学习要点",
            "知识点",
            "下列关于",
            "下列说法",
            "以下说法",
            "哪一项",
            "最恰当",
            "最合适",
            "不正确",
            "不属于",
            "本页面",
            "本章",
            "本节",
            "本页",
            "章节",
            "内容",
            "要求",
            "需要",
            "应该",
            "掌握",
            "理解",
            "熟悉",
            "了解",
            "提供",
            "属于",
            "范围",
            "哪些",
            "关于",
            "对于",
            "结合",
            "根据",
            "下列",
            "以下",
            "哪项",
            "哪个",
            "哪种",
            "正确",
            "错误",
            "说法",
            "描述",
            "叙述",
            "表述",
            "选项",
            "题目",
            "问题",
            "课程",
            "材料",
            "原文",
            "片段",
            "页面",
            "选择",
            "判断",
            "说明",
            "请",
        ),
        key=len,
        reverse=True,
    )
)
_NUMBER_PATTERN = re.compile(r"\d+(?:\.\d+)?")
_ENGLISH_CONSTRAINT_PATTERN = re.compile(
    r"\b(?:not|no|never|none|without|cannot|only|all|always|must|unique|every|any)\b",
    re.IGNORECASE,
)
_CHINESE_CONSTRAINT_MARKERS = (
    "不",
    "非",
    "无",
    "未",
    "没",
    "仅",
    "只",
    "总",
    "必",
    "绝",
    "唯",
    "所有",
    "任何",
    "永远",
    "完全",
    "一定",
    "唯一",
    "总是",
)


class ExamValidator:
    def __init__(self, report_lookup: QuestionReportLookup | None = None) -> None:
        self.report_lookup = report_lookup or EmptyQuestionReportLookup()

    def validate_question(
        self,
        question: Question,
        evidence_by_id: dict,
        allowed_focus_ids: set[str],
        row: dict,
        course_id: str = "",
        expected_difficulty: str | None = None,
    ) -> list[ValidationError]:
        draft = question.draft
        errors: list[ValidationError] = []
        sources = [evidence_by_id.get(source_id) for source_id in draft.evidence_ids]
        if not sources or any(source is None or not source.available for source in sources):
            errors.append(ValidationError("source_missing", "题目缺少有效材料出处", draft.id))
        elif course_id and any(source.course_id != course_id for source in sources):
            errors.append(
                ValidationError("source_out_of_course", "题目来源不属于当前课程", draft.id)
            )

        if not draft.focus_id or draft.focus_id not in allowed_focus_ids:
            errors.append(
                ValidationError("focus_out_of_scope", "题目重点不属于当前课程重点", draft.id)
            )
        if draft.type_name != row.get("type_name") or draft.control != row.get("control"):
            errors.append(
                ValidationError("type_mismatch", "题目题型或作答控件与蓝图不一致", draft.id)
            )
        if draft.points != _decimal(row.get("points_per_question")):
            errors.append(ValidationError("points_mismatch", "题目分值与蓝图不一致", draft.id))
        if draft.difficulty not in DIFFICULTIES:
            errors.append(
                ValidationError("difficulty_invalid", "题目难度不属于蓝图支持的档位", draft.id)
            )
        if expected_difficulty and draft.difficulty != expected_difficulty:
            errors.append(
                ValidationError(
                    "difficulty_slot_mismatch", "题目难度与蓝图分配的题位不一致", draft.id
                )
            )
        if draft.answer is None or draft.answer == "" or draft.answer == [] or draft.answer == {}:
            errors.append(ValidationError("answer_missing", "题目没有可用答案", draft.id))

        if draft.control in {"single_choice", "multi_select"}:
            options_valid = (
                len(draft.options) == 4
                and all(isinstance(item, str) and item.strip() and len(item) <= 200 for item in draft.options)
                and len(set(draft.options)) == 4
            )
            if not options_valid:
                errors.append(
                    ValidationError(
                        "options_invalid",
                        "选择题必须提供四个互不相同的非空选项，每项不超过 200 字",
                        draft.id,
                    )
                )
        elif draft.options:
            errors.append(
                ValidationError(
                    "options_unexpected",
                    "非选择题不应包含选项",
                    draft.id,
                )
            )

        if draft.control in OBJECTIVE_CONTROLS:
            if draft.control == "single_choice" and (
                not isinstance(draft.answer, str)
                or draft.answer not in draft.options
                or len(draft.options) < 2
            ):
                errors.append(
                    ValidationError("answer_invalid", "单选答案必须是唯一有效选项", draft.id)
                )
            if draft.control == "multi_select" and (
                not isinstance(draft.answer, list)
                or not draft.answer
                or any(item not in draft.options for item in draft.answer)
                or len(set(draft.answer)) != len(draft.answer)
            ):
                errors.append(
                    ValidationError("answer_invalid", "多选答案必须是有效且不重复的选项", draft.id)
                )
            if (
                draft.control == "multi_select"
                and isinstance(draft.answer, list)
                and isinstance(draft.options, tuple)
                and len(draft.options) == 4
                and len(draft.answer) == len(set(draft.answer))
                and all(item in draft.options for item in draft.answer)
                and not 2 <= len(draft.answer) <= 3
            ):
                errors.append(
                    ValidationError(
                        "answer_count_invalid",
                        "多项选择题必须设置 2 至 3 个正确选项，并保留至少一个错误干扰项",
                        draft.id,
                    )
                )
            if draft.control == "true_false" and not isinstance(draft.answer, bool):
                errors.append(ValidationError("answer_invalid", "判断题答案必须为布尔值", draft.id))

        if row.get("scoring_mode") == "rubric":
            rubric_total = sum((item.points for item in draft.rubric), start=Decimal(0))
            if (
                not draft.rubric
                or any(
                    not item.name.strip() or not item.points.is_finite() or item.points <= 0
                    for item in draft.rubric
                )
                or rubric_total != draft.points
            ):
                errors.append(
                    ValidationError("rubric_sum_mismatch", "量表采分点合计不等于题分", draft.id)
                )
        elif draft.rubric:
            errors.append(
                ValidationError("rubric_unexpected", "自动判分题不应包含主观量表", draft.id)
            )

        if sources and all(source is not None and source.available for source in sources):
            answer_text = _answer_text(draft)
            source_texts = [evidence_by_id[item].text for item in draft.answer_evidence_ids]
            explanation_sources = [
                evidence_by_id[item].text for item in draft.explanation_evidence_ids
            ]
            if draft.control == "true_false" and isinstance(draft.answer, bool):
                answer_supported = _consistent_statement(draft, source_texts)
            elif draft.control == "multi_select" and isinstance(draft.answer, list):
                answer_supported = bool(draft.answer) and all(
                    _grounded_claim_supported(item, source_texts) for item in draft.answer
                )
            elif draft.control == "single_choice":
                answer_supported = bool(answer_text) and _grounded_claim_supported(
                    answer_text, source_texts
                )
            else:
                # Subjective reference answers may faithfully summarize the cited source,
                # but must not introduce unsupported facts or constraints.
                answer_supported = bool(answer_text) and _grounded_claim_supported(
                    answer_text, source_texts
                )
            if not answer_supported:
                errors.append(
                    ValidationError(
                        "answer_not_supported", "参考答案无法在所引材料中找到依据", draft.id
                    )
                )
            if (
                draft.control in {"single_choice", "multi_select"}
                and isinstance(draft.options, tuple)
                and len(draft.options) == 4
                and not any(
                    marker in draft.text
                    for marker in ("错误", "不正确", "不属于", "不是", "除外", "不符合")
                )
            ):
                selected_answers = (
                    set(draft.answer)
                    if isinstance(draft.answer, list)
                    else {draft.answer}
                    if isinstance(draft.answer, str)
                    else set()
                )
                compact_sources = [re.sub(r"\s+", "", source) for source in source_texts]
                quoted_distractors = [
                    option
                    for option in draft.options
                    if option not in selected_answers
                    and len(re.sub(r"\s+", "", option)) >= 6
                    and any(re.sub(r"\s+", "", option) in source for source in compact_sources)
                ]
                if quoted_distractors:
                    offending = quoted_distractors[0]
                    errors.append(
                        ValidationError(
                            "ambiguous_options",
                            f"未选选项“{offending[:80]}”在原文中有直接表述，"
                            "请把该干扰项改写成明确错误的说法（如相反结论或错误条件）",
                            draft.id,
                        )
                    )
            if not _grounded_claim_supported(draft.explanation, explanation_sources):
                errors.append(
                    ValidationError(
                        "explanation_not_supported", "解析无法在所引材料中找到依据", draft.id
                    )
                )
            if not _stem_supported(
                draft.text, [source.text for source in sources if source is not None]
            ):
                errors.append(
                    ValidationError(
                        "question_not_supported", "题干考查内容无法与所引材料建立关联", draft.id
                    )
                )

        fingerprint = question_fingerprint(draft)
        if self.report_lookup.is_blocked(fingerprint, course_id):
            errors.append(
                ValidationError("reported_question", "题目已被举报，不能进入新卷", draft.id)
            )
        return errors

    def validate(
        self,
        exam: Exam,
        evidence_by_id: dict | None = None,
        focus_ids: set[str] | None = None,
    ) -> list[ValidationError]:
        evidence_by_id = evidence_by_id or {}
        focus_ids = focus_ids or set()
        rows = exam.blueprint_payload.get("rows", [])
        errors: list[ValidationError] = []
        expected_count = sum(int(row.get("question_count", 0)) for row in rows)
        if len(exam.questions) != expected_count:
            errors.append(ValidationError("question_count_mismatch", "题数与蓝图不一致"))
        expected_total = sum(
            (
                _decimal(row.get("question_count", 0)) * _decimal(row.get("points_per_question"))
                for row in rows
            ),
            start=Decimal(0),
        )
        if exam.total_score != expected_total:
            errors.append(ValidationError("total_score_mismatch", "总分与蓝图不一致"))

        by_type: dict[str, list[Question]] = {}
        for item in exam.questions:
            by_type.setdefault(item.draft.type_name, []).append(item)
        expected_types = {row.get("type_name") for row in rows}
        if set(by_type) - expected_types:
            errors.append(ValidationError("unexpected_question_type", "试卷含有蓝图之外的题型"))
        for row in rows:
            items = by_type.get(row.get("type_name"), [])
            if len(items) != int(row.get("question_count", 0)):
                errors.append(
                    ValidationError(
                        "type_count_mismatch", f"题型 {row.get('type_name')} 的题数与蓝图不一致"
                    )
                )
            percentages = tuple(row.get("difficulty_percentages", [60, 30, 10]))
            expected_difficulties = allocate_difficulty(
                int(row.get("question_count", 0)), percentages
            )
            actual_difficulties = tuple(
                sum(item.draft.difficulty == name for item in items) for name in DIFFICULTIES
            )
            if actual_difficulties != expected_difficulties:
                errors.append(
                    ValidationError(
                        "difficulty_mismatch", f"题型 {row.get('type_name')} 的难度分配与蓝图不一致"
                    )
                )
            slot_difficulties = [
                name
                for name, count in zip(DIFFICULTIES, expected_difficulties)
                for _ in range(count)
            ]
            for item, expected_difficulty in zip(items, slot_difficulties, strict=False):
                errors.extend(
                    self.validate_question(
                        item,
                        evidence_by_id,
                        focus_ids,
                        row,
                        exam.course_id,
                        expected_difficulty,
                    )
                )
        return errors


def question_fingerprint(draft: QuestionDraft) -> str:
    import hashlib

    canonical = "|".join(
        (
            draft.type_name.casefold(),
            draft.control,
            _compact(draft.text),
            _compact(draft.answer if isinstance(draft.answer, str) else repr(draft.answer)),
            draft.focus_id or "",
        )
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _answer_text(draft: QuestionDraft) -> str:
    if draft.control in {"single_choice", "multi_select"}:
        selected = draft.answer if isinstance(draft.answer, list) else [draft.answer]
        return " ".join(item for item in selected if isinstance(item, str))
    if isinstance(draft.answer, str):
        return draft.answer
    if isinstance(draft.answer, dict):
        return " ".join(str(item) for item in draft.answer.values())
    return ""


def _supported(claim: str, sources: list[str]) -> bool:
    normalized = _compact(claim)
    if len(normalized) < 2:
        return False
    return any(normalized in _compact(source) for source in sources)


_MATH = re.compile(r"<=|>=|!=|[<>≥≤≠=±×÷∓^]|(?<=\w)[+*/-](?=\w)|[-+](?=\d)")
_MATH_EQUIVALENTS = str.maketrans({"−": "-", "≤": "<=", "≥": ">=", "≠": "!="})


def _preserves_math(text: str, sources: list[str]) -> bool:
    def normalized(value: str) -> str:
        return re.sub(r"\s+", "", value.translate(_MATH_EQUIVALENTS))

    claim = normalized(text)
    for match in _MATH.finditer(claim):
        # Match the operands as well: the same symbol elsewhere proves nothing.
        left = re.search(r"[a-zA-Z0-9_.]+$", claim[:match.start()])
        right = re.match(r"[a-zA-Z0-9_.]+", claim[match.end():])
        fragment = (left[0] if left else "") + match[0] + (right[0] if right else "")
        if not any(fragment in normalized(source) for source in sources):
            return False
    return True


def _consistent_statement(draft: QuestionDraft, sources: list[str]) -> bool:
    statement = re.sub(r"^(?:根据材料[，,：:]?|判断[：:]?)", "", draft.text)
    statement = re.sub(r"[吗么？?。\s]+$", "", statement)
    if draft.answer and not _preserves_math(statement, sources):
        return False
    # Compare complete propositions. Mere substring matches lose leading negation.
    def phrase(value: str) -> str:
        return re.sub(r"[\s，,：:]", "", value.translate(_MATH_EQUIVALENTS))

    claim = phrase(statement)
    clauses = {phrase(c) for source in sources for c in re.split(r"[。；;！？!?\n]", source)}
    if claim in clauses:
        return bool(draft.answer)
    polarity = re.compile(r"并不|没有|不|未|非")
    for clause in clauses:
        if (polarity.sub("", claim) == polarity.sub("", clause)
                and abs(len(polarity.findall(claim)) - len(polarity.findall(clause))) == 1):
            return not draft.answer
    # A paraphrase still undergoes independent stem and explanation checks.
    return True


def _grounded_claim_supported(claim: str, sources: list[str]) -> bool:
    """Accept verbatim quotes or faithful summaries built from the cited source.

    Real responses naturally add brief framing around quoted points (for example
    "学习要点包括：……") and may connect parallel bullet points with punctuation.
    Each substantive clause after removing that framing must still be largely
    built from the cited source. Invented facts, changed polarity, unsupported
    numbers, or unbounded additions are rejected.
    """
    raw_claim = claim.strip()
    normalized = _compact(raw_claim)
    if len(normalized) < 2:
        return False
    if not _preserves_math(raw_claim, sources):
        return False
    normalized_sources = [_compact(source) for source in sources]
    normalized_sources = [source for source in normalized_sources if source]
    if not normalized_sources:
        return False
    if any(normalized in source for source in normalized_sources):
        return True
    if _introduces_unsupported_constraints(raw_claim, sources):
        return False
    if _truncates_source_enumeration(raw_claim, sources):
        return False

    framed_sources = [_strip_framing(source) for source in sources]
    framed_sources = [source for source in framed_sources if source]
    if not framed_sources:
        return False
    source_bigrams: set[str] = set()
    for source in framed_sources:
        source_bigrams.update(source[index : index + 2] for index in range(len(source) - 1))

    substantive_clauses = 0
    for raw_clause in _CLAUSE_SPLIT_PATTERN.split(raw_claim):
        clause = _strip_framing(raw_clause)
        if len(clause) < 2:
            continue
        substantive_clauses += 1
        if any(clause in source for source in framed_sources):
            continue
        if len(clause) < MIN_GROUNDED_ANCHOR_CHARS:
            return False
        clause_bigrams = {clause[index : index + 2] for index in range(len(clause) - 1)}
        if not clause_bigrams:
            return False
        coverage = len(clause_bigrams & source_bigrams) / len(clause_bigrams)
        if coverage < MIN_GROUNDED_BIGRAM_COVERAGE and not (
            coverage >= 0.5
            and len(clause) <= 10
            and any(
                len(clause) - suffix_length <= 3
                and any(clause[-suffix_length:] in source for source in framed_sources)
                for suffix_length in range(len(clause) - 1, MIN_GROUNDED_ANCHOR_CHARS - 1, -1)
            )
        ):
            return False
        if not any(
            SequenceMatcher(None, clause, source, autojunk=False)
            .find_longest_match()
            .size
            >= MIN_GROUNDED_ANCHOR_CHARS
            for source in framed_sources
        ):
            return False
    return substantive_clauses > 0


def _strip_framing(value: str) -> str:
    text = _ENUMERATION_MARKER_PATTERN.sub("", value)
    for phrase in _FRAMING_PHRASES:
        text = text.replace(phrase, "")
    return _compact(text)


def _truncates_source_enumeration(claim: str, sources: list[str]) -> bool:
    """Reject claims that narrow a source's multi-item dependency list to only its first item."""
    markers = ("只依赖于", "仅依赖于", "只取决于", "仅取决于", "只依赖", "仅依赖", "仅取于")
    claim_text = re.sub(r"\s+", "", claim)
    for marker in markers:
        index = claim_text.find(marker)
        if index < 0:
            continue
        claim_tail = claim_text[index + len(marker) :]
        if len(claim_tail) < 4:
            continue
        for source in sources:
            source_text = re.sub(r"\s+", "", source)
            source_index = source_text.find(marker)
            if source_index < 0:
                continue
            source_tail = source_text[source_index + len(marker) :]
            if not source_tail.startswith(claim_tail):
                continue
            remainder = source_tail[len(claim_tail) :]
            if remainder and remainder[0] in "、,，和及与" and len(remainder) >= 2:
                return True
    return False


def _introduces_unsupported_constraints(claim: str, sources: list[str]) -> bool:
    claim_text = claim.casefold()
    source_text = "\n".join(sources).casefold()
    for marker in _CHINESE_CONSTRAINT_MARKERS:
        if claim_text.count(marker) > source_text.count(marker):
            return True
    if len(_ENGLISH_CONSTRAINT_PATTERN.findall(claim_text)) > len(
        _ENGLISH_CONSTRAINT_PATTERN.findall(source_text)
    ):
        return True
    # Enumeration prefixes such as "(1)" are formatting, not new factual claims.
    claim_without_enumeration = re.sub(
        r"^\s*[（(]?\d+[)）.、]\s*", "", claim_text, count=1
    )
    claim_numbers = Counter(_NUMBER_PATTERN.findall(claim_without_enumeration))
    source_numbers = Counter(_NUMBER_PATTERN.findall(source_text))
    return any(count > source_numbers[token] for token, count in claim_numbers.items())


def _strip_stem_framing(value: str) -> str:
    text = value
    for phrase in (*_STEM_FRAMING_PHRASES, *_FRAMING_PHRASES):
        text = text.replace(phrase, "")
    return _compact(text)


def _stem_supported(claim: str, sources: list[str]) -> bool:
    normalized = _strip_stem_framing(claim)
    generic_reference = any(
        marker in claim
        for marker in ("材料", "原文", "片段", "课程", "学习要点", "要点", "本章", "本页", "章节", "知识点", "下列", "以下")
    )
    # Stems such as "根据材料，下列哪些说法正确？" intentionally put all
    # subject matter in the options; they still need a reference to the source.
    if len(normalized) < 4:
        return generic_reference
    claim_bigrams = {normalized[index : index + 2] for index in range(len(normalized) - 1)}
    for source in sources:
        normalized_source = _strip_framing(source)
        if normalized in normalized_source:
            return True
        source_bigrams = {
            normalized_source[index : index + 2]
            for index in range(max(len(normalized_source) - 1, 0))
        }
        if (
            claim_bigrams
            and source_bigrams
            and len(claim_bigrams & source_bigrams) / len(claim_bigrams)
            >= MIN_STEM_BIGRAM_COVERAGE
        ):
            return True
    return False


def _compact(value: str) -> str:
    return re.sub(r"[^\w]+", "", value.casefold(), flags=re.UNICODE)


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("NaN")
