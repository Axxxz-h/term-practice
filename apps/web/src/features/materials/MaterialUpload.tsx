"use client";

import { useEffect, useState, type ChangeEvent } from "react";
import type { Material } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface MaterialUploadProps {
  courseId: string;
  onUploaded: (material: Material) => void;
}

interface DataProcessingConfig {
  external_model_processing: boolean;
  provider_label: string | null;
  notice_version: string;
}

export function MaterialUpload({ courseId, onUploaded }: MaterialUploadProps) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [policy, setPolicy] = useState<DataProcessingConfig | null>(null);
  const [consent, setConsent] = useState(false);

  useEffect(() => {
    let active = true;
    void fetch(`${apiBase}/api/config/data-processing`, { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("无法读取材料处理说明。");
        return await response.json() as DataProcessingConfig;
      })
      .then((next) => {
        if (active) setPolicy(next);
      })
      .catch(() => {
        if (active) setMessage("无法确认材料处理方式，读取说明前暂不能上传。");
      });
    return () => { active = false; };
  }, []);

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
          headers: policy?.external_model_processing
            ? { "X-Model-Data-Consent": policy.notice_version }
            : undefined,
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
    <section aria-labelledby="material-upload-heading" className="material-upload">
      <h3 id="material-upload-heading">导入课件</h3>
      <p>支持 PDF、PPTX、DOCX。单份不超过 30 MiB；每门课程最多保留 10 个文件版本、总计 100 MiB。</p>
      {policy?.external_model_processing && <div className="upload-note">
        <p>
          生成模拟题时，系统会把本课程相关的课件片段发送给 {policy.provider_label ?? "外部模型服务"}。
          请在上传前确认你有权使用这些材料，并了解该服务的数据处理条款；不要上传包含身份证号、联系方式等个人敏感信息的材料。
        </p>
        <label>
          <input
            type="checkbox"
            checked={consent}
            onChange={(event) => setConsent(event.target.checked)}
          />
          我已阅读并同意按上述方式处理课件片段
        </label>
      </div>}
      <label className="file-picker">
        选择文件
        <input
          aria-label="选择课件文件"
          type="file"
          accept=".pdf,.pptx,.docx,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          multiple
          disabled={busy || policy === null || (policy.external_model_processing && !consent)}
          onChange={upload}
        />
      </label>
      {busy && <p role="status">正在上传…</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
