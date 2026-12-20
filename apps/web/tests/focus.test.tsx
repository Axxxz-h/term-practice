import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FocusReview } from "../src/features/focus/FocusReview";

const course = { id: "course-1", name: "线性代数", created_at: 1 };
const materials = [
  { id: "material-1", is_current: true, status: "completed", original_name: "lecture.pdf" },
];
const blueprint = {
  id: "blueprint-1",
  status: "validated",
  payload: { exam_scope: "第2章 矩阵的秩" },
};
const draft = {
  id: "focus-draft-1",
  course_id: "course-1",
  version: 1,
  status: "draft",
  exam_scope: "第2章 矩阵的秩",
  material_version_ids: ["material-1"],
  gaps: [],
  created_at: 1,
  points: [
    {
      id: "point-1",
      title: "矩阵的秩等于非零子式的最高阶数。",
      chapter: "第2章 矩阵的秩",
      explanation: "矩阵的秩等于非零子式的最高阶数。",
      applicable_question_types: [],
      priority: "normal",
      reason: "system_suggestion",
      evidence_ids: ["source-1"],
      confirmation_status: "pending",
      teacher_confirmation: false,
      validation_errors: [],
      evidence: [
        {
          id: "source-1",
          material_name: "lecture.pdf",
          unit_key: "第2章 矩阵的秩",
          location: { page: 3 },
          text: "矩阵的秩等于非零子式的最高阶数。",
          available: true,
        },
      ],
    },
  ],
};
const confirmed = {
  ...draft,
  id: "focus-v2",
  version: 2,
  status: "confirmed",
  points: [
    {
      ...draft.points[0],
      id: "point-v2",
      priority: "priority",
      reason: "teacher_explicit",
      confirmation_status: "confirmed",
      teacher_confirmation: true,
    },
  ],
};

afterEach(() => cleanup());

describe("focus review", () => {
  it("shows cited material and saves the student's teacher confirmation and priority", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/materials")) return { ok: true, json: async () => materials } as Response;
      if (url.endsWith("/blueprints/latest")) return { ok: true, json: async () => blueprint } as Response;
      if (url.endsWith("/focus/latest")) return { ok: true, json: async () => null } as Response;
      if (url.endsWith("/focus/extract")) return { ok: true, json: async () => draft } as Response;
      if (url.endsWith("/focus/confirm")) return { ok: true, json: async () => confirmed } as Response;
      throw new Error(`Unexpected request: ${url} ${String(init?.method ?? "GET")}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<FocusReview course={course} />);
    fireEvent.click(await screen.findByRole("button", { name: "从材料整理重点" }));

    expect(await screen.findByText("lecture.pdf · 第2章 矩阵的秩 · 第 3 页")).toBeTruthy();
    expect(screen.getByText(/考试范围只用于筛选/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("优先级：point-1"), { target: { value: "priority" } });
    fireEvent.change(screen.getByLabelText("确认理由：point-1"), { target: { value: "teacher_explicit" } });
    fireEvent.click(screen.getByRole("button", { name: "确认所选重点" }));

    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("已确认第 2 版重点"));
    const confirmCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/focus/confirm"));
    expect(confirmCall).toBeTruthy();
    const body = JSON.parse(String(confirmCall?.[1]?.body)) as {
      point_ids: string[];
      edits: Array<{ point_id: string; priority: string; reason: string }>;
    };
    expect(body.point_ids).toEqual(["point-1"]);
    expect(body.edits).toEqual([
      { point_id: "point-1", priority: "priority", reason: "teacher_explicit" },
    ]);
  });

  it("combines only the selected materials when extracting focus", async () => {
    const twoMaterials = [
      { id: "material-1", is_current: true, status: "completed", original_name: "week-1.pdf", format: "pdf", coverage: { percent: 100 } },
      { id: "material-2", is_current: true, status: "partial", original_name: "week-2.pptx", format: "pptx", coverage: { percent: 80 } },
    ];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/materials")) return { ok: true, json: async () => twoMaterials } as Response;
      if (url.endsWith("/blueprints/latest")) return { ok: true, json: async () => blueprint } as Response;
      if (url.endsWith("/focus/latest")) return { ok: true, json: async () => null } as Response;
      if (url.endsWith("/focus/extract")) return { ok: true, json: async () => draft } as Response;
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<FocusReview course={course} />);
    const second = await screen.findByRole("checkbox", { name: /week-2\.pptx/ });
    expect((second as HTMLInputElement).checked).toBe(true);
    fireEvent.click(second);
    expect(screen.getByText("已选 1 / 2 份")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "从材料整理重点" }));

    await waitFor(() => {
      const extractCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/focus/extract"));
      expect(extractCall).toBeTruthy();
      expect(JSON.parse(String(extractCall?.[1]?.body))).toMatchObject({
        blueprint_version_id: "blueprint-1",
        material_version_ids: ["material-1"],
      });
    });
  });

  it("blocks confirmation while the selected exam scope has a material gap", async () => {
    const gapDraft = { ...draft, gaps: [{ requested_scope: "第9章", message: "请补传材料。" }] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/materials")) return { ok: true, json: async () => materials } as Response;
        if (url.endsWith("/blueprints/latest")) return { ok: true, json: async () => blueprint } as Response;
        if (url.endsWith("/focus/latest")) return { ok: true, json: async () => null } as Response;
        return { ok: true, json: async () => gapDraft } as Response;
      }),
    );

    render(<FocusReview course={course} />);
    fireEvent.click(await screen.findByRole("button", { name: "从材料整理重点" }));

    expect((await screen.findByRole("alert")).textContent).toContain("第9章");
    expect((screen.getByRole("button", { name: "确认所选重点" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
