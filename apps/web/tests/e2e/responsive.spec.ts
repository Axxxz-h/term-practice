import { expect, test } from "@playwright/test";

import { openAttempt } from "./support";

test("A19 core attempt flow fits 360, 390, 768, and 1440 CSS pixels", async ({ page }) => {
  await openAttempt(page, "long_text");
  const answer = page.getByLabel("作答内容");

  for (const width of [360, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: width < 768 ? 800 : 900 });
    await expect(answer).toBeVisible();
    await answer.fill("第一行：矩阵的秩。\n第二行：\u03B1 + \u2211 x_i\u00B2。");
    await expect(page.getByText("已同步")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(overflow, `horizontal overflow at ${width}px`).toBe(false);
    const submit = page.getByRole("button", { name: "提交试卷" });
    await submit.scrollIntoViewIfNeeded();
    await expect(submit).toBeInViewport();
  }
});
