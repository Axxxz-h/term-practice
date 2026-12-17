"use client";

import { useState, type ChangeEvent } from "react";
import type { Material } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface MaterialUploadProps {
  courseId: string;
  onUploaded: (material: Material) => void;
}

export function MaterialUpload({ courseId, onUploaded }: MaterialUploadProps) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (files.length === 0) return;
    setBusy(true);
    setMessage("");
    try {
      const outcomes: string[] = [];
      for (const file of files) {
        const form = new FormData();
        form.append("file", file);
        const response = await fetch(`${apiBase}/api/courses/${courseId}/materials`, {
          method: "POST",
          credentials: "include",
          body: form,
        });
        if (!response.ok) {
          const body = (await response.json().catch(() => ({}))) as { detail?: string };
          outcomes.push(body.detail ?? `无法上传 ${file.name}。`);
          continue;
        }
        onUploaded((await response.json()) as Material);
        outcomes.push(`${file.name} 已接收，正在排队解析。`);
      }
      setMessage(outcomes.join(" "));
    } catch {
      setMessage("上传暂时失败，请检查网络后重试。文件不会在失败时被静默忽略。 ");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="material-upload-heading">
      <h3 id="material-upload-heading">导入课件</h3>
      <p>支持 PDF、PPTX、DOCX。单份不超过 30 MiB；每门课程最多保留 10 个文件版本、总计 100 MiB。</p>
      <label>
        选择文件
        <input
          aria-label="选择课件文件"
          type="file"
          accept=".pdf,.pptx,.docx,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          multiple
          disabled={busy}
          onChange={upload}
        />
      </label>
      {busy && <p role="status">正在上传…</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
