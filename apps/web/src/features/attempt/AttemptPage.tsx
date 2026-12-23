"use client";

import { Formula } from "../ui/Formula";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnswerInput } from "./AnswerInput";
import { enqueueSave, useAutosave, type AnswerValue } from "./useAutosave";
import { draftStorageKey } from "./draftStorage";
import { ResultSummary } from "../results/ResultSummary";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface AttemptQuestion { id: string; number: number; type_name: string; control: string; text: string; points: string; options: string[] }
interface AttemptAnswer { question_id: string; answer: AnswerValue; version: number }
interface AttemptSnapshot {
  id: string; status: string; deadline_at: number | null; server_time: number; timed_out: boolean;
  questions: AttemptQuestion[]; answers: AttemptAnswer[]; answered_count?: number; total_questions?: number;
}

export function AttemptPage({
  attemptId,
  courseId,
  onExit,
}: {
  attemptId: string;
  courseId: string;
  onExit?: (reason?: string) => void;
}) {
  const [attempt, setAttempt] = useState<AttemptSnapshot | null>(null);
  const [message, setMessage] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const drafts = useRef<Record<string, AnswerValue>>({});
  const [submitting, setSubmitting] = useState(false);
  const [offlineDrafts, setOfflineDrafts] = useState<Record<string, AnswerValue>>({});
  const expiryRequestSent = useRef(false);
  const onExitRef = useRef(onExit);
  useEffect(() => { onExitRef.current = onExit; }, [onExit]);

  const load = useCallback(async () => {
    const response = await fetch(`${apiBase}/api/attempts/${attemptId}`, { credentials: "include", cache: "no-store" });
    if (response.status === 404 || response.status === 403) {
      onExitRef.current?.("之前的作答记录已失效，请重新开始作答。");
      return null;
    }
    if (!response.ok) throw new Error("暂时无法加载作答页面。");
    const next = await response.json() as AttemptSnapshot;
    setAttempt(next);
    setSubmitted(next.status !== "in_progress");
    setLoadFailed(false);
    return next;
  }, [attemptId]);

  const retryLoad = useCallback(() => {
    setLoadFailed(false);
    setMessage("");
    void load().catch((error) => {
      setLoadFailed(true);
      setMessage(error instanceof Error ? error.message : "加载失败。");
    });
  }, [load]);

  useEffect(() => {
    void load().catch((error) => {
      setLoadFailed(true);
      setMessage(error instanceof Error ? error.message : "加载失败。");
    });
  }, [load]);

  useEffect(() => {
    const refreshAfterReconnect = () => {
      void load()
        .then(() => setMessage(""))
        .catch((error) => {
          if (!attempt) setLoadFailed(true);
          setMessage(error instanceof Error ? error.message : "恢复连接后无法同步作答状态。");
        });
    };
    window.addEventListener("online", refreshAfterReconnect);
    return () => window.removeEventListener("online", refreshAfterReconnect);
  }, [attempt, load]);

  useEffect(() => {
    if (!attempt || attempt.status === "in_progress") return;
    const serverAnswers = new Map(attempt.answers.map((answer) => [answer.question_id, answer.answer]));
    const pending: Record<string, AnswerValue> = {};
    for (const question of attempt.questions) {
      try {
        const raw = window.localStorage.getItem(draftStorageKey(courseId, attemptId, question.id));
        if (raw === null) continue;
        const local = JSON.parse(raw) as AnswerValue;
        if (local !== null && JSON.stringify(local) !== JSON.stringify(serverAnswers.get(question.id))) {
          pending[question.id] = local;
        }
      } catch {
        // Ignore malformed local drafts and keep the server result authoritative.
      }
    }
    setOfflineDrafts(pending);
  }, [attempt, attemptId, courseId]);

  const onDraft = useCallback((questionId: string, answer: AnswerValue) => {
    drafts.current[questionId] = answer;
  }, []);

  const submit = useCallback(async (manual = false) => {
    let unsynced = false;
    if (manual) {
      setSubmitting(true);
      await Promise.all(Object.entries(drafts.current).filter(([, answer]) => answer !== null).map(async ([questionId, answer]) => {
        try {
          await enqueueSave(draftStorageKey(courseId, attemptId, questionId), async () => {
            const saveResponse = await fetch(`${apiBase}/api/attempts/${attemptId}/answers`, {
              method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ question_id: questionId, answer }),
            });
            if (!saveResponse.ok) {
              if (saveResponse.status === 409) await load();
              unsynced = true;
            }
          });
        } catch { unsynced = true; }
      }));
    }
    if (unsynced) {
      setSubmitting(false);
      setMessage("部分答案未同步，已保留草稿。请检查连接后重新提交。");
      return;
    }
    const key = `attempt-submit:${attemptId}`;
    const response = await fetch(`${apiBase}/api/attempts/${attemptId}/submit`, {
      method: "POST", credentials: "include", headers: { "Idempotency-Key": key },
    });
    const payload = await response.json().catch(() => ({})) as { detail?: string; timed_out?: boolean; answered_count?: number; total_questions?: number };
    if (!response.ok) throw new Error(payload.detail ?? "交卷失败，请稍后重试。");
    setSubmitted(true);
    setMessage(payload.timed_out
      ? "考试时间已到，已按服务器收到的答案结算；本机迟到草稿只供复盘。"
      : `已交卷，已收到 ${payload.answered_count ?? 0}/${payload.total_questions ?? 0} 题答案。`);
    await load();
  }, [attemptId, courseId, load]);

  useEffect(() => {
    if (!attempt?.deadline_at || attempt.status !== "in_progress") return;
    const offset = Math.round(Date.now() / 1000) - attempt.server_time;
    const tick = () => {
      const seconds = Math.max(0, attempt.deadline_at! - (Math.round(Date.now() / 1000) - offset));
      setRemaining(seconds);
      if (seconds === 0 && !expiryRequestSent.current) {
        expiryRequestSent.current = true;
        void submit(false).catch((error) => setMessage(error instanceof Error ? error.message : "到期交卷失败。"));
      }
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [attempt, submit]);

  const answers = useMemo(() => new Map((attempt?.answers ?? []).map((item) => [item.question_id, item.answer])), [attempt?.answers]);
  if (!attempt) return <div className="loading-screen">
    <p role="status" className="loading-pill">{message || "正在加载作答页面…"}</p>
    {loadFailed && (
      <div className="attempt-recover">
        <button type="button" className="btn-ghost btn-sm" onClick={retryLoad}>重试</button>
        {onExit && <button type="button" className="btn-ghost btn-sm" onClick={() => onExit()}>返回模拟卷</button>}
      </div>
    )}
  </div>;
  if (submitted) return <section aria-labelledby="attempt-result-heading">
    <p className="section-kicker">ATTEMPT COMPLETE</p>
    <h3 id="attempt-result-heading">本次作答已结束</h3>
    <p>{message || (attempt.timed_out ? "已到时，按服务器收到的答案结算。" : "已提交。")}</p>
    {Object.keys(offlineDrafts).length > 0 && <section aria-label="未同步草稿复盘">
      <h4>本机未同步草稿（仅供复盘，不计入本次成绩）</h4>
      {attempt.questions.filter((question) => question.id in offlineDrafts).map((question) => (
        <div key={question.id}>
          <p>第 {question.number} 题</p>
          <pre>{JSON.stringify(offlineDrafts[question.id])}</pre>
        </div>
      ))}
    </section>}
    <ResultSummary attemptId={attemptId} />
    {onExit && (
      <div className="attempt-actions">
        <button type="button" className="btn-ghost" onClick={() => onExit()}>返回模拟卷</button>
      </div>
    )}
  </section>;

  return <section aria-labelledby="attempt-heading">
    <div className="attempt-bar">
      <div>
        <p className="section-kicker">EXAM IN PROGRESS</p>
        <h3 id="attempt-heading">开始作答</h3>
      </div>
      {remaining !== null && <p role="timer" className="timer-pill">剩余 {Math.floor(remaining / 60)} 分 {remaining % 60} 秒</p>}
    </div>
    {message && <p role="status">{message}</p>}
    <ol>
      {attempt.questions.map((question) => <AttemptQuestionView key={question.id} courseId={courseId} attemptId={attempt.id} question={question} initialAnswer={answers.get(question.id)} onDraft={onDraft} disabled={submitting || remaining === 0} />)}
    </ol>
    <button type="button" className="btn-primary" disabled={submitting || remaining === 0} onClick={() => void submit(true).catch((error) => {
      setSubmitting(false);
      setMessage(error instanceof Error ? error.message : "交卷失败。");
    })}>提交试卷</button>
  </section>;
}

function AttemptQuestionView({ courseId, attemptId, question, initialAnswer, onDraft, disabled }: { courseId: string; attemptId: string; question: AttemptQuestion; initialAnswer?: AnswerValue; onDraft: (questionId: string, answer: AnswerValue) => void; disabled: boolean }) {
  const save = useCallback(async (answer: AnswerValue) => {
    const response = await fetch(`${apiBase}/api/attempts/${attemptId}/answers`, {
      method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question_id: question.id, answer }),
    });
    if (!response.ok) throw new Error("答案尚未同步");
  }, [attemptId, question.id]);
  const reportDraft = useCallback((answer: AnswerValue) => onDraft(question.id, answer), [onDraft, question.id]);
  const draft = useAutosave({ courseId, attemptId, questionId: question.id, initialAnswer, save, onAnswer: reportDraft, disabled });
  const maxLength = question.control === "long_text" ? 8000 : 2000;
  const overLimit = typeof draft.answer === "string" && Array.from(draft.answer).length > maxLength;
  const label = overLimit ? "超出上限，无法同步" : draft.status === "local" ? "仅在本机" : draft.status === "synced" ? "已同步" : draft.status === "saving" ? "同步中…" : "未作答";
  return <li><article><h4>{question.number}. {question.type_name} · {question.points} 分</h4><p><Formula text={question.text}/></p><AnswerInput control={question.control} options={question.options} value={draft.answer} onChange={draft.setAnswer} disabled={disabled} /><small role="status">{label}</small></article></li>;
}
