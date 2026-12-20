import { expect, test } from "@playwright/test";

test("A23 registers, enters a private workspace, and returns to login on logout", async ({ page }) => {
  let authenticated = false;
  let registeredBody: { email?: string; password?: string } | null = null;
  await page.route("**/api/auth/status", (route) => route.fulfill({
    json: {
      authenticated,
      user: authenticated ? { id: "user-1", email: "az@example.com" } : null,
      needs_legacy_claim: false,
    },
  }));
  await page.route("**/api/auth/register", (route) => {
    registeredBody = route.request().postDataJSON();
    authenticated = true;
    return route.fulfill({ status: 201, json: { user: { id: "user-1", email: "az@example.com" }, status: "authenticated" } });
  });
  await page.route("**/api/auth/logout", (route) => {
    authenticated = false;
    return route.fulfill({ status: 204 });
  });
  await page.route("**/api/courses", (route) => route.fulfill({ json: [] }));

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "欢迎回来" })).toBeVisible();
  await page.getByRole("tab", { name: "注册" }).click();
  await page.getByLabel("邮箱").fill("az@example.com");
  await page.getByLabel("密码", { exact: true }).fill("share-pass-123");
  await page.getByRole("button", { name: "创建账号并开始使用" }).click();

  await expect(page.getByRole("heading", { name: "我的课程" })).toBeVisible();
  await expect(page.getByText("独立空间 · az@example.com")).toBeVisible();
  expect(registeredBody).toMatchObject({ email: "az@example.com", password: "share-pass-123" });

  await page.getByRole("button", { name: "退出登录" }).click();
  await expect(page.getByRole("heading", { name: "欢迎回来" })).toBeVisible();
});

test("A24 first visitor can claim existing local courses", async ({ page }) => {
  let needsClaim = true;
  let claimBody: { email?: string } | null = null;
  await page.route("**/api/auth/status", (route) => route.fulfill({
    json: {
      authenticated: false,
      user: null,
      needs_legacy_claim: needsClaim,
    },
  }));
  await page.route("**/api/auth/claim-legacy", (route) => {
    claimBody = route.request().postDataJSON();
    needsClaim = false;
    return route.fulfill({ status: 200, json: { user: { id: "owner-1", email: "owner@example.com" }, status: "authenticated" } });
  });
  await page.route("**/api/courses", (route) => route.fulfill({
    json: [{ id: "course-old", name: "旧版课程", created_at: 1 }],
  }));

  await page.goto("/");
  await expect(page.getByText("检测到本机旧版课程数据")).toBeVisible();
  await page.getByLabel("邮箱").fill("owner@example.com");
  await page.getByLabel("密码", { exact: true }).fill("claim-pass-123");
  await page.getByRole("button", { name: "认领旧数据并进入" }).click();

  await expect(page.getByRole("heading", { name: "我的课程" })).toBeVisible();
  await expect(page.getByText("旧版课程")).toBeVisible();
  expect(claimBody).toMatchObject({ email: "owner@example.com", password: "claim-pass-123" });
});