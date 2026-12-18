"use client";

import { useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function RubricSelfCheck({ attemptId, questionId, criteria, initialChecks, onCreated }: { attemptId: string; questionId: string; criteria: Array<{ name: string; points: string }>; initialChecks?: boolean[] | null; onCreated: () => void }) {
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState<boolean[]>(() => initialChecks ?? criteria.map(() => false));
  async function mark() {
    setBusy(true);
    try {
      const response = await fetch(`${apiBase}/api/attempts/${attemptId}/self-check`, {
        method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question_id: questionId, checks }),
      });
      if (response.ok) onCreated();
    } finally { setBusy(false); }
  }
  return <fieldset>
    <legend>对照量表自评</legend>
    {criteria.map((criterion, index) => <label key={`${criterion.name}-${index}`}>
      <input type="checkbox" checked={checks[index] ?? false} onChange={(event) => setChecks((current) => current.map((checked, itemIndex) => itemIndex === index ? event.target.checked : checked))} />
      {criterion.name} · {criterion.points} 分
    </label>)}
    <button type="button" className="btn-primary btn-sm" onClick={() => void mark()} disabled={busy}>{busy ? "保存中…" : "保存自评"}</button>
  </fieldset>;
}
