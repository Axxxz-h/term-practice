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

interface LatestAttempt {
  id: string;
  submitted_at: number | null;
  timed_out: boolean;
}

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
  const [latestAttempt, setLatestAttempt] = useState<LatestAttempt | null>(null);
  const [loading, setLoading] = useState(true);
  const [modelMode, setModelMode] = useState<string>();
  useEffect(() => {
    const controller = new AbortController();
    void fetch(apiBase + "/api/config/data-processing", { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (!controller.signal.aborted) setModelMode(data?.model_mode); })
      .catch(() => {});
    return () => controller.abort();
  }, []);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const attemptStorageKey = `term-practice:active-attempt:${course.id}`;
  const jobStorageKey = `term-practice:active-job:${course.id}`;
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

  useEffect(() => {
    if (attemptId) return;
    let cancelled = false;
    async function restoreActiveAttempt() {
      try {
        const response = await fetch(`${apiBase}/api/courses/${course.id}/attempts/active`, {
          credentials: "include",
          cache: "no-store",
        });
        if (!response.ok || cancelled) return;
        const active = (await response.json().catch(() => null)) as { id?: string } | null;
        if (!cancelled && active?.id) setAttemptId(active.id);
      } catch {
        // 新标签或清缓存后恢复失败时仍可正常开始新作答。
      }
    }
    void restoreActiveAttempt();
    return () => { cancelled = true; };
  }, [attemptId, course.id]);

  const load = useCallback(async () => {
    setLoading(true);
    const savedJobId = (() => {
      try { return window.localStorage.getItem(jobStorageKey); } catch { return null; }
    })();
    try {
      const latestRequest = fetch(`${apiBase}/api/courses/${course.id}/exams/latest`, { credentials: "include", cache: "no-store" })
        .then((response) => (response.ok ? response.json() : null))
        .catch(() => null);
      const restoredJobRequest = savedJobId
        ? fetch(`${apiBase}/api/courses/${course.id}/exam-jobs/${savedJobId}`, { credentials: "include", cache: "no-store" })
          .then((response) => (response.ok ? response.json() : null))
          .catch(() => null)
        : Promise.resolve(null);
      const latestAttemptRequest = fetch(`${apiBase}/api/courses/${course.id}/attempts/latest`, { credentials: "include", cache: "no-store" })
        .then((response) => (response.ok ? response.json() : null))
        .catch(() => null);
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
      const [latestExam, restoredJob, latestSubmitted] = await Promise.all([
        latestRequest as Promise<ExamSnapshot | null>,
        restoredJobRequest as Promise<ExamBuildJob | null>,
        latestAttemptRequest as Promise<LatestAttempt | null>,
      ]);
      setLatestAttempt(latestSubmitted?.id ? latestSubmitted : null);
      if (latestExam) setExam(latestExam);
      if (restoredJob && (restoredJob.status === "queued" || restoredJob.status === "active")) {
        setJob(restoredJob);
        setMessage("已恢复上次未完成的组卷任务，正在继续生成。");
      } else {
        if (restoredJob?.status === "completed" && restoredJob.exam_id && !latestExam) {
          const examResponse = await fetch(`${apiBase}/api/courses/${course.id}/exams/${restoredJob.exam_id}`, {
            credentials: "include",
            cache: "no-store",
          }).catch(() => null);
          if (examResponse?.ok) setExam((await examResponse.json()) as ExamSnapshot);
        }
        try {
          if (savedJobId) window.localStorage.removeItem(jobStorageKey);
        } catch { /* Local storage can be disabled. */ }
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "加载组卷配置失败。");
    } finally {
      setLoading(false);
    }
  }, [course.id, jobStorageKey]);

  useEffect(() => { void load(); }, [load]);

  const updateJob = useCallback((next: ExamBuildJob) => {
    setJob(next);
    if (["completed", "failed", "canceled"].includes(next.status)) {
      try {
        if (window.localStorage.getItem(jobStorageKey) === next.id) {
          window.localStorage.removeItem(jobStorageKey);
        }
      } catch { /* Local storage can be disabled. */ }
    }
  }, [jobStorageKey]);
  const receiveExam = useCallback((next: ExamSnapshot) => {
    setExam(next);
    setMessage("模拟卷已生成，可以先核对题面和材料出处。");
  }, []);

  async function build() {
    if (!blueprint || !focus || focus.status !== "confirmed" || focus.gaps.length > 0) return;
    setBusy(true);
    setMessage("");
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
      const nextJob = await jsonOrThrow<ExamBuildJob>(response);
      try { window.localStorage.setItem(jobStorageKey, nextJob.id); } catch { /* Local storage can be disabled. */ }
      setJob(nextJob);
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
    try { window.localStorage.removeItem(jobStorageKey); } catch { /* Local storage can be disabled. */ }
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

  if (attemptId) {
    return (
      <AttemptPage
        attemptId={attemptId}
        courseId={course.id}
        onExit={(reason) => {
          setAttemptId(null);
          setJob(null);
          setMessage(reason ?? "");
          void load();
        }}
      />
    );
  }
  const blueprintReady = Boolean(blueprint && blueprint.status === "validated");
  const focusReady = Boolean(focus && focus.status === "confirmed" && !focus.gaps.length);
  const materialById = new Map(materials.map((item) => [item.id, item]));
  const lockedMaterialIds = focus?.material_version_ids ?? [];
  const lockedNames = lockedMaterialIds.map((id) => materialById.get(id)?.original_name).filter((name): name is string => Boolean(name));
  const staleCount = lockedMaterialIds.filter((id) => {
    const material = materialById.get(id);
    return !material || !material.is_current;
  }).length;
  const currentReadyCount = materials.filter((item) => item.is_current && ["completed", "partial"].includes(item.status)).length;
  const questionCount = blueprint?.payload.rows.reduce((sum, row) => sum + row.question_count, 0) ?? 0;

  return (
    <section aria-labelledby="exam-setup-heading">
      <header className="tab-head">
        <div>
          <p className="section-kicker">STEP 04 · MOCK EXAM</p>
          <h3 id="exam-setup-heading">模拟组卷</h3>
        </div>
        <p className="tab-lead">组卷只使用当前课程已确认重点和对应材料版本；考试范围不会补写材料之外的内容。</p>
      </header>
      {loading ? (
        <p role="status" className="loading-pill">正在加载组卷配置…</p>
      ) : (
        <div className="exam-flow">
          <div className={`exam-check ${blueprintReady ? "is-ready" : "is-missing"}`}>
            <span className="exam-check-index" aria-hidden="true">02</span>
            {blueprintReady && blueprint ? (
              <>
                <strong>蓝图第 {blueprint.version} 版已就绪</strong>
                <p>{blueprint.payload.target_score} 分 · {questionCount} 题 · {blueprint.payload.duration_minutes} 分钟</p>
              </>
            ) : (
              <>
                <strong>还缺考试蓝图</strong>
                <p role="alert">请先保存通过校验的考试蓝图。</p>
              </>
            )}
          </div>
          <div className={`exam-check ${focusReady ? "is-ready" : "is-missing"}`}>
            <span className="exam-check-index" aria-hidden="true">03</span>
            {focusReady && focus ? (
              <>
                <strong>重点第 {focus.version} 版已确认</strong>
                <p>
                  锁定 {lockedMaterialIds.length} 份课件
                  {lockedNames.length > 0 ? `：${lockedNames.join("、")}` : ""}
                </p>
              </>
            ) : (
              <>
                <strong>还缺已确认重点</strong>
                <p role="alert">请先完成重点确认。</p>
              </>
            )}
          </div>
          <div className={`exam-check ${lockedMaterialIds.length > 0 ? "is-ready" : "is-missing"}`}>
            <span className="exam-check-index" aria-hidden="true">01</span>
            {lockedMaterialIds.length > 0 ? (
              <>
                <strong>已锁定 {lockedMaterialIds.length} 份课件版本</strong>
                <p>
                  当前另有 {currentReadyCount} 份可读课件
                  {staleCount > 0 ? `，其中 ${staleCount} 份已不是当前版本` : ""}
                </p>
              </>
            ) : (
              <>
                <strong>等待锁定课件组合</strong>
                <p>当前有 {currentReadyCount} 份可读课件；确认重点时会锁定对应材料版本。</p>
              </>
            )}
          </div>
        </div>
      )}
      {!loading && focus?.gaps.length ? <div role="alert" className="gap-box"><p>重点仍有材料缺口，补传材料后再组卷。</p></div> : null}
      {!loading && focusReady && staleCount > 0 && (
        <p className="exam-keep-note" role="status">
          已确认重点中有 {staleCount} 份材料不是当前版本；系统会继续按重点快照锁定的版本组卷。如需使用新课件的重点，请回到「重点确认」重新整理。
        </p>
      )}
      {modelMode === "fake" && <p className="upload-note">演示模式使用本地模板，适合少量试题体验。正式组卷请点击右上角「演示模式」查看模型配置。</p>}
      {modelMode === "unavailable" && <p className="upload-note">仅解析模式下可使用快速练习。请先配置出题模型再组卷。</p>}
      <div className="exam-actions panel">
        <div>
          <p className="section-kicker">READY TO BUILD</p>
          <p>
            {blueprintReady && focusReady
              ? `将按蓝图生成 ${questionCount} 题模拟卷，并逐题核对材料出处。`
              : "完成前面的蓝图与重点确认后，即可生成整套模拟卷。"}
          </p>
        </div>
        <button
          type="button"
          className="btn-primary"
          onClick={() => void build()}
          disabled={modelMode === "unavailable" || loading || busy || !blueprint || blueprint.status !== "validated" || !focus || focus.status !== "confirmed" || Boolean(focus.gaps.length)}
        >
          {busy ? "正在提交…" : "生成模拟卷"}
        </button>
      </div>
      {message && <p role="status" className="exam-message">{message}</p>}
      {job && !(job.status === "completed" && exam) && (
        <ExamBuildProgress courseId={course.id} job={job} onUpdate={updateJob} onExam={receiveExam} onCancel={() => void cancel()} />
      )}
      {job?.status === "failed" && exam && (
        <p role="status" className="exam-keep-note">本次没有生成新卷，已保留最近一份模拟卷，可以直接在下方开始作答。</p>
      )}
      {latestAttempt && <section className="latest-attempt panel" aria-labelledby="latest-attempt-heading">
        <div>
          <p className="section-kicker">LAST ATTEMPT</p>
          <h4 id="latest-attempt-heading">最近一次交卷回顾</h4>
          <p>
            {latestAttempt.timed_out ? "到时自动交卷" : "已交卷"} · 可随时重看逐题答案对照、详细解析与原文依据。
          </p>
        </div>
        <button type="button" className="btn-ghost" onClick={() => setAttemptId(latestAttempt.id)}>查看逐题解析</button>
      </section>}
      {exam && <ExamPreview exam={exam} onStart={() => void startAttempt()} />}
    </section>
  );
}