"use client";

import { useState, type FormEvent } from "react";
import type { Course } from "./CourseList";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface CourseCreateFormProps {
  onCreated: (course: Course) => void;
}

export function CourseCreateForm({ onCreated }: CourseCreateFormProps) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}/api/courses`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      if (!response.ok) {
        setError(response.status === 401 ? "登录状态已失效，请重新登录。" : "课程创建失败，请重试。" );
        return;
      }
      onCreated(await response.json());
      setName("");
    } catch {
      setError("暂时无法连接服务，请检查网络后重试。");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <label htmlFor="course-name">课程名称</label>
      <input
        id="course-name"
        value={name}
        onChange={(event) => setName(event.target.value)}
        maxLength={120}
        required
      />
      <button type="submit" disabled={saving}>
        {saving ? "创建中…" : "创建课程"}
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
