"use client";

import { useCallback, useEffect, useState } from "react";
import type { Course } from "../course/CourseList";
import { EvidencePanel, type FocusEvidence } from "./EvidencePanel";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface FocusMaterial {
  id: string;
  is_current: boolean;
  status: string;
  original_name: string;
  format?: string;
  needs_model_consent?: boolean;
  coverage?: { percent: number; needs_confirmation_units?: number; failed_units?: number };
}

interface FocusPoint {
  id: string;
  title: string;
  chapter: string;
  explanation: string;
  applicable_question_types: string[];
  priority: "priority" | "normal" | "supplement" | "excluded";
  reason: string;
  evidence_ids: string[];
  confirmation_status: "pending" | "confirmed";
  teacher_confirmation: boolean;
  validation_errors: string[];
  evidence: FocusEvidence[];
}

interface FocusSnapshot {
  id: string;
  course_id: string;
  version: number;
  status: "draft" | "confirmed";
  exam_scope: string;
  material_version_ids: string[];
  gaps: Array<{ requested_scope: string; message: string }>;
  created_at: number;
  points: FocusPoint[];
}

interface BlueprintSnapshot {
  id: string;
  status: "draft" | "validated";
  payload?: { exam_scope?: string };
}

interface FocusEdit {
  priority: FocusPoint["priority"];
  reason: string;
}

const reasonLabels: Record<string, string> = {
  exam_scope_explicit: "考试范围明确（由你确认）",
  teacher_explicit: "老师明确要求（由你确认）",
  repeated_in_material: "课件反复涉及",
  system_suggestion: "系统建议",
};

const priorityLabels: Record<FocusPoint["priority"], string> = {
  priority: "优先",
  normal: "普通",
  supplement: "补充",
  excluded: "排除",
};

async function jsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(body.detail ?? "暂时无法完成操作，请检查网络后重试。");
  }
  return (await response.json()) as T;
}

function isEligible(point: FocusPoint) {
  return (
    point.evidence_ids.length > 0 &&
    point.validation_errors.length === 0 &&
    point.evidence.length === point.evidence_ids.length &&
    point.evidence.every((source) => source.available && Boolean(source.text?.trim()))
  );
}

function sourceNames(point: FocusPoint) {
  return Array.from(
    new Set(point.evidence.map((source) => source.material_name).filter((name): name is string => Boolean(name))),
  );
}

export function FocusReview({ course }: { course: Course }) {
  const [materials, setMaterials] = useState<FocusMaterial[]>([]);
  const [blueprint, setBlueprint] = useState<BlueprintSnapshot | null>(null);
  const [snapshot, setSnapshot] = useState<FocusSnapshot | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectedMaterialIds, setSelectedMaterialIds] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, FocusEdit>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const applyDraftDefaults = useCallback((next: FocusSnapshot) => {
    const eligible = next.points.filter(isEligible);
    setSelectedIds(eligible.map((point) => point.id));
    setEdits(
      Object.fromEntries(
        next.points.map((point) => [
          point.id,
          { priority: point.priority, reason: "" },
        ]),
      ),
    );
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setMaterials([]);
    setBlueprint(null);
    setSnapshot(null);
    setSelectedMaterialIds([]);
    try {
      const [materialResponse, blueprintResponse, focusResponse] = await Promise.all([
        fetch(`${apiBase}/api/courses/${course.id}/materials`, {
          credentials: "include",
          cache: "no-store",
        }),
        fetch(`${apiBase}/api/courses/${course.id}/blueprints/latest`, {
          credentials: "include",
          cache: "no-store",
        }),
        fetch(`${apiBase}/api/courses/${course.id}/focus/latest`, {
          credentials: "include",
          cache: "no-store",
        }),
      ]);
      const [materialList, blueprintSnapshot, focusSnapshot] = await Promise.all([
        jsonOrThrow<FocusMaterial[]>(materialResponse),
        jsonOrThrow<BlueprintSnapshot | null>(blueprintResponse),
        jsonOrThrow<FocusSnapshot | null>(focusResponse),
      ]);
      const currentMaterials = materialList.filter((item) => item.is_current);
      setMaterials(currentMaterials);
      setSelectedMaterialIds(
        currentMaterials
          .filter((item) => ["completed", "partial"].includes(item.status))
          .map((item) => item.id),
      );
      setBlueprint(blueprintSnapshot?.status === "validated" ? blueprintSnapshot : null);
      setSnapshot(focusSnapshot);
      if (focusSnapshot?.status === "draft") {
        applyDraftDefaults(focusSnapshot);
      } else {
        setSelectedIds([]);
        setEdits({});
      }
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "课程重点暂时无法加载。");
    } finally {
      setLoading(false);
    }
  }, [applyDraftDefaults, course.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const usableMaterials = materials.filter((item) => ["completed", "partial"].includes(item.status));
  const chosenMaterials = usableMaterials.filter((item) => selectedMaterialIds.includes(item.id));
  const allChosen = usableMaterials.length > 0 && chosenMaterials.length === usableMaterials.length;
  const materialNameById = new Map(materials.map((item) => [item.id, item.original_name]));

  async function extract() {
    if (!blueprint || chosenMaterials.length === 0) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/focus/extract`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          blueprint_version_id: blueprint.id,
          material_version_ids: chosenMaterials.map((item) => item.id),
        }),
      });
      const next = await jsonOrThrow<FocusSnapshot>(response);
      setSnapshot(next);
      applyDraftDefaults(next);
      setMessage(`已组合 ${chosenMaterials.length} 份课件整理出第 ${next.version} 版草稿，请逐条核对出处。`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "重点整理失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!snapshot || snapshot.status !== "draft" || snapshot.gaps.length > 0) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/focus/confirm`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          draft_version_id: snapshot.id,
          point_ids: selectedIds,
          edits: selectedIds.map((pointId) => ({
            point_id: pointId,
            priority: edits[pointId]?.priority ?? "normal",
            ...(edits[pointId]?.reason ? { reason: edits[pointId].reason } : {}),
          })),
        }),
      });
      const next = await jsonOrThrow<FocusSnapshot>(response);
      setSnapshot(next);
      setSelectedIds([]);
      setEdits({});
      setMessage(`已确认第 ${next.version} 版重点，后续模拟卷会引用这份快照。`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "重点确认失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  function togglePoint(pointId: string) {
    setSelectedIds((current) =>
      current.includes(pointId) ? current.filter((id) => id !== pointId) : [...current, pointId],
    );
  }

  function toggleMaterial(materialId: string) {
    setSelectedMaterialIds((current) =>
      current.includes(materialId) ? current.filter((id) => id !== materialId) : [...current, materialId],
    );
  }

  function updateEdit(pointId: string, update: Partial<FocusEdit>) {
    setEdits((current) => {
      const previous = current[pointId] ?? { priority: "normal", reason: "" };
      return { ...current, [pointId]: { ...previous, ...update } };
    });
  }

  if (loading) return <div className="loading-screen"><p role="status" className="loading-pill">正在加载重点与材料…</p></div>;

  return (
    <section aria-labelledby="focus-heading">
      <header className="tab-head">
        <div>
          <p className="section-kicker">STEP 03 · FOCUS REVIEW</p>
          <h3 id="focus-heading"><span className="course-prefix">{course.name} · </span>重点确认</h3>
        </div>
        <p className="tab-lead">考试范围只用于筛选和排序，不能作为知识内容来源。每条解释都应能回到已导入材料。</p>
      </header>
      {!blueprint && <p role="status" className="focus-prereq">请先保存通过校验的考试蓝图，再按考试范围整理重点。</p>}
      {usableMaterials.length === 0 && <p role="status" className="focus-prereq">请先导入并完成至少一份课件解析。</p>}
      <div className="focus-toolbar panel">
        <div className="focus-toolbar-head">
          <div>
            <p className="section-kicker">MATERIAL COMBO</p>
            <h4>选择要一起整理重点的课件</h4>
            <p>同一门课可以同时勾选多份 PPT、PDF、Word，系统会兼顾每份材料生成草稿；不同文件会在重点出处中标明来源。</p>
          </div>
          <button
            type="button"
            className="btn-primary"
            onClick={() => void extract()}
            disabled={!blueprint || chosenMaterials.length === 0 || busy}
          >
            {busy ? "正在整理…" : "从材料整理重点"}
          </button>
        </div>
        {usableMaterials.length > 0 && (
          <div className="focus-material-picker">
            <div className="focus-picker-bar">
              <span className="mini-chip">已选 {chosenMaterials.length} / {usableMaterials.length} 份</span>
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={() => setSelectedMaterialIds(allChosen ? [] : usableMaterials.map((item) => item.id))}
              >
                {allChosen ? "取消全选" : "全选可用课件"}
              </button>
            </div>
            <ul aria-label="可选课件组合">
              {usableMaterials.map((item) => (
                <li key={item.id}>
                  <label className={`focus-material-option ${selectedMaterialIds.includes(item.id) ? "is-selected" : ""}`}>
                    <input
                      type="checkbox"
                      checked={selectedMaterialIds.includes(item.id)}
                      onChange={() => toggleMaterial(item.id)}
                    />
                    <span className="material-format" aria-hidden="true">{item.format?.toUpperCase() ?? "FILE"}</span>
                    <span className="focus-material-option-main">
                      <strong>{item.original_name}</strong>
                      <span>
                        {item.status === "completed" ? "解析完成" : "部分内容待确认"}
                        {typeof item.coverage?.percent === "number" ? ` · ${item.coverage.percent}%` : ""}
                        {item.needs_model_consent ? " · 组卷前需重新确认处理同意" : ""}
                      </span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        )}
        {message && <p role="status" className="focus-message">{message}</p>}
      </div>
      {snapshot && (
        <div className="focus-content">
          <div className="focus-snapshot-bar">
            <span className={`snapshot-badge ${snapshot.status === "confirmed" ? "is-confirmed" : "is-draft"}`}>
              {snapshot.status === "confirmed" ? "已确认快照" : "待核对草稿"}
            </span>
            <p className="pill-meta">第 {snapshot.version} 版</p>
            <p className="pill-meta">
              组合 {snapshot.material_version_ids.length} 份课件
              {snapshot.material_version_ids.some((id) => materialNameById.has(id))
                ? `：${snapshot.material_version_ids.map((id) => materialNameById.get(id)).filter(Boolean).join("、")}`
                : ""}
            </p>
          </div>
          {snapshot.gaps.length > 0 && (
            <div role="alert" className="gap-box">
              <h4>材料缺口</h4>
              <ul>
                {snapshot.gaps.map((gap, index) => (
                  <li key={`${gap.requested_scope}-${index}`}>
                    {gap.requested_scope}：{gap.message}
                  </li>
                ))}
              </ul>
              <p>请补传对应章节或缩小考试范围；范围文字不会被用来补写知识点。</p>
            </div>
          )}
          {snapshot.points.length === 0 ? (
            <p className="empty-state">当前材料没有可整理的可读片段。</p>
          ) : (
            <ul aria-label="重点卡片" className="focus-card-list">
              {snapshot.points.map((point) => {
                const editable = snapshot.status === "draft";
                const eligible = isEligible(point);
                const edit = edits[point.id] ?? { priority: point.priority, reason: "" };
                const names = sourceNames(point);
                return (
                  <li key={point.id}>
                    <article
                      aria-labelledby={`focus-point-${point.id}`}
                      className={`focus-card ${selectedIds.includes(point.id) ? "is-selected" : ""}`}
                    >
                      <header className="focus-card-head">
                        <div>
                          <div className="focus-card-meta">
                            <span className="mini-chip">{point.chapter || "未标章节"}</span>
                            <span className={`priority-pill is-${point.priority}`}>{priorityLabels[point.priority]}</span>
                          </div>
                          <h4 id={`focus-point-${point.id}`}>{point.title}</h4>
                        </div>
                        {editable && (
                          <label className="focus-select-toggle">
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(point.id)}
                              disabled={!eligible}
                              onChange={() => togglePoint(point.id)}
                            />
                            <span>纳入确认</span>
                          </label>
                        )}
                      </header>
                      <p className="focus-explanation">{point.explanation}</p>
                      <dl className="focus-facts">
                        <div>
                          <dt>适用题型</dt>
                          <dd>
                            {point.applicable_question_types.length > 0
                              ? point.applicable_question_types.join("、")
                              : "尚未归到题型，组卷前需再检查证据是否适配。"}
                          </dd>
                        </div>
                        <div>
                          <dt>提取理由</dt>
                          <dd>{reasonLabels[point.reason] ?? "系统建议"}</dd>
                        </div>
                        <div>
                          <dt>来源课件</dt>
                          <dd>{names.length > 0 ? names.join(" · ") : "出处待核对"}</dd>
                        </div>
                      </dl>
                      {point.validation_errors.length > 0 && (
                        <p role="alert" className="inline-error">这条重点尚未通过结构与出处检查，因此保持待确认。</p>
                      )}
                      {editable && (
                        <div className="focus-controls">
                          <label className="focus-control-field">
                            <span>优先级</span>
                            <select
                              aria-label={`优先级：${point.id}`}
                              value={edit.priority}
                              onChange={(event) => updateEdit(point.id, { priority: event.target.value as FocusPoint["priority"] })}
                            >
                              {Object.entries(priorityLabels).map(([value, label]) => (
                                <option key={value} value={value}>{label}</option>
                              ))}
                            </select>
                          </label>
                          {point.reason !== "repeated_in_material" && (
                            <label className="focus-control-field">
                              <span>确认理由</span>
                              <select
                                aria-label={`确认理由：${point.id}`}
                                value={edit.reason}
                                onChange={(event) => updateEdit(point.id, { reason: event.target.value })}
                              >
                                <option value="">保留系统建议</option>
                                <option value="teacher_explicit">老师明确要求（我确认）</option>
                                <option value="exam_scope_explicit">考试范围明确（材料含原文）</option>
                              </select>
                            </label>
                          )}
                        </div>
                      )}
                      <EvidencePanel evidence={point.evidence} />
                    </article>
                  </li>
                );
              })}
            </ul>
          )}
          {snapshot.status === "draft" && (
            <div className="focus-confirm-bar">
              <p>确认后会生成新的已确认快照；已选 {selectedIds.length} / {snapshot.points.length} 条。</p>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void confirm()}
                disabled={busy || snapshot.gaps.length > 0 || selectedIds.length === 0}
              >
                确认所选重点
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}