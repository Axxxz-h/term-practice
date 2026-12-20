"use client";

import { useState, type FormEvent } from "react";
import type { AuthUser } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type AuthMode = "login" | "register" | "claim";

interface AuthPanelProps {
  needsLegacyClaim: boolean;
  onAuthenticated: (user: AuthUser) => void;
}

const endpointByMode: Record<AuthMode, string> = {
  login: "/api/auth/login",
  register: "/api/auth/register",
  claim: "/api/auth/claim-legacy",
};

const submitLabel: Record<AuthMode, string> = {
  login: "登录并进入复习台",
  register: "创建账号并开始使用",
  claim: "认领旧数据并进入",
};

export function AuthPanel({ needsLegacyClaim, onAuthenticated }: AuthPanelProps) {
  const [mode, setMode] = useState<AuthMode>(needsLegacyClaim ? "claim" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanEmail = email.trim();
    if (!cleanEmail) {
      setError("请输入邮箱地址。");
      return;
    }
    if (password.length < 8) {
      setError("密码至少需要 8 个字符。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}${endpointByMode[mode]}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: cleanEmail, password }),
      });
      const body = (await response.json().catch(() => ({}))) as {
        detail?: string;
        user?: AuthUser;
      };
      if (!response.ok || !body.user) {
        setError(body.detail ?? (response.status === 401 ? "邮箱或密码不正确。" : "暂时无法完成登录，请稍后重试。"));
        return;
      }
      setPassword("");
      onAuthenticated(body.user);
    } catch {
      setError("无法连接服务，请检查网络后重试。");
    } finally {
      setBusy(false);
    }
  }

  function switchMode(next: AuthMode) {
    setMode(next);
    setError("");
  }

  return (
    <section className="auth-shell" aria-label="账号入口">
      <div className="auth-story">
        <p className="section-kicker">YOUR PRIVATE STUDY SPACE</p>
        <h2>一人一套复习空间，<br />多人共用也互不打扰。</h2>
        <p className="auth-story-lead">
          每位使用者都有独立的课程、课件、重点与模拟卷。你可以把同一门课的多份 PPT、PDF、Word 放在一起整理，系统会逐条回到材料原文核对。
        </p>
        <ul className="auth-features">
          <li>
            <span className="auth-feature-index">01</span>
            <div><strong>多课件组合</strong><p>同一门课可同时导入多份课件，重点整理会兼顾每一份材料。</p></div>
          </li>
          <li>
            <span className="auth-feature-index">02</span>
            <div><strong>逐条材料溯源</strong><p>考试范围只负责筛选与排序，不会替代课件成为知识来源。</p></div>
          </li>
          <li>
            <span className="auth-feature-index">03</span>
            <div><strong>完整模拟作答</strong><p>按蓝图组卷、限时作答、参考评分与复习清单一次串起来。</p></div>
          </li>
        </ul>
        <p className="auth-privacy-note">账号仅用于区分个人数据；无需邮箱验证码，注册后立即可用。</p>
      </div>

      <div className="auth-card panel" data-liquid>
        <div className="auth-card-head">
          <span className="auth-orb" aria-hidden="true" />
          <div>
            <p className="section-kicker">TERM PRACTICE ACCOUNT</p>
            <h3>{needsLegacyClaim && mode === "claim" ? "认领本机已有课程" : mode === "login" ? "欢迎回来" : "创建你的学习账号"}</h3>
          </div>
        </div>

        {needsLegacyClaim && (
          <div className="auth-legacy-banner" role="status">
            <strong>检测到本机旧版课程数据</strong>
            <p>设置邮箱和密码后，原「期末练场」里的课程、课件、重点与模拟卷会完整归入这个账号；之后其他账号看不到这些内容。</p>
          </div>
        )}

        <div className="auth-mode-tabs" role="tablist" aria-label="账号操作">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={mode === "login" ? "is-active" : ""}
            onClick={() => switchMode("login")}
          >
            登录
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            className={mode === "register" ? "is-active" : ""}
            onClick={() => switchMode("register")}
          >
            注册
          </button>
          {needsLegacyClaim && (
            <button
              type="button"
              role="tab"
              aria-selected={mode === "claim"}
              className={mode === "claim" ? "is-active" : ""}
              onClick={() => switchMode("claim")}
            >
              认领旧数据
            </button>
          )}
        </div>

        <form className="auth-form" onSubmit={submit} noValidate>
          <div className="auth-field">
            <label htmlFor="auth-email">邮箱</label>
            <input
              id="auth-email"
              type="email"
              name="email"
              autoComplete="email"
              inputMode="email"
              value={email}
              onChange={(event) => setEmail(event.currentTarget.value)}
              placeholder="name@example.com"
              maxLength={320}
              disabled={busy}
              required
            />
          </div>
          <div className="auth-field">
            <label htmlFor="auth-password">密码</label>
            <div className="auth-password-row">
              <input
                id="auth-password"
                type={showPassword ? "text" : "password"}
                name="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(event) => setPassword(event.currentTarget.value)}
                placeholder={mode === "login" ? "输入密码" : "至少 8 个字符"}
                minLength={8}
                maxLength={128}
                disabled={busy}
                required
              />
              <button
                type="button"
                className="btn-ghost btn-sm auth-eye"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "隐藏密码" : "显示密码"}
                aria-pressed={showPassword}
              >
                {showPassword ? "隐藏" : "显示"}
              </button>
            </div>
          </div>
          {(mode === "register" || mode === "claim") && (
            <p className="auth-hint">密码长度 8–128 位，不能以空格开头或结尾。请妥善保存，忘记密码需重新注册账号。</p>
          )}
          {error && <p role="alert" className="auth-error">{error}</p>}
          <button type="submit" className="btn-primary auth-submit" disabled={busy}>
            {busy ? "正在处理…" : submitLabel[mode]}
          </button>
        </form>

        <p className="auth-switch-note">
          {mode === "login" ? "还没有账号？" : "已经有账号？"}
          <button type="button" className="auth-link" onClick={() => switchMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "注册新账号" : "直接登录"}
          </button>
        </p>
      </div>
    </section>
  );
}