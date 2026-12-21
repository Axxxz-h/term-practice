import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import Home from "../src/app/page";

describe("home health status", () => {
  it("shows API health state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input).endsWith("/health")
            ? { ok: true, status: 200, json: async () => ({ status: "ok" }) }
            : { ok: false, status: 401, json: async () => ({}) },
        ),
      ),
    );
    render(Home());
    expect(await screen.findByText("API 已连接")).toBeTruthy();
  });
});
