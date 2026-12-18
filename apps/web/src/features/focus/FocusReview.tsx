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

export function FocusReview({ course }: { course: Course }) {
  const [materials, setMaterials] = useState<FocusMaterial[]>([]);
  const [blueprint, setBlueprint] = useState<BlueprintSnapshot | null>(null);
  const [snapshot, setSnapshot] = useState<FocusSnapshot | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, FocusEdit>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setMaterials([]);
    setBlueprint(null);
    setSnapshot(null);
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
      setMaterials(materialList.filter((item) => item.is_current));
      setBlueprint(blueprintSnapshot?.status === "validated" ? blueprintSnapshot : null);
      setSnapshot(focusSnapshot);
      if (focusSnapshot?.status === "draft") {
        const eligible = focusSnapshot.points.filter(
          (point) =>
            point.evidence_ids.length > 0 &&
            point.validation_errors.length === 0 &&
            point.evidence.length === point.evidence_ids.length &&
            point.evidence.every((source) => source.available && Boolean(source.text?.trim())),
        );
        setSelectedIds(eligible.map((point) => point.id));
        setEdits(
          Object.fromEntries(
            focusSnapshot.points.map((point) => [
              point.id,
              { priority: point.priority, reason: "" },
            ]),
          ),
        );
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
  }, [course.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const usableMaterials = materials.filter((item) => ["completed", "partial"].includes(item.status));

  async function extract() {
    if (!blueprint || usableMaterials.length === 0) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/focus/extract`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          blueprint_version_id: blueprint.id,
          material_version_ids: usableMaterials.map((item) => item.id),
        }),
      });
      const next = await jsonOrThrow<FocusSnapshot>(response);
      setSnapshot(next);
      const eligible = next.points.filter(
        (point) =>
          point.evidence_ids.length > 0 &&
          point.validation_errors.length === 0 &&
          point.evidence.length === point.evidence_ids.length &&
          point.evidence.every((source) => source.available && Boolean(source.text?.trim())),
      );
      setSelectedIds(eligible.map((point) => point.id));
      setEdits(
        Object.fromEntries(
          next.points.map((point) => [point.id, { priority: point.priority, reason: "" }]),
        ),
      );
      setMessage(`已从可读材料整理出第 ${next.version} 版草稿，请逐条核对出处。`);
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
          <h3 id="focus-heading">{course.name} · 重点确认</h3>
        </div>
        <p className="tab-lead">考试范围只用于筛选和排序，不能作为知识内容来源。每条解释都应能回到已导入材料。</p>
      </header>
      {!blueprint && <p role="status" className="focus-prereq">请先保存通过校验的考试蓝图，再按考试范围整理重点。</p>}
      {usableMaterials.length === 0 && <p role="status" className="focus-prereq">请先导入并完成至少一份课件解析。</p>}
      <div className="focus-toolbar">
        <button type="button" className="btn-primary" onClick={() => void extract()} disabled={!blueprint || usableMaterials.length === 0 || busy}>
          {busy ? "正在整理…" : "从材料整理重点"}
        </button>
        {message && <p role="status">{message}</p>}
      </div>
      {snapshot && (
        <div className="focus-content">
          <p className="pill-meta">
            第 {snapshot.version} 版 · {snapshot.status === "confirmed" ? "已确认快照" : "待核对草稿"}
          </p>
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
            <p>当前材料没有可整理的可读片段。</p>
          ) : (
            <ul aria-label="重点卡片">
              {snapshot.points.map((point) => {
                const editable = snapshot.status === "draft";
                const eligible =
                  point.evidence_ids.length > 0 &&
                  point.validation_errors.length === 0 &&
                  point.evidence.length === point.evidence_ids.length &&
                  point.evidence.every((source) => source.available && Boolean(source.text?.trim()));
                const edit = edits[point.id] ?? { priority: point.priority, reason: "" };
                return (
                  <li key={point.id}>
                    <article aria-labelledby={`focus-point-${point.id}`}>
                      <h4 id={`focus-point-${point.id}`}>{point.title}</h4>
                      <p>{point.chapter}</p>
                      <p>{point.explanation}</p>
                      <p>
                        适用题型：{point.applicable_question_types.length > 0
                          ? point.applicable_question_types.join("、")
                          : "尚未归到题型，组卷前需再检查证据是否适配。"}
                      </p>
                      <p>提取理由：{reasonLabels[point.reason] ?? "系统建议"}</p>
                      {point.validation_errors.length > 0 && (
                        <p role="alert">这条重点尚未通过结构与出处检查，因此保持待确认。</p>
                      )}
                      {editable && (
                        <>
                          <label>
                            纳入确认：{point.id}
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(point.id)}
                              disabled={!eligible}
                              onChange={() => togglePoint(point.id)}
                            />
                          </label>
                          <label>
                            优先级：{point.id}
                            <select
                              value={edit.priority}
                              onChange={(event) => updateEdit(point.id, { priority: event.target.value as FocusPoint["priority"] })}
                            >
                              {Object.entries(priorityLabels).map(([value, label]) => (
                                <option key={value} value={value}>{label}</option>
                              ))}
                            </select>
                          </label>
                          {point.reason !== "repeated_in_material" && (
                            <label>
                              确认理由：{point.id}
                              <select
                                value={edit.reason}
                                onChange={(event) => updateEdit(point.id, { reason: event.target.value })}
                              >
                                <option value="">保留系统建议</option>
                                <option value="teacher_explicit">老师明确要求（我确认）</option>
                                <option value="exam_scope_explicit">考试范围明确（材料含原文）</option>
                              </select>
                            </label>
                          )}
                        </>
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
