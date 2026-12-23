"use client";

import { useEffect, useRef, useState } from "react";
import { draftStorageKey } from "./draftStorage";

export type AnswerValue = string | string[] | boolean | null;
export type AutosaveStatus = "idle" | "saving" | "synced" | "local";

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
  courseId,
  questionId,
  initialAnswer,
  save,
  onAnswer,
  disabled = false,
}: {
  attemptId: string;
  courseId: string;
  questionId: string;
  initialAnswer?: AnswerValue;
  save: (answer: AnswerValue) => Promise<void>;
  onAnswer?: (answer: AnswerValue) => void;
  disabled?: boolean;
}) {
  const storageKey = draftStorageKey(courseId, attemptId, questionId);
  const [answer, setAnswer] = useState<AnswerValue>(() =>
    (typeof window !== "undefined" ? readDraft(storageKey) : null) ?? initialAnswer ?? null
  );
  const [status, setStatus] = useState<AutosaveStatus>(initialAnswer !== undefined ? "synced" : "idle");
  const revision = useRef(0);
  const confirmed = useRef<AnswerValue | undefined>(initialAnswer);

  useEffect(() => { onAnswer?.(answer); }, [answer, onAnswer]);

  useEffect(() => {
    if (disabled || answer === null) return;
    const version = ++revision.current;
    // Even an edit back to the original answer must follow an in-flight request.
    if (version === 1 && JSON.stringify(answer) === JSON.stringify(confirmed.current)) {
      removeDraft(storageKey);
      return;
    }
    writeDraft(storageKey, answer);
    setStatus("saving");
    const sync = () => {
      void enqueueSave(storageKey, () => save(answer)).then(() => {
        if (revision.current !== version) return;
        if (JSON.stringify(readDraft(storageKey)) === JSON.stringify(answer)) removeDraft(storageKey);
        setStatus("synced");
      }).catch(() => { if (revision.current === version) setStatus("local"); });
    };
    const timer = window.setTimeout(sync, 500);
    window.addEventListener("online", sync);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("online", sync);
      revision.current++;
    };
  }, [answer, disabled, save, storageKey]);

  return { answer, setAnswer, status };
}

// Automatic and manual saves for a question must reach the server in edit order.
const pending = new Map<string, Promise<void>>();

export function enqueueSave(key: string, write: () => Promise<void>) {
  const previous = pending.get(key);
  const request = previous ? previous.then(write, write) : write();
  pending.set(key, request);
  const clear = () => { if (pending.get(key) === request) pending.delete(key); };
  request.then(clear, clear);
  return request;
}
