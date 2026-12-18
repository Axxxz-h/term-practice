import { afterEach, describe, expect, it } from "vitest";

import { clearDraftsForCourse, clearDraftsForInactiveCourses, draftStorageKey } from "../src/features/attempt/draftStorage";

const originalLocalStorage = Object.getOwnPropertyDescriptor(window, "localStorage");

afterEach(() => {
  if (originalLocalStorage) Object.defineProperty(window, "localStorage", originalLocalStorage);
});

describe("course-scoped answer drafts", () => {
  it("clears deleted-course drafts after reconnect and preserves active-course drafts", () => {
    const values = new Map<string, string>();
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: {
        get length() { return values.size; },
        key: (index: number) => [...values.keys()][index] ?? null,
        getItem: (key: string) => values.get(key) ?? null,
        setItem: (key: string, value: string) => values.set(key, value),
        removeItem: (key: string) => values.delete(key),
      },
    });
    const activeDraft = draftStorageKey("course-active", "attempt-1", "question-1");
    const deletedDraft = draftStorageKey("course-deleted", "attempt-2", "question-2");
    values.set(activeDraft, "active answer");
    values.set(deletedDraft, "private deleted answer");
    values.set("term-practice:draft:legacy-attempt:legacy-question", "legacy answer");

    clearDraftsForInactiveCourses(["course-active"]);

    expect(values.has(activeDraft)).toBe(true);
    expect(values.has(deletedDraft)).toBe(false);
    expect(values.has("term-practice:draft:legacy-attempt:legacy-question")).toBe(false);
  });

  it("clears this course's local drafts as soon as deletion is accepted", () => {
    const values = new Map<string, string>();
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: {
        get length() { return values.size; },
        key: (index: number) => [...values.keys()][index] ?? null,
        removeItem: (key: string) => values.delete(key),
      },
    });
    const selected = draftStorageKey("course-selected", "attempt-1", "question-1");
    const other = draftStorageKey("course-other", "attempt-2", "question-2");
    values.set(selected, "selected draft");
    values.set(other, "other draft");

    clearDraftsForCourse("course-selected");

    expect(values.has(selected)).toBe(false);
    expect(values.has(other)).toBe(true);
  });
});
