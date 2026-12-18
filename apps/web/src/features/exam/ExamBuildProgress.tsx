"use client";

import { useEffect, useRef } from "react";
import type { ExamSnapshot } from "./ExamPreview";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface ExamBuildJob {
  id: string;
  status: "queued" | "active" | "completed" | "failed" | "canceled";
  completed_questions: number;
  total_questions: number;
  gaps: Array<{ code: string; message: string; question_number?: number }>;
  exam_id: string | null;
}

export function ExamBuildProgress({
  courseId,
  job,
  onUpdate,
  onExam,
  onCancel,
}: {
  courseId: string;
  job: ExamBuildJob;
  onUpdate: (job: ExamBuildJob) => void;
  onExam: (exam: ExamSnapshot) => void;
  onCancel: () => void;
}) {
  const finishedRef = useRef(false);

  useEffect(() => {
    if (["completed", "failed", "canceled"].includes(job.status)) return;
    let stopped = false;
    async function poll() {
      try {
        const response = await fetch(`${apiBase}/api/courses/${courseId}/exam-jobs/${job.id}`, {
          credentials: "include",
          cache: "no-store",
        });
        if (!response.ok || stopped) return;
        const next = (await response.json()) as ExamBuildJob;
        if (next.status === "completed" && next.exam_id && !finishedRef.current) {
          finishedRef.current = true;
          const examResponse = await fetch(`${apiBase}/api/courses/${courseId}/exams/${next.exam_id}`, {
            credentials: "include",
            cache: "no-store",
          });
          if (examResponse.ok && !stopped) onExam((await examResponse.json()) as ExamSnapshot);
        }
        if (!stopped) onUpdate(next);
      } catch {
        // Keep the task visible; the next poll can recover from a transient network error.
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 1200);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [courseId, job.id, job.status, onExam, onUpdate]);

  const progress = job.total_questions > 0
    ? Math.round((job.completed_questions / job.total_questions) * 100)
    : 0;
  return (
    <section aria-labelledby="exam-build-heading">
      <h3 id="exam-build-heading">
        {job.status === "failed" ? "模拟卷生成失败" : job.status === "canceled" ? "组卷已取消" : "正在生成模拟卷"}
      </h3>
      <p role="status">
        {job.status === "queued" ? "任务已排队" : `${job.completed_questions}/${job.total_questions} 题已完成（${progress}%）`}
      </p>
      <div className="build-bar" aria-hidden="true"><span style={{ width: `${progress}%` }} /></div>
      {job.status === "failed" && job.gaps.length > 0 && (
        <div role="alert" className="gap-box">
          <h4>生成缺口</h4>
          <ul>{job.gaps.map((gap, index) => <li key={`${gap.code}-${index}`}>{gap.message}</li>)}</ul>
        </div>
      )}
      {job.status === "canceled" && <p role="status">组卷已取消，未发布试卷。</p>}
      {(job.status === "queued" || job.status === "active") && (
        <button type="button" className="btn-ghost btn-sm" onClick={onCancel}>取消组卷</button>
      )}
    </section>
  );
}
