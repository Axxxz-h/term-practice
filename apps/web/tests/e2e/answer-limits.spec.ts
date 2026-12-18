import { expect, test } from "@playwright/test";

import { openAttempt, openCourseExamAfterReload } from "./support";

test("A20 accepts the exact 2,000-codepoint short-answer limit and rejects pasted excess", async ({ page, context }) => {
  await openAttempt(page, "short_text");
  const answer = page.getByLabel("作答内容");
  const exactLimit = "\u{1F642}".repeat(2000);

  await answer.fill(exactLimit);
  await expect(page.getByText("2000/2000 字")).toBeVisible();
  await expect(page.getByText("已同步")).toBeVisible();

  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.evaluate(async () => navigator.clipboard.writeText("\u{1F9E0}"));
  await answer.click();
  await answer.press("Control+End");
  await answer.press("Control+V");

  await expect(answer).toHaveValue(exactLimit);
  await expect(page.getByText(/超出内容未插入/)).toBeVisible();
});

test("A20 accepts 8,000 Unicode codepoints, preserves formulas after refresh, and rejects the next character", async ({ page }) => {
  await openAttempt(page, "long_text");
  const answer = page.getByLabel("作答内容");
  const exactLimit = "\u{1F9EE}".repeat(8000);

  await answer.fill(exactLimit);
  await expect(page.getByText("8000/8000 字")).toBeVisible();
  await expect(page.getByText("已同步")).toBeVisible();
  await answer.press("End");
  await answer.press("x");
  await expect(answer).toHaveValue(exactLimit);
  await expect(page.getByText(/超出内容未插入/)).toBeVisible();

  const formula = "第一行：向量空间\n第二行：x_i^2 + y_i^2 = z_i^2\n第三行：\u03B1\u2081 + \u03B2\u2082 = \u2211_i x_i";
  await answer.fill(formula);
  await expect(page.getByText("已同步")).toBeVisible();
  await openCourseExamAfterReload(page);
  await expect(page.getByLabel("作答内容")).toHaveValue(formula);
});
