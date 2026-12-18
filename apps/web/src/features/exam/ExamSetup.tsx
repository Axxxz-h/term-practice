"use client";

import { useCallback, useEffect, useState } from "react";
import type { Course } from "../course/CourseList";
import { ExamBuildProgress, type ExamBuildJob } from "./ExamBuildProgress";
import { ExamPreview, type ExamSnapshot } from "./ExamPreview";
import { AttemptPage } from "../attempt/AttemptPage";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface BlueprintSnapshot {
  id: string;
  version: number;
  status: "draft" | "validated";
  payload: { target_score: string; duration_minutes: number; exam_scope: string; rows: Array<{ type_name: string; question_count: number }> };
}

interface FocusSnapshot {
  id: string;
  version: number;
  status: "draft" | "confirmed";
  material_version_ids: string[];
  gaps: Array<{ message: string }>;
}

interface MaterialSnapshot { id: string; is_current: boolean; status: string; original_name: string }

async function jsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(body.detail ?? "暂时无法完成操作，请检查网络后重试。");
  }
  return (await response.json()) as T;
}

export function ExamSetup({ course }: { course: Course }) {
  const [blueprint, setBlueprint] = useState<BlueprintSnapshot | null>(null);
  const [focus, setFocus] = useState<FocusSnapshot | null>(null);
  const [materials, setMaterials] = useState<MaterialSnapshot[]>([]);
  const [job, setJob] = useState<ExamBuildJob | null>(null);
  const [exam, setExam] = useState<ExamSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const attemptStorageKey = `term-practice:active-attempt:${course.id}`;
  const [attemptId, setAttemptId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    try { return window.sessionStorage.getItem(attemptStorageKey); } catch { return null; }
  });

  useEffect(() => {
    try {
      if (attemptId) window.sessionStorage.setItem(attemptStorageKey, attemptId);
      else window.sessionStorage.removeItem(attemptStorageKey);
    } catch { /* Session storage can be disabled. */ }
  }, [attemptId, attemptStorageKey]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const responses = await Promise.all([
        fetch(`${apiBase}/api/courses/${course.id}/blueprints/latest`, { credentials: "include", cache: "no-store" }),
        fetch(`${apiBase}/api/courses/${course.id}/focus/latest`, { credentials: "include", cache: "no-store" }),
        fetch(`${apiBase}/api/courses/${course.id}/materials`, { credentials: "include", cache: "no-store" }),
      ]);
      const [nextBlueprint, nextFocus, nextMaterials] = await Promise.all([
        jsonOrThrow<BlueprintSnapshot | null>(responses[0]),
        jsonOrThrow<FocusSnapshot | null>(responses[1]),
        jsonOrThrow<MaterialSnapshot[]>(responses[2]),
      ]);
      setBlueprint(nextBlueprint);
      setFocus(nextFocus);
      setMaterials(nextMaterials);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "加载组卷配置失败。");
    } finally {
      setLoading(false);
    }
  }, [course.id]);

  useEffect(() => { void load(); }, [load]);

  const updateJob = useCallback((next: ExamBuildJob) => setJob(next), []);
  const receiveExam = useCallback((next: ExamSnapshot) => {
    setExam(next);
    setMessage("模拟卷已生成，可以先核对题面和材料出处。");
  }, []);

  async function build() {
    if (!blueprint || !focus || focus.status !== "confirmed" || focus.gaps.length > 0) return;
    setBusy(true);
    setMessage("");
    setExam(null);
    try {
      const key = typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `exam-${Date.now()}`;
      const response = await fetch(`${apiBase}/api/courses/${course.id}/exams`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({
          blueprint_version_id: blueprint.id,
          focus_version_id: focus.id,
          material_version_ids: focus.material_version_ids,
        }),
      });
      setJob(await jsonOrThrow<ExamBuildJob>(response));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "组卷请求失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    if (!job) return;
    await fetch(`${apiBase}/api/courses/${course.id}/exam-jobs/${job.id}/cancel`, {
      method: "POST",
      credentials: "include",
    });
    setJob((current) => current ? { ...current, status: "canceled" } : current);
  }

  async function startAttempt() {
    if (!exam) return;
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/exams/${exam.id}/attempts`, { method: "POST", credentials: "include" });
      const payload = await jsonOrThrow<{ id: string }>(response);
      setAttemptId(payload.id);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "无法开始作答。");
    }
  }

  if (loading) return <p role="status">正在加载组卷配置…</p>;
  const usableMaterialCount = materials.filter((item) => item.is_current && ["completed", "parsed"].includes(item.status)).length;
  return (
    <section aria-labelledby="exam-setup-heading">
      <h3 id="exam-setup-heading">生成模拟卷</h3>
      <p>组卷只使用当前课程已确认重点和对应材料版本；考试范围不会补写材料之外的内容。</p>
      {!blueprint || blueprint.status !== "validated" ? <p role="alert">请先保存通过校验的考试蓝图。</p> : <p>蓝图第 {blueprint.version} 版 · {blueprint.payload.target_score} 分 · {blueprint.payload.rows.reduce((sum, row) => sum + row.question_count, 0)} 题</p>}
      {!focus || focus.status !== "confirmed" ? <p role="alert">请先完成重点确认。</p> : <p>重点第 {focus.version} 版 · 使用 {usableMaterialCount} 份当前材料</p>}
      {focus?.gaps.length ? <div role="alert"><p>重点仍有材料缺口，补传材料后再组卷。</p></div> : null}
      <button type="button" onClick={() => void build()} disabled={busy || !blueprint || blueprint.status !== "validated" || !focus || focus.status !== "confirmed" || Boolean(focus.gaps.length)}>
        {busy ? "正在提交…" : "生成模拟卷"}
      </button>
      {message && <p role="status">{message}</p>}
      {job && !exam && <ExamBuildProgress courseId={course.id} job={job} onUpdate={updateJob} onExam={receiveExam} onCancel={() => void cancel()} />}
      {exam && !attemptId && <ExamPreview exam={exam} onStart={() => void startAttempt()} />}
      {attemptId && <AttemptPage attemptId={attemptId} courseId={course.id} />}
    </section>
  );
}
