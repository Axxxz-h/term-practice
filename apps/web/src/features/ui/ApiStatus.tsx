"use client";

import { useEffect, useState } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function ApiStatus() {
  const [connected, setConnected] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    fetch(`${apiBase}/health`, { cache: "no-store" })
      .then(async (response) => (response.ok ? await response.json() : null))
      .then((payload) => {
        if (active) setConnected(Boolean(payload && payload.status === "ok"));
      })
      .catch(() => {
        if (active) setConnected(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const state = connected === null ? "is-checking" : connected ? "is-online" : "is-offline";
  const label = connected === null ? "正在连接" : connected ? "API 已连接" : "API 暂不可用";
  return (
    <p className={`status-pill ${state}`} role="status">
      <span className="status-dot" aria-hidden="true" />
      {label}
    </p>
  );
}