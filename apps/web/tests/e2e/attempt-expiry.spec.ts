import { expect, test } from "@playwright/test";

import { openAttempt, openCourseExamAfterReload } from "./support";

test("A13 keeps the server deadline and shows an offline draft only for review", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-01-01T00:00:00Z") });
  const attempt = await openAttempt(page, "long_text", { timerSeconds: 300 });
  const answer = page.getByLabel("作答内容");
  const serverAnswer = "断网前已由服务器收到的答案。";
  const localDraft = "截止后仅保存在本机的补充内容。";

  await answer.fill(serverAnswer);
  await expect(page.getByText("已同步")).toBeVisible();
  expect(attempt.getSavedAnswer()).toBe(serverAnswer);
  const originalDeadline = attempt.getDeadlineAt();
  expect(originalDeadline).toBe(400);

  const deadlineShownAfterOneMinute = /^剩余 (4 分 0 秒|3 分 [3-5]\d 秒)$/;
  await page.clock.fastForward(60_000);
  attempt.advanceServerClock(60);
  await expect(page.getByRole("timer")).toHaveText(deadlineShownAfterOneMinute);
  await openCourseExamAfterReload(page);
  await expect(page.getByRole("timer")).toHaveText(deadlineShownAfterOneMinute);
  await expect(answer).toHaveValue(serverAnswer);
  expect(attempt.getDeadlineAt()).toBe(originalDeadline);

  const offlineHandler = (route: { abort: () => Promise<void> }) => route.abort();
  await page.route(/\/api\/attempts\/attempt-1(?:\/.*)?$/, offlineHandler);
  await answer.fill(localDraft);
  await expect(page.getByText("仅在本机")).toBeVisible();
  await page.clock.fastForward(300_000);

  await page.reload();
  await page.getByRole("button", { name: "打开材料" }).click();
  await page.getByRole("navigation", { name: "课程工作区" }).getByRole("button", { name: "生成模拟卷" }).click();
  await expect(page.getByText("Failed to fetch")).toBeVisible();

  attempt.markTimedOut();
  await page.unroute(/\/api\/attempts\/attempt-1(?:\/.*)?$/);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));

  await expect(page.getByText("本次作答已结束")).toBeVisible();
  await expect(page.getByText("已到时，按服务器收到的答案结算。")).toBeVisible();
  await expect(page.getByRole("heading", { name: "本机未同步草稿（仅供复盘，不计入本次成绩）" })).toBeVisible();
  await expect(page.getByText(localDraft)).toBeVisible();
  expect(attempt.getSavedAnswer()).toBe(serverAnswer);
});
