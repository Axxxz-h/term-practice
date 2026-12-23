import json
import re
from dataclasses import replace
from time import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.blueprint import BlueprintVersion
from app.domain.course import Course
from app.domain.focus import (
    EvidenceReference,
    FocusEvidenceSnapshot,
    FocusPoint,
    FocusPriority,
    FocusReason,
    FocusVersion,
    parse_focus_candidates,
)
from app.domain.material import Material
from app.domain.source_chunk import SourceChunk
from app.repos.focus_repo import FocusRepository


class FocusError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class FocusVersionNotConfirmed(ValueError):
    pass


_CHAPTER_RE = re.compile(r"第\s*([0-9一二三四五六七八九十百零〇两]+)\s*章")
_QUOTED_TOPIC_RE = re.compile(r"[《“\"]([^》”\"]+)[》”\"]")
_BOILERPLATE_TOKENS = (
    "thanksforyourattention",
    "thanksforyourlistening",
    "thanksforwatching",
    "thankyouforyourattention",
    "thankyouforyourlistening",
    "thankyouforwatching",
    "questionsandanswers",
    "感谢各位老师",
    "感谢各位同学",
    "感谢聆听",
    "感谢观看",
    "感谢垂听",
    "感谢收看",
    "感谢大家",
    "谢谢聆听",
    "谢谢观看",
    "谢谢垂听",
    "谢谢收看",
    "谢谢大家",
    "谢谢老师",
    "谢谢同学",
    "敬请批评指正",
    "请批评指正",
    "下次再见",
    "thankyou",
    "thanks",
    "questions",
    "goodbye",
    "byebye",
    "感谢",
    "谢谢",
    "再见",
    "qa",
)


def is_boilerplate_text(value: str) -> bool:
    """Treat slide closing/cover filler (thanks, 感谢聆听, Q&A) as non-knowledge."""
    compact = _compact(value)
    if len(compact) < 2:
        return True
    residue = compact
    for token in _BOILERPLATE_TOKENS:
        residue = residue.replace(token, "")
    return not residue


def _number_key(value: str) -> str:
    if value.isdigit():
        return str(int(value))
    digits = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    if value in digits:
        return str(digits[value])
    if "百" in value:
        hundreds, rest = value.split("百", maxsplit=1)
        if hundreds not in digits or "百" in rest:
            return value
        remainder = _number_key(rest.lstrip("零〇")) if rest else "0"
        if not remainder.isdigit() or int(remainder) >= 100:
            return value
        return str(digits[hundreds] * 100 + int(remainder))
    if "十" in value:
        tens, ones = value.split("十", maxsplit=1)
        return str((digits.get(tens, 1) * 10) + digits.get(ones, 0))
    return value


def _compact(value: str) -> str:
    return re.sub(r"[\s\W_]+", "", value, flags=re.UNICODE).casefold()


def _chapter_number(value: str) -> str | None:
    match = _CHAPTER_RE.search(value)
    return _number_key(match.group(1)) if match else None


_NUM = r"[0-9一二三四五六七八九十百零〇两]{1,6}"
_INTERVAL = re.compile(rf"第\s*({_NUM})\s*章?\s*(?:至|到|[-—–~～])\s*第?\s*({_NUM})\s*章")
_PREFIX = re.compile(rf"前\s*({_NUM})\s*章")
_LIST = re.compile(rf"第\s*({_NUM}(?:\s*[、,，]\s*{_NUM})+)\s*章")


def expand_scope(scope: str) -> str:
    def interval(start: str, end: str, original: str) -> str:
        lo, hi = _number_key(start), _number_key(end)
        if lo.isdigit() and hi.isdigit() and 0 <= int(hi) - int(lo) < 200:
            return "、".join(f"第{i}章" for i in range(int(lo), int(hi) + 1))
        return original

    scope = _INTERVAL.sub(lambda m: interval(m[1], m[2], m[0]), scope)
    scope = _PREFIX.sub(lambda m: interval("1", m[1], m[0]), scope)
    return _LIST.sub(lambda m: "、".join(
        f"第{n}章" for n in re.split(r"\s*[、,，]\s*", m[1])
    ), scope)


def scope_chapters(scope: str) -> list[int]:
    numbers = (_number_key(m[1]) for m in _CHAPTER_RE.finditer(expand_scope(scope)))
    return sorted({int(n) for n in numbers if n.isdigit()})


def find_scope_gaps(scope: str, evidence: list[EvidenceReference]) -> list[dict]:
    if not scope.strip():
        return []
    scope = expand_scope(scope)
    available_numbers = {_chapter_number(item.unit_key) for item in evidence}
    available_numbers.update(_chapter_number(str(item.location)) for item in evidence)
    available_numbers.update(_chapter_number(item.text) for item in evidence)
    gaps: list[dict] = []
    for match in _CHAPTER_RE.finditer(scope):
        number = _number_key(match.group(1))
        if number not in available_numbers:
            gaps.append(
                {
                    "kind": "material_gap",
                    "requested_scope": f"第{match.group(1)}章",
                    "message": "该考试范围没有对应的可用材料，请补传或缩小范围。",
                }
            )
    available_text = "\n".join(f"{item.unit_key}\n{item.text}" for item in evidence)
    explicit_topics = _scope_topics(scope)
    for topic in explicit_topics:
        if len(_compact(topic)) < 2:
            continue
        if _compact(topic) not in _compact(available_text):
            gaps.append(
                {
                    "kind": "material_gap",
                    "requested_scope": topic,
                    "message": "该考试范围没有对应的可用材料，请补传或缩小范围。",
                }
            )
    unique_gaps = {}
    for gap in gaps:
        unique_gaps.setdefault(gap["requested_scope"], gap)
    return list(unique_gaps.values())


def _scope_topics(scope: str) -> list[str]:
    remainder = _CHAPTER_RE.sub(" ", scope)
    remainder = re.sub(r"^(考试范围|考查范围|范围)\s*[:：]?", "", remainder.strip())
    topics = []
    for item in re.split(r"[,，、;；/\n]+|\s+和\s+", remainder):
        topic = item.strip(" \t:：()（）《》“”\"'")
        if topic and topic not in {"及", "以及", "相关内容", "全部", "全书", "到", "至", "-", "—"}:
            topics.append(topic)
    return list(dict.fromkeys(topics))


def filter_evidence_for_scope(
    exam_scope: str, evidence: dict[str, EvidenceReference]
) -> dict[str, EvidenceReference]:
    exam_scope = expand_scope(exam_scope)
    chapter_numbers = {_number_key(match.group(1)) for match in _CHAPTER_RE.finditer(exam_scope)}
    if chapter_numbers:
        matching = {
            key: item
            for key, item in evidence.items()
            if _chapter_number(item.unit_key) in chapter_numbers
            or _chapter_number(str(item.location)) in chapter_numbers
            or _chapter_number(item.text) in chapter_numbers
        }
        if not matching:
            topics = _scope_topics(exam_scope)
            matching = {
                key: item
                for key, item in evidence.items()
                if any(
                    len(_compact(topic)) >= 2
                    and _compact(topic)
                    in _compact(f"{item.unit_key}\n{item.location}\n{item.text}")
                    for topic in topics
                )
            }
        return matching
    topics = _scope_topics(exam_scope)
    if topics:
        return {
            key: item
            for key, item in evidence.items()
            if any(
                len(_compact(topic)) >= 2
                and _compact(topic) in _compact(f"{item.unit_key}\n{item.text}")
                for topic in topics
            )
        }
    return evidence


class FocusService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = FocusRepository(db)

    def _owned_course(self, user_id: str, course_id: str, *, lock: bool = False) -> Course | None:
        query = select(Course).where(
            Course.id == course_id, Course.user_id == user_id, Course.deleted_at.is_(None)
        )
        if lock:
            query = query.with_for_update()
        return self.db.scalar(query)

    def has_owned_course(self, user_id: str, course_id: str) -> bool:
        return self._owned_course(user_id, course_id) is not None

    def _evidence(
        self, user_id: str, course_id: str, material_ids: list[str]
    ) -> dict[str, EvidenceReference]:
        owned_ids = set(
            self.db.scalars(
                select(Material.id).where(
                    Material.id.in_(material_ids),
                    Material.course_id == course_id,
                    Material.user_id == user_id,
                )
            )
        )
        if owned_ids != set(material_ids):
            raise FocusError(404, "所选材料不存在或不属于该课程。")
        rows = self.db.execute(
            select(SourceChunk, Material)
            .join(Material, Material.id == SourceChunk.material_id)
            .where(
                Material.course_id == course_id,
                Material.user_id == user_id,
                Material.id.in_(material_ids),
                SourceChunk.status.in_(["parsed", "transcribed"]),
            )
        ).all()
        result: dict[str, EvidenceReference] = {}
        for chunk, material in rows:
            text = (chunk.user_transcription or chunk.text or "").strip()
            if not text or not chunk.location:
                continue
            result[chunk.id] = EvidenceReference(
                id=chunk.id,
                unit_key=chunk.unit_key,
                material_name=material.original_name,
                location=chunk.location,
                text=text,
            )
        return result

    def recall(self, user_id: str, course_id: str) -> list[dict]:
        if not self.has_owned_course(user_id, course_id):
            raise FocusError(404, "课程不存在")
        material_ids = list(self.db.scalars(select(Material.id).where(
            Material.course_id == course_id, Material.user_id == user_id,
            Material.is_current.is_(True), Material.status.in_(["completed", "partial"]),
        )))
        evidence = self._evidence(user_id, course_id, material_ids)
        cards = []
        for candidate in self._default_candidates(evidence):
            chunk = evidence[candidate["evidence_ids"][0]]
            location = re.sub(
                r"^(page|slide|paragraph):(\d+)$",
                lambda match: f"第 {match[2]} " + {"page": "页", "slide": "张", "paragraph": "段"}[match[1]],
                chunk.unit_key,
            )
            cards.append({
                "id": str(len(cards)), "text": candidate["explanation"],
                "source": f"{chunk.material_name} · {location}",
            })
        return cards

    @staticmethod
    def _default_candidates(evidence: dict[str, EvidenceReference]) -> list[dict]:
        """Build review candidates fairly across every selected material.

        Earlier versions sliced the first 40 sentences globally, which meant a
        large first PPT could crowd out every later PPT/PDF. Here each material
        is scored independently and candidates are merged round-robin so every
        uploaded file contributes to the draft.
        """
        by_material: dict[str, list[EvidenceReference]] = {}
        for item in evidence.values():
            by_material.setdefault(item.material_name or "未命名材料", []).append(item)

        keyword_bonus = (
            "定义", "定理", "性质", "公式", "步骤", "区别", "联系", "条件",
            "分类", "包括", "是指", "称为", "作用", "原理", "方法", "特征",
        )
        per_material_candidates: list[list[dict]] = []
        for material_name in sorted(by_material):
            items = sorted(
                by_material[material_name],
                key=lambda entry: (
                    next((entry.location[k] for k in ("page", "slide", "paragraph")
                          if isinstance(entry.location.get(k), int)), 0),
                    json.dumps(entry.location, ensure_ascii=False, sort_keys=True), entry.id,
                ),
            )
            local_seen: dict[str, dict] = {}
            for item in items:
                sentences = [
                    part.strip()
                    for part in re.split(r"(?<=[。！？；\n])|\n", item.text)
                    if part.strip()
                ]
                for position, sentence in enumerate(sentences):
                    if is_boilerplate_text(sentence):
                        continue
                    compact = _compact(sentence)
                    if len(compact) < 6 or len(compact) > 600:
                        continue
                    if re.fullmatch(r"(第?\d+[页章节部分]?|page\d+|p\d+|\d+)", compact):
                        continue
                    if (
                        re.match(r"^第[一二三四五六七八九十百\d]+[章节讲课单元部分篇]", compact)
                        and not re.search(r"[。！？；]", sentence)
                        and len(compact) <= 12
                    ):
                        # 纯章节标题只用于定位，不应作为可考查的知识点。
                        continue
                    key = re.sub(r"\s+", "", sentence).casefold()
                    candidate = local_seen.get(key)
                    if candidate is None:
                        candidate = {
                            "title": sentence[:80],
                            "chapter": item.unit_key,
                            "explanation": sentence[:800],
                            "applicable_question_types": [],
                            "evidence_ids": [],
                            "_score": sum(token in sentence for token in keyword_bonus),
                            "_order": position,
                        }
                        local_seen[key] = candidate
                    if item.id not in candidate["evidence_ids"]:
                        candidate["evidence_ids"].append(item.id)
            # Preserve coverage of later pages by choosing a high-scoring sentence
            # in each consecutive band, instead of taking only the top 16 globally.
            pool = list(local_seen.values())
            budget = min(len(pool), max(16, min(40, (len(items) + 3) // 4)))
            ranked = []
            for i in range(budget):
                band = pool[i * len(pool) // budget : (i + 1) * len(pool) // budget]
                ranked.append(max(band, key=lambda entry: (entry["_score"], -entry["_order"])))
            per_material_candidates.append(ranked)

        # Merge round-robin across materials, de-duplicating identical sentences
        # found in multiple files while keeping every file's evidence attached.
        merged: dict[str, dict] = {}
        result: list[dict] = []
        max_total = min(80, max(40, 16 * len(per_material_candidates)))
        cursor = 0
        while len(result) < max_total:
            progressed = False
            for bucket in per_material_candidates:
                if cursor >= len(bucket):
                    continue
                candidate = bucket[cursor]
                progressed = True
                key = re.sub(r"\s+", "", candidate["title"]).casefold()
                existing = merged.get(key)
                if existing is None:
                    cleaned = {
                        name: value for name, value in candidate.items() if not name.startswith("_")
                    }
                    merged[key] = cleaned
                    result.append(cleaned)
                else:
                    for evidence_id in candidate["evidence_ids"]:
                        if evidence_id not in existing["evidence_ids"]:
                            existing["evidence_ids"].append(evidence_id)
                if len(result) >= max_total:
                    break
            if not progressed:
                break
            cursor += 1
        return result

    @staticmethod
    def _point_snapshot(point: FocusPoint) -> dict:
        return {
            "id": point.id,
            "title": point.title,
            "chapter": point.chapter,
            "explanation": point.explanation,
            "applicable_question_types": point.applicable_question_types,
            "priority": point.priority,
            "reason": point.reason,
            "evidence_ids": point.evidence_ids,
            "confirmation_status": point.confirmation_status,
            "teacher_confirmation": point.teacher_confirmation,
            "validation_errors": point.validation_errors,
        }

    def snapshot(self, version: FocusVersion) -> dict:
        points = self.repo.points(version.id)
        all_snapshot_rows = {point.id: self.repo.evidence_snapshots(point.id) for point in points}
        snapshot_rows = {point_id: rows for point_id, rows in all_snapshot_rows.items() if rows}
        snapshot_source_ids = {
            row.source_chunk_id for rows in snapshot_rows.values() for row in rows
        }
        live_status = (
            {
                source_id: state
                for source_id, state in self.db.execute(
                    select(SourceChunk.id, SourceChunk.status).where(
                        SourceChunk.id.in_(snapshot_source_ids)
                    )
                ).all()
            }
            if snapshot_source_ids
            else {}
        )
        evidence_ids = {
            evidence_id
            for point in points
            if point.id not in snapshot_rows
            for evidence_id in point.evidence_ids
        }
        evidence_by_id = {}
        if evidence_ids:
            rows = self.db.execute(
                select(SourceChunk, Material)
                .join(Material, Material.id == SourceChunk.material_id)
                .where(
                    SourceChunk.id.in_(evidence_ids),
                    Material.course_id == version.course_id,
                    Material.user_id == version.user_id,
                )
            ).all()
            evidence_by_id = {
                chunk.id: {
                    "id": chunk.id,
                    "material_name": material.original_name,
                    "unit_key": chunk.unit_key,
                    "location": chunk.location,
                    "text": chunk.user_transcription or chunk.text,
                    "available": chunk.status in {"parsed", "transcribed"},
                }
                for chunk, material in rows
            }
        return {
            "id": version.id,
            "course_id": version.course_id,
            "version": version.version,
            "status": version.status,
            "exam_scope": version.exam_scope,
            "material_version_ids": version.material_version_ids,
            "gaps": version.gaps,
            "created_at": version.created_at,
            "points": [
                {
                    **self._point_snapshot(item),
                    "evidence": (
                        [
                            {
                                "id": row.source_chunk_id,
                                "material_name": row.material_name,
                                "unit_key": row.unit_key,
                                "location": row.location,
                                "text": row.text,
                                "available": live_status.get(row.source_chunk_id)
                                in {"parsed", "transcribed"},
                            }
                            for row in snapshot_rows[item.id]
                        ]
                        if item.id in snapshot_rows
                        else [
                            evidence_by_id.get(evidence_id, {"id": evidence_id, "available": False})
                            for evidence_id in item.evidence_ids
                        ]
                    ),
                }
                for item in points
            ],
        }

    def extract_focus(
        self,
        user_id: str,
        course_id: str,
        material_version_ids: list[str],
        blueprint_version_id: str,
        exam_scope: str,
        candidates: list[dict] | None = None,
    ) -> dict:
        if self._owned_course(user_id, course_id, lock=True) is None:
            raise FocusError(404, "课程不存在。")
        blueprint = self.db.scalar(
            select(BlueprintVersion).where(
                BlueprintVersion.id == blueprint_version_id,
                BlueprintVersion.course_id == course_id,
                BlueprintVersion.user_id == user_id,
                BlueprintVersion.status == "validated",
            )
        )
        if blueprint is None:
            raise FocusError(404, "已确认的考试蓝图不存在。")
        blueprint_scope = str(blueprint.payload.get("exam_scope", ""))
        if exam_scope and exam_scope != blueprint_scope:
            raise FocusError(409, "考试范围已保存在蓝图中，请从当前蓝图提取重点。")
        exam_scope = blueprint_scope
        evidence = self._evidence(user_id, course_id, material_version_ids)
        gaps = find_scope_gaps(exam_scope, list(evidence.values()))
        scoped_evidence = filter_evidence_for_scope(exam_scope, evidence)
        try:
            parsed = parse_focus_candidates(
                candidates if candidates is not None else self._default_candidates(scoped_evidence),
                scoped_evidence,
            )
        except (TypeError, ValueError) as error:
            raise FocusError(422, "重点提取结果格式无效，请检查材料后重试。") from error
        allowed_types = {
            row.get("type_name", "").strip()
            for row in blueprint.payload.get("rows", [])
            if isinstance(row, dict) and isinstance(row.get("type_name"), str)
        }
        parsed = [
            item
            if set(item.applicable_question_types) <= allowed_types
            else replace(
                item,
                validation_errors=(*item.validation_errors, "unsupported_question_type"),
            )
            for item in parsed
        ]
        version = FocusVersion(
            id=str(uuid4()),
            course_id=course_id,
            user_id=user_id,
            blueprint_version_id=blueprint_version_id,
            version=self.repo.next_version(course_id),
            status="draft",
            exam_scope=exam_scope,
            material_version_ids=list(material_version_ids),
            gaps=gaps,
            created_at=int(time()),
        )
        self.db.add(version)
        self.db.flush()
        for item in parsed:
            point = FocusPoint(
                id=item.id,
                focus_version_id=version.id,
                title=item.title,
                chapter=item.chapter,
                explanation=item.explanation,
                applicable_question_types=list(item.applicable_question_types),
                priority=item.priority.value,
                reason=item.reason.value,
                evidence_ids=list(item.evidence_ids),
                confirmation_status=item.confirmation_status,
                teacher_confirmation=item.teacher_confirmation,
                validation_errors=list(item.validation_errors),
            )
            self.db.add(point)
            self.db.flush()
            for evidence_id in item.evidence_ids:
                evidence = scoped_evidence[evidence_id]
                self.db.add(
                    FocusEvidenceSnapshot(
                        focus_point_id=point.id,
                        source_chunk_id=evidence.id,
                        material_name=evidence.material_name,
                        unit_key=evidence.unit_key,
                        location=evidence.location,
                        text=evidence.text,
                    )
                )
        self.db.commit()
        self.db.refresh(version)
        return self.snapshot(version)

    def confirm_focus(
        self,
        user_id: str,
        course_id: str,
        draft_version_id: str,
        point_ids: list[str],
        edits: list[dict],
    ) -> dict:
        if self._owned_course(user_id, course_id, lock=True) is None:
            raise FocusError(404, "课程不存在。")
        draft = self.db.scalar(
            select(FocusVersion).where(
                FocusVersion.id == draft_version_id,
                FocusVersion.course_id == course_id,
                FocusVersion.user_id == user_id,
                FocusVersion.status == "draft",
            )
        )
        if draft is None:
            raise FocusError(404, "重点草稿不存在。")
        if draft.gaps:
            raise FocusError(409, "考试范围存在材料缺口；请补充材料或缩小范围后重新整理。")
        source_points = {point.id: point for point in self.repo.points(draft.id)}
        edit_by_id = {item.get("point_id"): item for item in edits if isinstance(item, dict)}
        selected = [
            source_points[item] for item in dict.fromkeys(point_ids) if item in source_points
        ]
        if not selected:
            raise FocusError(409, "没有可以确认的重点；请补充材料或选择有出处的重点。")
        if any(point.validation_errors or not point.evidence_ids for point in selected):
            raise FocusError(409, "所选重点仍缺少可核对出处。")
        try:
            current_evidence = self._evidence(user_id, course_id, draft.material_version_ids)
        except FocusError as error:
            raise FocusError(409, "重点草稿引用的材料已不可用；请重新整理。") from error
        if any(not set(point.evidence_ids) <= set(current_evidence) for point in selected):
            raise FocusError(409, "重点草稿引用的材料片段已不可用；请重新整理。")
        frozen_by_point: dict[str, list[FocusEvidenceSnapshot]] = {}
        for source in selected:
            frozen_rows = self.repo.evidence_snapshots(source.id)
            frozen_by_id = {row.source_chunk_id: row for row in frozen_rows}
            if set(frozen_by_id) != set(source.evidence_ids):
                raise FocusError(409, "重点草稿的材料出处快照不完整；请重新整理。")
            for evidence_id in source.evidence_ids:
                frozen = frozen_by_id[evidence_id]
                current = current_evidence[evidence_id]
                if (
                    frozen.text != current.text
                    or frozen.unit_key != current.unit_key
                    or frozen.location != current.location
                    or frozen.material_name != current.material_name
                ):
                    raise FocusError(409, "材料出处在重点整理后发生变化；请重新整理再确认。")
            frozen_by_point[source.id] = frozen_rows
        version = FocusVersion(
            id=str(uuid4()),
            course_id=course_id,
            user_id=user_id,
            blueprint_version_id=draft.blueprint_version_id,
            version=self.repo.next_version(course_id),
            status="confirmed",
            exam_scope=draft.exam_scope,
            material_version_ids=draft.material_version_ids,
            gaps=draft.gaps,
            created_at=int(time()),
        )
        self.db.add(version)
        self.db.flush()
        for source in selected:
            edit = edit_by_id.get(source.id, {})
            priority = edit.get("priority") or source.priority
            if priority not in {item.value for item in FocusPriority}:
                raise FocusError(422, "重点优先级无效。")
            requested_reason = edit.get("reason")
            if requested_reason not in {
                None,
                FocusReason.TEACHER_EXPLICIT.value,
                FocusReason.EXAM_SCOPE_EXPLICIT.value,
            }:
                raise FocusError(422, "重点提取理由无效。")
            if requested_reason == FocusReason.EXAM_SCOPE_EXPLICIT.value:
                evidence_text = " ".join(
                    f"{item.unit_key} {item.text}"
                    for item in current_evidence.values()
                    if item.id in source.evidence_ids
                ).casefold()
                if not draft.exam_scope.strip() or draft.exam_scope.casefold() not in evidence_text:
                    raise FocusError(422, "材料出处中没有可供确认的考试范围原文。")
            teacher_confirmation = requested_reason == FocusReason.TEACHER_EXPLICIT.value
            reason = requested_reason or source.reason
            point = FocusPoint(
                id=str(uuid4()),
                focus_version_id=version.id,
                title=source.title,
                chapter=source.chapter,
                explanation=source.explanation,
                applicable_question_types=source.applicable_question_types,
                priority=priority,
                reason=reason,
                evidence_ids=source.evidence_ids,
                confirmation_status="confirmed",
                teacher_confirmation=teacher_confirmation,
                validation_errors=[],
            )
            self.db.add(point)
            self.db.flush()
            for evidence in frozen_by_point[source.id]:
                self.db.add(
                    FocusEvidenceSnapshot(
                        focus_point_id=point.id,
                        source_chunk_id=evidence.source_chunk_id,
                        material_name=evidence.material_name,
                        unit_key=evidence.unit_key,
                        location=evidence.location,
                        text=evidence.text,
                    )
                )
        self.db.commit()
        self.db.refresh(version)
        return self.snapshot(version)

    def get_version(self, user_id: str, course_id: str, version_number: int) -> dict | None:
        if self._owned_course(user_id, course_id) is None:
            return None
        version = self.db.scalar(
            select(FocusVersion).where(
                FocusVersion.course_id == course_id,
                FocusVersion.user_id == user_id,
                FocusVersion.version == version_number,
            )
        )
        return self.snapshot(version) if version else None

    def get_latest(self, user_id: str, course_id: str) -> dict | None:
        if self._owned_course(user_id, course_id) is None:
            return None
        version = self.db.scalar(
            select(FocusVersion)
            .where(FocusVersion.course_id == course_id, FocusVersion.user_id == user_id)
            .order_by(FocusVersion.version.desc())
            .limit(1)
        )
        return self.snapshot(version) if version else None

    def require_confirmed_version(self, user_id: str, course_id: str, version_number: int) -> dict:
        snapshot = self.get_version(user_id, course_id, version_number)
        if snapshot is None:
            raise FocusError(404, "重点版本不存在。")
        if snapshot["status"] != "confirmed" or snapshot["gaps"]:
            raise FocusVersionNotConfirmed("重点版本尚未确认或仍存在材料缺口。")
        points = snapshot["points"]
        if not points or any(
            point["confirmation_status"] != "confirmed"
            or point["validation_errors"]
            or not point["evidence_ids"]
            or len(point["evidence"]) != len(point["evidence_ids"])
            or any(not evidence["available"] for evidence in point["evidence"])
            for point in points
        ):
            raise FocusVersionNotConfirmed("重点版本含有未经确认或已失效的材料出处。")
        return snapshot
