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
  material_limits?: {
    max_file_bytes: number;
    max_current_materials: number;
    max_total_bytes: number;
  };
}

interface UploadProgress {
  name: string;
  state: "uploading" | "done" | "error";
  detail: string;
}

function mib(bytes: number) {
  return Math.round(bytes / (1024 * 1024));
}

export function MaterialUpload({ courseId, onUploaded }: MaterialUploadProps) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [policy, setPolicy] = useState<DataProcessingConfig | null>(null);
  const [consent, setConsent] = useState(false);
  const [progress, setProgress] = useState<UploadProgress[]>([]);
  const [dragging, setDragging] = useState(false);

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

  async function uploadFiles(files: File[]) {
    if (files.length === 0 || busy) return;
    setBusy(true);
    setMessage("");
    setProgress(files.map((file) => ({ name: file.name, state: "uploading", detail: "正在上传…" })));
    const outcomes: string[] = [];
    const errors: string[] = [];
    let successCount = 0;
    const maxBytes = policy?.material_limits?.max_file_bytes;
    try {
      for (const [index, file] of files.entries()) {
        if (maxBytes && file.size > maxBytes) {
          const detail = `超过单份 ${mib(maxBytes)} MiB 上限`;
          setProgress((current) => current.map((item, itemIndex) =>
            itemIndex === index ? { ...item, state: "error", detail } : item));
          errors.push(`${file.name}：${detail}。`);
          continue;
        }
        try {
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
            const detail = body.detail ?? `无法上传 ${file.name}。`;
            setProgress((current) => current.map((item, itemIndex) =>
              itemIndex === index ? { ...item, state: "error", detail } : item));
            errors.push(`${file.name}：${detail}`);
            continue;
          }
          const material = (await response.json()) as Material;
          onUploaded(material);
          successCount += 1;
          outcomes.push(`${file.name} 已接收，正在排队解析。`);
          setProgress((current) => current.map((item, itemIndex) =>
            itemIndex === index ? { ...item, state: "done", detail: "已接收，排队解析中" } : item));
        } catch {
          setProgress((current) => current.map((item, itemIndex) =>
            itemIndex === index ? { ...item, state: "error", detail: "网络中断，未上传成功" } : item));
          errors.push(`${file.name}：网络中断，未上传成功。`);
        }
      }
      const summary = successCount > 0
        ? `${successCount} 份已接收，正在排队解析。`
        : "本次没有文件上传成功，请查看失败原因后重试。";
      setMessage([summary, ...errors].join(" "));
    } finally {
      setBusy(false);
    }
  }

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    void uploadFiles(files);
  }

  const maxFileMiB = policy?.material_limits ? mib(policy.material_limits.max_file_bytes) : 30;
  const maxCount = policy?.material_limits?.max_current_materials ?? 20;
  const maxTotalMiB = policy?.material_limits ? mib(policy.material_limits.max_total_bytes) : 300;
  const disabled = busy || policy === null || (policy.external_model_processing && !consent);

  return (
    <section aria-labelledby="material-upload-heading" className="material-upload panel">
      <header className="upload-head">
        <div>
          <p className="section-kicker">ADD MATERIALS</p>
          <h3 id="material-upload-heading">导入课件</h3>
        </div>
        <span className="upload-badge" aria-hidden="true">PDF · PPTX · DOCX · 图片</span>
      </header>
      <p className="upload-description">
        可一次选择多份文件。支持 PDF、PPTX、DOCX 以及 PNG、JPG、WebP 图片；图片、扫描页与课件内嵌图会在本机自动 OCR。
        同一门课同时保留最多 {maxCount} 份当前课件（同名重传会生成新版本并替换当前版），单份不超过 {maxFileMiB} MiB，全部版本合计不超过 {maxTotalMiB} MiB。
      </p>
      {policy?.external_model_processing && (
        <div className="upload-note">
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
        </div>
      )}
      <label
        className={`file-picker ${dragging ? "is-dragging" : ""} ${disabled ? "is-disabled" : ""}`}
        onDragOver={(event) => {
          if (disabled) return;
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (disabled) return;
          void uploadFiles(Array.from(event.dataTransfer.files ?? []));
        }}
      >
        <span className="file-picker-icon" aria-hidden="true">＋</span>
        <span className="file-picker-copy">
          <strong>{busy ? "正在上传…" : "选择文件，或把课件、截图拖到这里"}</strong>
          <span>支持一次上传多份课件或图片，解析完成后可在下方逐份核对原文与 OCR 结果。</span>
        </span>
        <input
          aria-label="选择课件文件"
          type="file"
          accept=".pdf,.pptx,.docx,.png,.jpg,.jpeg,.webp,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/png,image/jpeg,image/webp"
          multiple
          disabled={disabled}
          onChange={upload}
        />
      </label>
      {progress.length > 0 && (
        <ul className="upload-progress" aria-label="上传进度">
          {progress.map((item, index) => (
            <li key={`${item.name}-${index}`} data-state={item.state}>
              <span className="upload-progress-name">{item.name}</span>
              <span className="upload-progress-detail">{item.detail}</span>
            </li>
          ))}
        </ul>
      )}
      {message && <p role="status" className="upload-message">{message}</p>}
    </section>
  );
}