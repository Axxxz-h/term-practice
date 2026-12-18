"use client";

import { useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function QuestionReportButton({ attemptId, questionId, onReported }: { attemptId: string; questionId: string; onReported: () => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [exclude, setExclude] = useState(false);
  async function report() {
    const response = await fetch(`${apiBase}/api/attempts/${attemptId}/questions/${questionId}/report`, {
      method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason, exclude_from_attempt_score: exclude }),
    });
    if (response.ok) { setOpen(false); onReported(); }
  }
  if (!open) return <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(true)}>题目或答案有问题</button>;
  return <div>
    <label>问题说明 <textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} /></label>
    <label><input type="checkbox" checked={exclude} onChange={(event) => setExclude(event.target.checked)} /> 从本次参考分排除</label>
    <button type="button" className="btn-primary btn-sm" disabled={!reason.trim()} onClick={() => void report()}>提交问题</button>
    <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(false)}>取消</button>
  </div>;
}
