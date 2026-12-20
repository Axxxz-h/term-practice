"use client";

import { useCallback, useEffect, useState } from "react";
import { CourseWorkspace } from "../course/CourseWorkspace";
import { clearWorkspaceLocalState } from "../attempt/draftStorage";
import { AuthPanel } from "./AuthPanel";
import type { AuthStatus, AuthUser } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function AppFrame({ connected }: { connected: boolean }) {
  const [authLoading, setAuthLoading] = useState(true);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [needsLegacyClaim, setNeedsLegacyClaim] = useState(false);
  const [remoteLegacyLocked, setRemoteLegacyLocked] = useState(false);
  const [authError, setAuthError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);

  const loadStatus = useCallback(async () => {
    setAuthLoading(true);
    setAuthError("");
    try {
      const response = await fetch(`${apiBase}/api/auth/status`, { credentials: "include", cache: "no-store" });
      if (!response.ok) throw new Error("账号服务暂时不可用");
      const status = (await response.json()) as AuthStatus;
      setUser(status.authenticated && status.user ? status.user : null);
      const claimable = Boolean(status.needs_legacy_claim) && status.can_claim_legacy !== false;
      setNeedsLegacyClaim(claimable);
      setRemoteLegacyLocked(Boolean(status.needs_legacy_claim) && !claimable);
    } catch {
      setAuthError(connected ? "账号服务暂时不可用，请稍后重试。" : "后端服务尚未连接，请确认服务已启动。");
    } finally {
      setAuthLoading(false);
    }
  }, [connected]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const handleAuthenticated = useCallback((nextUser: AuthUser) => {
    clearWorkspaceLocalState();
    setUser(nextUser);
    setNeedsLegacyClaim(false);
    setRemoteLegacyLocked(false);
    setAuthError("");
  }, []);

  const handleUnauthorized = useCallback(() => {
    clearWorkspaceLocalState();
    setUser(null);
    void loadStatus();
  }, [loadStatus]);

  async function logout() {
    setLoggingOut(true);
    setAuthError("");
    try {
      await fetch(`${apiBase}/api/auth/logout`, { method: "POST", credentials: "include" });
    } catch {
      // Local state is still cleared; the next request will confirm the session.
    } finally {
      clearWorkspaceLocalState();
      setUser(null);
      setLoggingOut(false);
      void loadStatus();
    }
  }

  return (
    <main className="shell">
      <header className="hero">
        <div className="hero-orbit" aria-hidden="true">
          <svg viewBox="0 0 480 280" fill="none">
            <ellipse cx="300" cy="140" rx="170" ry="58" stroke="rgba(160,205,255,0.24)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <ellipse cx="300" cy="140" rx="126" ry="42" stroke="rgba(160,205,255,0.16)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <ellipse cx="300" cy="140" rx="216" ry="78" stroke="rgba(160,205,255,0.1)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <circle cx="164" cy="196" r="4" fill="#9fe3ff" />
            <circle cx="164" cy="196" r="10" fill="rgba(159,227,255,0.18)" />
            <circle cx="420" cy="86" r="2.6" fill="#b8b0ff" />
            <circle cx="252" cy="170" r="2" fill="rgba(255,255,255,0.8)" />
          </svg>
        </div>
        <div className="hero-bar">
          <div className="brand">
            <span className="brand-orb" aria-hidden="true" />
            <span className="brand-name">TERM PRACTICE</span>
          </div>
          <div className="hero-tools">
            <p className={connected ? "status-pill is-online" : "status-pill is-offline"}>
              <span className="status-dot" aria-hidden="true" />
              {connected ? "API 已连接" : "API 暂不可用"}
            </p>
            {user && (
              <div className="account-cluster">
                <span className="account-chip" title={user.email}>
                  <span className="account-avatar" aria-hidden="true">{user.email.slice(0, 1).toUpperCase()}</span>
                  <span className="account-email">{user.email}</span>
                </span>
                <button type="button" className="btn-ghost btn-sm" onClick={() => void logout()} disabled={loggingOut}>
                  {loggingOut ? "正在退出…" : "退出登录"}
                </button>
              </div>
            )}
          </div>
        </div>
        <p className="hero-eyebrow">期末复习 · 材料驱动 · 模拟组卷</p>
        <h1>期末练场</h1>
        <p className="hero-lead">{user ? "你的材料、重点与模拟卷已经各就各位。" : "导入课件，按考试蓝图高效复习。"}</p>
        {!user && (
          <ul className="hero-stats" aria-hidden="true">
            <li><span>01</span>多份课件组合导入，逐页可溯源</li>
            <li><span>02</span>整理重点，逐条确认出处</li>
            <li><span>03</span>生成模拟卷，按蓝图演练</li>
          </ul>
        )}
      </header>

      {authLoading ? (
        <div className="loading-screen"><p role="status" className="loading-pill">正在检查登录状态…</p></div>
      ) : authError && !user ? (
        <div className="loading-screen">
          <p role="alert" className="loading-pill is-error">{authError}</p>
          <button type="button" className="btn-ghost btn-sm" onClick={() => void loadStatus()}>重新连接</button>
        </div>
      ) : user ? (
        <CourseWorkspace user={user} onUnauthorized={handleUnauthorized} />
      ) : (
        <>
          {remoteLegacyLocked && (
            <p className="auth-remote-note" role="status">
              检测到本机旧版课程数据。为避免被他人误认领，请由原使用者在部署本机打开本页面完成认领后，再从这里登录或注册。
            </p>
          )}
          <AuthPanel needsLegacyClaim={needsLegacyClaim} onAuthenticated={handleAuthenticated} />
        </>
      )}

      <footer className="site-footer">
        <span>Term Practice · Private Study Workspace</span>
        <span>Materials in, exam-ready out.</span>
      </footer>
    </main>
  );
}