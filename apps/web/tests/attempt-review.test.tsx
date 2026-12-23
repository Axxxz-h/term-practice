import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AttemptPage } from "../src/features/attempt/AttemptPage";
import { draftStorageKey } from "../src/features/attempt/draftStorage";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function openAttempt(save: () => Promise<Response>) {
  vi.useFakeTimers();
  vi.setSystemTime(100_000);
  const storage = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  const attempt = {
    id: "a", status: "in_progress", server_time: 100, deadline_at: 160,
    timed_out: false, answers: [],
    questions: [{
      id: "q", number: 1, type_name: "简答", control: "short_text",
      text: "什么是矩阵？", points: "2", options: [],
    }],
  };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    if (String(input).endsWith("/answers")) return save();
    if (String(input).endsWith("/attempts/a")) {
      return { ok: true, json: async () => attempt } as Response;
    }
    throw Error(String(input));
  });
  await act(async () => { render(<AttemptPage attemptId="a" courseId="c" />); });
  const input = screen.getByLabelText("作答内容");
  return {
    edit: (value: string) => fireEvent.change(input, { target: { value } }),
    draft: () => storage.get(draftStorageKey("c", "a", "q")),
  };
}

it("编辑答案不应延长页面显示的剩余时间", async () => {
  const { edit } = await openAttempt(async () => ({ ok: true }) as Response);
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
  expect(screen.getByRole("timer").textContent).toContain("0 分 40 秒");
  edit("第一版");
  expect(screen.getByRole("timer").textContent).toContain("0 分 40 秒");
});

it("旧请求成功时应保留尚未同步的新草稿", async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => { finish = resolve; });
  const { edit, draft } = await openAttempt(() => pending);
  edit("第一版");
  await act(async () => { await vi.advanceTimersByTimeAsync(600); });
  edit("第二版");
  expect(draft()).toBe(JSON.stringify("第二版"));
  await act(async () => { finish({ ok: true } as Response); });
  expect(draft()).toBe(JSON.stringify("第二版"));
});
