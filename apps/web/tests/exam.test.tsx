import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ExamPreview } from "../src/features/exam/ExamPreview";
import { ExamSetup } from "../src/features/exam/ExamSetup";

const course = { id: "course-1", name: "线性代数", created_at: 1 };

afterEach(() => cleanup());

describe("exam setup and preview", () => {
  it("only enables generation after a validated blueprint and confirmed focus", async () => {
    const job = {
      id: "job-1",
      status: "queued",
      completed_questions: 0,
      total_questions: 1,
      gaps: [],
      exam_id: null,
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/blueprints/latest")) {
        return { ok: true, json: async () => ({ id: "bp-1", version: 1, status: "validated", payload: { target_score: "2", duration_minutes: 30, exam_scope: "第1章", rows: [{ type_name: "简答题", question_count: 1 }] } }) } as Response;
      }
      if (url.endsWith("/focus/latest")) {
        return { ok: true, json: async () => ({ id: "focus-1", version: 1, status: "confirmed", material_version_ids: ["material-1"], gaps: [] }) } as Response;
      }
      if (url.endsWith("/materials")) return { ok: true, json: async () => [{ id: "material-1", is_current: true, status: "completed", original_name: "lecture.pdf" }] } as Response;
      if (url.endsWith("/exams") && init?.method === "POST") return { ok: true, json: async () => job } as Response;
      if (url.endsWith("/attempts/latest")) return { ok: true, json: async () => ({ id: "attempt-old", submitted_at: 123, timed_out: false }) } as Response;
      if (url.endsWith("/exam-jobs/job-1")) return { ok: true, json: async () => job } as Response;
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ExamSetup course={course} />);
    const button = await screen.findByRole("button", { name: "生成模拟卷" });
    expect((button as HTMLButtonElement).disabled).toBe(false);
    expect(await screen.findByRole("button", { name: "查看逐题解析" })).toBeTruthy();
    fireEvent.click(button);
    expect(await screen.findByText("任务已排队")).toBeTruthy();
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith("/exams") && init?.method === "POST")).toBe(true));
  });

  it("shows question text and expandable material evidence", () => {
    render(
      <ExamPreview
        exam={{
          id: "exam-1",
          status: "published",
          simulation: true,
          total_score: "2",
          question_count: 1,
          questions: [{
            id: "q-1",
            number: 1,
            type_name: "简答题",
            control: "long_text",
            scoring_mode: "rubric",
            text: "说明矩阵乘法的结合律。",
            points: "2",
            difficulty: "基础",
            options: [],
            evidence: [{ id: "source-1", unit_key: "第1章", location: { page: 2 }, text: "矩阵乘法满足结合律。" }],
          }],
        }}
      />,
    );
    expect(screen.getByText("说明矩阵乘法的结合律。")).toBeTruthy();
    expect(screen.getByText(/第1章 · 第 2 页/)).toBeTruthy();
  });
});
