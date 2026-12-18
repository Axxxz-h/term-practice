"use client";

import { useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function QuestionReportButton({ attemptId, questionId, onReported }: { attemptId: string; questionId: string; onReported: () => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [exclude, setExclude] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reported, setReported] = useState(false);
  const [error, setError] = useState("");
  async function report() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}/api/attempts/${attemptId}/questions/${questionId}/report`, {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason, exclude_from_attempt_score: exclude }),
      });
      if (response.ok) {
        setOpen(false);
        setReported(true);
        onReported();
        return;
      }
      const payload = await response.json().catch(() => ({})) as { detail?: string };
      setError(payload.detail ?? "提交失败，请稍后重试。");
    } catch {
      setError("提交失败，请检查网络后重试。");
    } finally {
      setBusy(false);
    }
  }
  if (reported) return <p role="status" className="report-done">已收到反馈</p>;
  if (!open) return <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(true)}>题目或答案有问题</button>;
  return <div>
    <label>问题说明 <textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} /></label>
    <label><input type="checkbox" checked={exclude} onChange={(event) => setExclude(event.target.checked)} /> 从本次参考分排除</label>
    {error && <p role="alert">{error}</p>}
    <button type="button" className="btn-primary btn-sm" disabled={!reason.trim() || busy} onClick={() => void report()}>{busy ? "提交中…" : "提交问题"}</button>
    <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(false)}>取消</button>
  </div>;
}
