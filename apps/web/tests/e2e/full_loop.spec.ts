import { expect, test } from "@playwright/test";

import { openAttempt } from "./support";

test("A10 completes the course-to-result practice loop", async ({ page }) => {
  await openAttempt(page, "long_text");

  await expect(page.getByText("请解释线性代数概念，并写下相关公式。", { exact: true })).toBeVisible();
  const answer = "行列式按定义计算，并保留推导步骤。\n公式：ad − bc。";
  const answerInput = page.getByLabel("作答内容");
  const saveRequest = page.waitForRequest((request) =>
    request.url().endsWith("/api/attempts/attempt-1/answers")
      && request.method() === "POST"
      && request.postDataJSON()?.answer === answer,
  );

  await answerInput.fill(answer);
  await saveRequest;
  await expect(page.getByText("已同步")).toBeVisible();

  await page.getByRole("button", { name: "提交试卷" }).click();
  await expect(page.getByText("已交卷，已收到 1/1 题答案。")).toBeVisible();
  await expect(page.getByRole("heading", { name: "参考评分" })).toBeVisible();
  await expect(page.getByText("1/2 分", { exact: true })).toBeVisible();
  await expect(page.getByText("当前没有复习清单。")).toBeVisible();
});
