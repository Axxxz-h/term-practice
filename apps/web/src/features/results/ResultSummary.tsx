"use client";

import { useCallback, useEffect, useState } from "react";
import { QuestionReportButton } from "./QuestionReportButton";
import { ReviewQueue } from "./ReviewQueue";
import { RubricSelfCheck } from "./RubricSelfCheck";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
type Result = { total_awarded: string; total_max: string; scores: Array<{ question_id: string; number: number; type_name: string; points_awarded: string; max_points: string; status: string; feedback: string; excluded: boolean; rubric: Array<{ name: string; points: string }>; self_checks: boolean[] | null; self_awarded_points: string | null }>; review_items: Array<{ id: string; question_id: string; review_reason: string }> };

export function ResultSummary({ attemptId }: { attemptId: string }) {
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const load = useCallback(async () => {
    try {
      const response = await fetch(`${apiBase}/api/attempts/${attemptId}/result`, { credentials: "include", cache: "no-store" });
      if (!response.ok) throw new Error("暂时无法加载参考评分。");
      setResult(await response.json() as Result);
      setError("");
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "暂时无法加载参考评分。");
    }
  }, [attemptId]);
  useEffect(() => { void load(); }, [load, refresh]);
  if (!result) return <div className="loading-screen">
    <p role="status" className="loading-pill">{error || "正在整理参考评分…"}</p>
    {error && <button type="button" className="btn-ghost btn-sm" onClick={() => { setError(""); void load(); }}>重试</button>}
  </div>;
  const scores = [...result.scores].sort((left, right) => left.number - right.number);
  const questionNumbers = Object.fromEntries(result.scores.map((score) => [score.question_id, score.number]));
  return <section aria-labelledby="result-summary-heading">
    <h4 id="result-summary-heading">参考评分</h4>
    <p className="score-hero">{result.total_awarded}/{result.total_max} 分</p>
    <ol>{scores.map((score) => <li key={score.question_id}>
      第 {score.number} 题（{score.type_name}）：{score.excluded ? "已排除" : `${score.points_awarded}/${score.max_points} 分`} · {score.status === "needs_review" ? "待复核" : "已判分"}
      {score.status === "needs_review" && score.rubric.length > 0 && <RubricSelfCheck attemptId={attemptId} questionId={score.question_id} criteria={score.rubric} initialChecks={score.self_checks} onCreated={() => setRefresh((value) => value + 1)} />}
      {score.self_awarded_points !== null && <small>自评分：{score.self_awarded_points}/{score.max_points}</small>}
      <button type="button" className="btn-ghost btn-sm" onClick={async () => {
        await fetch(`${apiBase}/api/attempts/${attemptId}/review-items`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question_id: score.question_id, reason: "manual" }) });
        setRefresh((value) => value + 1);
      }}>手动加入复习</button>
      <QuestionReportButton attemptId={attemptId} questionId={score.question_id} onReported={() => setRefresh((value) => value + 1)} />
    </li>)}</ol>
    <ReviewQueue items={result.review_items} questionNumbers={questionNumbers} />
  </section>;
}
