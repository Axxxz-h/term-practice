import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BlueprintEditor } from "../src/features/blueprint/BlueprintEditor";
import { allocateDifficultyCounts } from "../src/features/blueprint/DifficultyAllocation";

const course = { id: "course-1", name: "线性代数", created_at: 1 };

afterEach(() => cleanup());

describe("exam blueprint editor", () => {
  it("uses integer remainder allocation and the published 31-question example", () => {
    expect(allocateDifficultyCounts(1, [34, 33, 33])).toEqual([1, 0, 0]);
    expect(allocateDifficultyCounts(2, [0, 50, 50])).toEqual([0, 1, 1]);
    const paperCounts = [10, 5, 10, 4, 2]
      .map((count) => allocateDifficultyCounts(count, [60, 30, 10]) ?? [0, 0, 0])
      .reduce((total, row) => total.map((count, index) => count + row[index]), [0, 0, 0]);
    expect(paperCounts).toEqual([19, 10, 2]);
    expect(allocateDifficultyCounts(1, [60, 30, 0])).toBeNull();
  });

  it("shows actual row and paper distributions and saves a mismatched draft", async () => {
    const draft = {
      version: 1,
      status: "draft",
      payload: {},
      validation: {
        valid: false,
        calculated_total: "100",
        target_score: "95",
        difference: "-5",
        errors: [{ field: "target_score", message: "当前题目合计 100 分，目标总分 95 分，差额 -5 分。", row_index: null }],
      },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => null })
      .mockResolvedValueOnce({ ok: true, json: async () => draft });
    vi.stubGlobal("fetch", fetchMock);

    render(<BlueprintEditor course={course} />);

    expect(await screen.findByText("当前题目合计：31 题；按有效难度比例汇总。")).toBeTruthy();
    expect(screen.getByText(/基础：19 题（61\.29%）/)).toBeTruthy();
    expect(screen.getByText(/常规：10 题（32\.26%）/)).toBeTruthy();
    expect(screen.getByText(/综合：2 题（6\.45%）/)).toBeTruthy();
    expect(screen.getByText(/考试范围只用于筛选和排序/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("目标总分"), { target: { value: "95" } });
    expect(screen.getByRole("alert").textContent).toContain("差额 -5 分");
    fireEvent.click(screen.getByRole("button", { name: "保存蓝图版本" }));

    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("暂不能用于组卷"));
    const [url, options] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(url).toBe("http://localhost:8000/api/courses/course-1/blueprints");
    expect(options.credentials).toBe("include");
    const posted = JSON.parse(String(options.body)) as { target_score: string; rows: Array<{ question_count: number }> };
    expect(posted.target_score).toBe("95");
    expect(posted.rows.map((row) => row.question_count)).toEqual([10, 5, 10, 4, 2]);
  });

  it("lets students map a custom row to a supported control and define its prompt", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => null }));
    render(<BlueprintEditor course={course} />);
    await screen.findByText("当前题目合计：31 题；按有效难度比例汇总。");

    fireEvent.click(screen.getByRole("button", { name: "添加题型" }));
    fireEvent.change(screen.getByLabelText("题面要求 6"), {
      target: { value: "用自己的话解释定义并给出条件" },
    });
    fireEvent.change(screen.getByLabelText("作答控件 6"), { target: { value: "long_text" } });

    expect((screen.getByLabelText("评分方式 6") as HTMLSelectElement).value).toBe("rubric");
    expect((screen.getByLabelText("题面要求 6") as HTMLTextAreaElement).value).toContain("解释定义");
    expect(screen.getAllByText("每题评分量表")).toHaveLength(3);
  });
});
