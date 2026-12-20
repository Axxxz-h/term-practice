import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthPanel } from "../src/features/auth/AuthPanel";

afterEach(() => cleanup());

describe("auth panel", () => {
  it("lets the first account claim legacy local data", async () => {
    const onAuthenticated = vi.fn();
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ user: { id: "user-1", email: "az@example.com" }, status: "authenticated" }),
    }) as Response);
    vi.stubGlobal("fetch", fetchMock);

    render(<AuthPanel needsLegacyClaim onAuthenticated={onAuthenticated} />);
    expect(screen.getByText("检测到本机旧版课程数据")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "认领本机已有课程" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "az@example.com" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "claim-pass-123" } });
    fireEvent.click(screen.getByRole("button", { name: "认领旧数据并进入" }));

    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith({ id: "user-1", email: "az@example.com" }));
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/auth/claim-legacy",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("registers a fresh account and surfaces server errors", async () => {
    const onAuthenticated = vi.fn();
    const fetchMock = vi.fn(async () => ({
      ok: false,
      status: 409,
      json: async () => ({ detail: "该邮箱已注册，请直接登录。" }),
    }) as Response);
    vi.stubGlobal("fetch", fetchMock);

    render(<AuthPanel needsLegacyClaim={false} onAuthenticated={onAuthenticated} />);
    expect(screen.queryByText("检测到本机旧版课程数据")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "注册" }));
    fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "new@example.com" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "new-pass-123" } });
    fireEvent.click(screen.getByRole("button", { name: "创建账号并开始使用" }));

    expect((await screen.findByRole("alert")).textContent).toContain("该邮箱已注册");
    expect(onAuthenticated).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/auth/register",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("validates short passwords before calling the API", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<AuthPanel needsLegacyClaim={false} onAuthenticated={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "short@example.com" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "1234567" } });
    fireEvent.click(screen.getByRole("button", { name: "登录并进入复习台" }));

    expect((await screen.findByRole("alert")).textContent).toContain("至少需要 8 个字符");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});