import { expect, test } from "@playwright/test";

test("A23 opens the personal local workspace directly without any account prompt", async ({ page }) => {
  let authRequested = false;
  await page.route("**/api/auth/**", (route) => {
    authRequested = true;
    return route.fulfill({ status: 404, json: { detail: "Not Found" } });
  });
  await page.route("**/api/courses", (route) => route.fulfill({
    json: [{ id: "course-local", name: "本机课程", created_at: 1 }],
  }));

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "我的课程" })).toBeVisible();
  await expect(page.getByText("本机课程")).toBeVisible();
  await expect(page.getByText("个人本地空间")).toBeVisible();
  await expect(page.getByLabel("邮箱")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /登录|退出登录/ })).toHaveCount(0);
  expect(authRequested).toBe(false);

  await page.reload();
  await expect(page.getByText("本机课程")).toBeVisible();
  expect(authRequested).toBe(false);
});