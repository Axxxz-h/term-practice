import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ResultSummary } from "../src/features/results/ResultSummary";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const baseResult = {
  total_awarded: "2",
  total_max: "10",
  result: { answered_count: 3, total_questions: 3, timed_out: false },
  scores: [
    {
      question_id: "q-choice",
      number: 1,
      type_name: "单项选择",
      control: "single_choice",
      text: "以下哪项体现算法的确定性？",
      options: ["组成算法的每条指令清晰、无歧义", "算法可以没有输出", "算法执行次数可以无限", "算法不需要输入"],
      reference_answer: "组成算法的每条指令清晰、无歧义",
      user_answer: "算法可以没有输出",
      explanation: "确定性要求组成算法的每条指令清晰、无歧义，因此第一项正确。",
      evidence: [
        {
          id: "evidence-1",
          material_id: "material-1",
          material_name: "第1章 算法引论.pdf",
          unit_key: "page:7",
          location: { page: 7 },
          text: "确定性：组成算法的每条指令清晰、无歧义。",
        },
      ],
      points_awarded: "0",
      max_points: "4",
      status: "graded",
      feedback: "",
      excluded: false,
      rubric: [],
      self_checks: null,
      self_awarded_points: null,
    },
    {
      question_id: "q-true-false",
      number: 2,
      type_name: "判断题",
      control: "true_false",
      text: "程序可以不满足算法的有限性。",
      options: [],
      reference_answer: true,
      user_answer: true,
      explanation: "程序是算法用某种程序设计语言的具体实现，可以不满足有限性。",
      evidence: [],
      points_awarded: "2",
      max_points: "2",
      status: "graded",
      feedback: "",
      excluded: false,
      rubric: [],
      self_checks: null,
      self_awarded_points: null,
    },
    {
      question_id: "q-long",
      number: 3,
      type_name: "简答题",
      control: "long_text",
      text: "简述时间复杂度的含义。",
      options: [],
      reference_answer: "时间复杂性是度量算法所需时间资源的量。",
      user_answer: "我的作答内容",
      explanation: "时间资源的需求量取决于问题规模与输入。",
      evidence: [],
      points_awarded: "0",
      max_points: "4",
      status: "needs_review",
      feedback: "",
      excluded: false,
      rubric: [{ name: "答出时间资源度量", points: "2" }, { name: "说明与规模、输入有关", points: "2" }],
      self_checks: null,
      self_awarded_points: null,
    },
  ],
  review_items: [],
};

describe("result review", () => {
  it("shows per-question explanations, answer comparison, evidence and filters", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/result")) return { ok: true, json: async () => baseResult } as Response;
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ResultSummary attemptId="attempt-1" />);

    expect(await screen.findByText("以下哪项体现算法的确定性？")).toBeTruthy();
    expect(screen.getByText("确定性要求组成算法的每条指令清晰、无歧义，因此第一项正确。")).toBeTruthy();
    expect(screen.getByText("程序可以不满足算法的有限性。")).toBeTruthy();
    expect(screen.getByText("程序是算法用某种程序设计语言的具体实现，可以不满足有限性。")).toBeTruthy();
    expect(screen.getByText("简述时间复杂度的含义。")).toBeTruthy();
    expect(screen.getAllByText("参考答案").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("我的作答内容")).toBeTruthy();
    expect(screen.getByText("时间复杂性是度量算法所需时间资源的量。")).toBeTruthy();
    expect(screen.getByText(/答出时间资源度量/)).toBeTruthy();
    expect(screen.getByText(/说明与规模、输入有关/)).toBeTruthy();
    expect(screen.getByText("对照量表自评")).toBeTruthy();

    const wrongOption = screen.getByText("算法可以没有输出").closest("li");
    expect(wrongOption?.className).toContain("is-wrong");
    const correctOption = screen.getByText("组成算法的每条指令清晰、无歧义").closest("li");
    expect(correctOption?.className).toContain("is-correct");

    const evidenceSummary = screen.getByText("原文依据");
    expect(evidenceSummary.closest("details")?.open).toBe(false);
    fireEvent.click(evidenceSummary);
    expect(screen.getByText("第1章 算法引论.pdf")).toBeTruthy();
    expect(screen.getByText("第 7 页")).toBeTruthy();
    expect(screen.getByText("确定性：组成算法的每条指令清晰、无歧义。")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /错题/ }));
    expect(screen.queryByText("程序可以不满足算法的有限性。")).toBeNull();
    expect(screen.getByText("以下哪项体现算法的确定性？")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /全部/ }));
    expect(screen.getByText("程序可以不满足算法的有限性。")).toBeTruthy();
    expect(screen.getByText(/已作答 3\/3 题/)).toBeTruthy();
  });

  it("marks a manual review item as already queued", async () => {
    const result = {
      ...baseResult,
      review_items: [{ id: "review-1", question_id: "q-choice", review_reason: "manual" }],
    };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => result } as Response)));

    render(<ResultSummary attemptId="attempt-2" />);

    const queued = await screen.findByRole("button", { name: "已在复习清单" });
    expect((queued as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("待复习清单")).toBeTruthy();
  });
});
it("separates pending grades from earned points", async () => {
  vi.stubGlobal("fetch", async () => ({ ok:true, json:async () => baseResult }));
  render(<ResultSummary attemptId="a" />);
  expect(await screen.findByText(/自动评分 2.*6/)).toBeTruthy();
  expect(screen.getByText(/待复核 4 分/)).toBeTruthy();
});

it("typesets math in returned explanations", async () => {
  const scores = [{ ...baseResult.scores[0], explanation: "性质 $x^2$" }];
  vi.stubGlobal("fetch", async () => ({ ok:true, json:async () => ({ ...baseResult, scores }) }));
  const { container } = render(<ResultSummary attemptId="math" />);
  await screen.findByText(scores[0].text);
  expect(container.querySelector("math")).toBeTruthy();
});
