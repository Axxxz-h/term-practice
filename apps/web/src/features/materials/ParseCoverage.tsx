"use client";

import { useState } from "react";
import type { Material } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const labels: Record<Material["status"], string> = {
  queued: "等待解析",
  processing: "正在解析",
  completed: "解析完成",
  partial: "部分内容待确认",
  failed: "解析失败",
  canceled: "已取消",
};

interface ParseCoverageProps {
  material: Material;
  onChanged: () => void;
}
export function ParseCoverage({ material, onChanged }: ParseCoverageProps) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function updateTask(action: "retry" | "cancel") {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/materials/${material.id}/${action}`, {
        method: "POST",
        credentials: "include",
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as { detail?: string };
        setMessage(body.detail ?? "暂时无法更新解析任务。");
        return;
      }
      onChanged();
    } catch {
      setMessage("网络暂时不可用，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div aria-label={`${material.original_name} 解析覆盖`} className="coverage">
      <p>{labels[material.status]}</p>
      {material.coverage.total_units > 0 ? (
        <>
          <progress
            aria-label="已解析范围"
            max={material.coverage.total_units}
            value={material.coverage.parsed_units}
          />
          <p>
            已解析 {material.coverage.parsed_units}/{material.coverage.total_units} 个位置
            {material.coverage.needs_confirmation_units > 0 &&
              `；${material.coverage.needs_confirmation_units} 处待确认`}
            {material.coverage.failed_units > 0 && `；${material.coverage.failed_units} 处失败`}
          </p>
        </>
      ) : (
        <p>解析范围将在后台任务启动后显示。</p>
      )}
      {material.coverage.needs_confirmation_units > 0 && (
        <p className="parse-quality-hint">
          有 {material.coverage.needs_confirmation_units} 处公式、图表或扫描内容需要人工核对，建议展开材料逐处确认后再组卷。
        </p>
      )}
      {material.coverage.failed_units > 0 && (
        <p className="parse-quality-hint is-error">
          有 {material.coverage.failed_units} 处解析失败，可先重试；仍失败时展开材料手动补充原文。
        </p>
      )}
      {(material.status === "failed" || material.coverage.failed_units > 0) && (
        <button type="button" disabled={busy} onClick={() => updateTask("retry")}>
          重试失败位置
        </button>
      )}
      {(material.status === "queued" || material.status === "processing") && (
        <button type="button" disabled={busy} onClick={() => updateTask("cancel")}>
          取消解析
        </button>
      )}
      {message && <p role="alert">{message}</p>}
    </div>
  );
}
