import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { draftStorageKey } from "../src/features/attempt/draftStorage";
import { CourseCreateForm } from "../src/features/course/CourseCreateForm";
import { CourseDeleteDialog } from "../src/features/course/CourseDeleteDialog";
import { CourseList, type Course } from "../src/features/course/CourseList";
import { CourseWorkspace } from "../src/features/course/CourseWorkspace";

const course: Course = { id: "course-1", name: "线性代数", created_at: 1 };
const originalLocalStorage = Object.getOwnPropertyDescriptor(window, "localStorage");

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  if (originalLocalStorage) Object.defineProperty(window, "localStorage", originalLocalStorage);
});

describe("course workspace controls", () => {
  it("creates a course through the API", async () => {
    const onCreated = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => course }));
    render(<CourseCreateForm onCreated={onCreated} />);

    fireEvent.change(screen.getByLabelText("课程名称"), { target: { value: "线性代数" } });
    fireEvent.click(screen.getByRole("button", { name: "创建课程" }));

    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(course));
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/api/courses",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("asks for confirmation before deletion and shows accepted status", async () => {
    const onDeleted = vi.fn();
    const onClose = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ deletion_id: "delete-1" }) }));
    render(<CourseDeleteDialog course={course} onClose={onClose} onDeleted={onDeleted} />);

    expect(screen.getByRole("heading", { name: "删除“线性代数”？" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(onDeleted).toHaveBeenCalledWith("delete-1"));
    expect(screen.getByRole("status").textContent).toContain("后台正在清理");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("lists the courses supplied by the API", () => {
    const onDelete = vi.fn();
    render(<CourseList courses={[course]} onDelete={onDelete} />);
    expect(screen.getByText("线性代数")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(onDelete).toHaveBeenCalledWith(course);
  });

  it("refreshes the course list when the browser reconnects and clears deleted drafts", async () => {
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
    const localDraft = draftStorageKey(course.id, "attempt-1", "question-1");
    values.set(localDraft, "offline answer");
    let requestCount = 0;
    vi.stubGlobal("fetch", vi.fn(async () => {
      requestCount += 1;
      return {
        ok: true,
        status: 200,
        json: async () => requestCount === 1 ? [course] : [],
      } as Response;
    }));

    render(<CourseWorkspace />);
    await screen.findByText("线性代数");
    expect(values.has(localDraft)).toBe(true);

    fireEvent(window, new Event("online"));

    await waitFor(() => expect(requestCount).toBe(2));
    await waitFor(() => expect(values.has(localDraft)).toBe(false));
    expect(screen.queryByText("线性代数")).toBeNull();
  });
});

it("answers a sample offline and advances to a new question", async () => {
  vi.stubGlobal("fetch", async () => ({ ok:true, json:async () => [] }));
  render(<CourseWorkspace />);
  fireEvent.click(await screen.findByRole("button", { name: /B.*队列/ }));
  expect(screen.getByText(/答对了/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /下一题/ }));
  expect(screen.getByText(/二分查找/)).toBeTruthy();
});
