import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AttemptPage } from "../src/features/attempt/AttemptPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("attempt flow", () => {
  it("autosaves typed answers and submits the server snapshot", async () => {
    const storage = new Map<string, string>();
    Object.defineProperty(window, "localStorage", { configurable: true, value: {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
    } });
    const saves: string[] = [];
    let submitted = false;
    const active = {
      id: "attempt-1", status: "in_progress", deadline_at: null, server_time: 100,
      timed_out: false, answers: [],
      questions: [{ id: "question-1", number: 1, type_name: "简答题", control: "short_text", text: "定义向量空间", points: "2", options: [] }],
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/attempts/attempt-1") && init?.method !== "POST") {
        return { ok: true, json: async () => submitted ? { ...active, status: "submitted" } : active } as Response;
      }
      if (url.endsWith("/answers")) {
        saves.push(JSON.parse(String(init?.body)).answer as string);
        return { ok: true, json: async () => ({ version: saves.length }) } as Response;
      }
      if (url.endsWith("/submit")) {
        submitted = true;
        return { ok: true, json: async () => ({ timed_out: false, answered_count: 1, total_questions: 1 }) } as Response;
      }
      if (url.endsWith("/result")) return { ok: true, json: async () => ({ total_awarded: "1", total_max: "1", scores: [], review_items: [] }) } as Response;
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<AttemptPage attemptId="attempt-1" courseId="course-1" />);
    const input = await screen.findByLabelText("作答内容");
    fireEvent.change(input, { target: { value: "向量空间是满足若干公理的集合" } });
    await waitFor(() => expect(saves).toEqual(["向量空间是满足若干公理的集合"]), { timeout: 2000 });
    expect(await screen.findByText("已同步")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "提交试卷" }));
    expect(await screen.findByText("已交卷，已收到 1/1 题答案。" )).toBeTruthy();
  });

  it("keeps single-choice selections of different questions independent", async () => {
    const active = {
      id: "attempt-2", status: "in_progress", deadline_at: null, server_time: 100,
      timed_out: false, answers: [],
      questions: [
        { id: "q1", number: 1, type_name: "单项选择", control: "single_choice", text: "第一题", points: "2", options: ["甲", "乙"] },
        { id: "q2", number: 2, type_name: "单项选择", control: "single_choice", text: "第二题", points: "2", options: ["丙", "丁"] },
      ],
    };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/attempts/attempt-2")) return { ok: true, json: async () => active } as Response;
      if (url.endsWith("/answers")) return { ok: true, json: async () => ({ version: 1 }) } as Response;
      throw new Error(`Unexpected request: ${url}`);
    }));

    render(<AttemptPage attemptId="attempt-2" courseId="course-1" />);
    const groups = await screen.findAllByRole("group", { name: "单选答案" });
    const firstQuestionFirstOption = groups[0].querySelectorAll("input")[0] as HTMLInputElement;
    const secondQuestionFirstOption = groups[1].querySelectorAll("input")[0] as HTMLInputElement;
    fireEvent.click(firstQuestionFirstOption);
    fireEvent.click(secondQuestionFirstOption);

    expect(firstQuestionFirstOption.checked).toBe(true);
    expect(secondQuestionFirstOption.checked).toBe(true);
  });
});
