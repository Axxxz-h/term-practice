"use client";

import { useEffect, useRef, useState } from "react";

export type AnswerValue = string | string[] | boolean | null;
export type AutosaveStatus = "idle" | "saving" | "synced" | "local";

function keyFor(attemptId: string, questionId: string) {
  return `term-practice:draft:${attemptId}:${questionId}`;
}

function readDraft(key: string): AnswerValue | null {
  try { return JSON.parse(window.localStorage?.getItem(key) ?? "null") as AnswerValue | null; } catch { return null; }
}

function writeDraft(key: string, answer: AnswerValue) {
  try { window.localStorage?.setItem(key, JSON.stringify(answer)); } catch { /* Browser storage can be disabled. */ }
}

function removeDraft(key: string) {
  try { window.localStorage?.removeItem(key); } catch { /* Browser storage can be disabled. */ }
}

export function useAutosave({
  attemptId,
  questionId,
  initialAnswer,
  save,
  onAnswer,
  disabled = false,
}: {
  attemptId: string;
  questionId: string;
  initialAnswer?: AnswerValue;
  save: (answer: AnswerValue) => Promise<void>;
  onAnswer?: (answer: AnswerValue) => void;
  disabled?: boolean;
}) {
  const storageKey = keyFor(attemptId, questionId);
  const [answer, setAnswer] = useState<AnswerValue>(() => {
    if (initialAnswer !== undefined) return initialAnswer;
    if (typeof window === "undefined") return null;
    return readDraft(storageKey);
  });
  const [status, setStatus] = useState<AutosaveStatus>(initialAnswer !== undefined ? "synced" : "idle");
  const hydrated = useRef(false);

  useEffect(() => {
    if (initialAnswer !== undefined && !hydrated.current) {
      setAnswer(initialAnswer);
      setStatus("synced");
      removeDraft(storageKey);
      hydrated.current = true;
    }
  }, [initialAnswer]);

  useEffect(() => { onAnswer?.(answer); }, [answer, onAnswer]);

  useEffect(() => {
    if (!hydrated.current && initialAnswer === undefined) hydrated.current = true;
    if (!hydrated.current || disabled || answer === null) return;
    writeDraft(storageKey, answer);
    setStatus("saving");
    const timer = window.setTimeout(() => {
      void save(answer).then(() => {
        removeDraft(storageKey);
        setStatus("synced");
      }).catch(() => setStatus("local"));
    }, 500);
    return () => window.clearTimeout(timer);
  }, [answer, disabled, initialAnswer, save, storageKey]);

  return { answer, setAnswer, status };
}
