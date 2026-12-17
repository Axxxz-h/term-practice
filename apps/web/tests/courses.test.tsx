import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CourseCreateForm } from "../src/features/course/CourseCreateForm";
import { CourseDeleteDialog } from "../src/features/course/CourseDeleteDialog";
import { CourseList, type Course } from "../src/features/course/CourseList";

const course: Course = { id: "course-1", name: "线性代数", created_at: 1 };

describe("course workspace controls", () => {
  it("creates a course through the authenticated API", async () => {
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

  it("lists only the courses supplied for the signed-in user", () => {
    const onDelete = vi.fn();
    render(<CourseList courses={[course]} onDelete={onDelete} />);
    expect(screen.getByText("线性代数")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(onDelete).toHaveBeenCalledWith(course);
  });
});
