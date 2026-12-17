import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import Home from "../src/app/page";

describe("home health status", () => {
  it("shows API health state", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "ok" }) }));
    render(await Home());
    expect(screen.getByText("API 已连接")).toBeTruthy();
  });
});
