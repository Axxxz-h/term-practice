"use client";

import { useState, type FormEvent } from "react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
type Mode = "login" | "register" | "verify" | "reset-request" | "reset-complete";

interface AuthPanelProps {
  onSignedIn: () => void;
}

export function AuthPanel({ onSignedIn }: AuthPanelProps) {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");

    let path = "";
    let body: Record<string, string> = {};
    if (mode === "login" || mode === "register") {
      path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      body = { email, password };
    } else if (mode === "verify") {
      path = "/api/auth/verify-email";
      body = { token };
    } else if (mode === "reset-request") {
      path = "/api/auth/password-reset/request";
      body = { email };
    } else {
      path = "/api/auth/password-reset/complete";
      body = { token, new_password: password };
    }

    try {
      const response = await fetch(`${apiBase}${path}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(result.detail ?? "操作失败，请检查信息后重试。");
        return;
      }
      if (mode === "login") {
        onSignedIn();
      } else if (mode === "register") {
        setMode("verify");
        setNotice("验证码已发送，请查看邮箱后输入验证码。");
      } else if (mode === "verify") {
        setMode("login");
        setNotice("邮箱验证成功，请登录。");
      } else if (mode === "reset-request") {
        setMode("reset-complete");
        setNotice("如果邮箱已注册，重置验证码已发送。");
      } else {
        setMode("login");
        setPassword("");
        setToken("");
        setNotice("密码已更新，请使用新密码登录。");
      }
    } catch {
      setError("暂时无法连接服务，请检查网络后重试。");
    }
  }

  const title = {
    login: "登录期末练场",
    register: "创建账户",
    verify: "验证邮箱",
    "reset-request": "找回密码",
    "reset-complete": "设置新密码",
  }[mode];

  return (
    <section aria-labelledby="auth-title">
      <h2 id="auth-title">{title}</h2>
      <form onSubmit={submit}>
        {(mode === "login" || mode === "register" || mode === "reset-request") && (
          <>
            <label htmlFor="auth-email">邮箱</label>
            <input id="auth-email" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
          </>
        )}
        {(mode === "login" || mode === "register" || mode === "reset-complete") && (
          <>
            <label htmlFor="auth-password">{mode === "reset-complete" ? "新密码" : "密码"}</label>
            <input id="auth-password" type="password" minLength={12} maxLength={128} autoComplete={mode === "login" ? "current-password" : "new-password"} required value={password} onChange={(event) => setPassword(event.target.value)} />
          </>
        )}
        {(mode === "verify" || mode === "reset-complete") && (
          <>
            <label htmlFor="auth-token">邮箱验证码</label>
            <input id="auth-token" required value={token} onChange={(event) => setToken(event.target.value)} />
          </>
        )}
        <button type="submit">提交</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {mode === "login" && (
        <div>
          <button type="button" onClick={() => setMode("register")}>创建账户</button>
          <button type="button" onClick={() => setMode("reset-request")}>忘记密码</button>
        </div>
      )}
      {(mode === "register" || mode === "reset-request" || mode === "verify" || mode === "reset-complete") && (
        <button type="button" onClick={() => setMode("login")}>返回登录</button>
      )}
    </section>
  );
}
