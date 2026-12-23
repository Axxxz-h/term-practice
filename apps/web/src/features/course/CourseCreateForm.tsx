"use client";

import { FolderPlus, ArrowRight } from "lucide-react";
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
        setError("课程创建失败，请重试。");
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
    <form onSubmit={submit} className="create-form">
      <div>
        <h3><FolderPlus size={21}/>创建新课程</h3>
        <p className="form-hint">支持 PPTX、PDF、Word 与图片，自动识别扫描页。</p>
      </div>
      <label htmlFor="course-name" className="sr-only">课程名称</label>
      <div className="create-row">
        <input
          id="course-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={120}
          required
          placeholder="输入课程名称，如高等数学"
        />
        <button type="submit" aria-label="创建课程" className="btn-primary" disabled={saving}>
          {saving ? "…" : <ArrowRight size={21}/>}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}