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
  const [confirmReparse, setConfirmReparse] = useState(false);

  async function updateTask(action: "retry" | "cancel" | "reparse") {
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
      setConfirmReparse(false);
      onChanged();
    } catch {
      setMessage("网络暂时不可用，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  const activeTask = material.status === "queued" || material.status === "processing";
  const canReparse = !activeTask && (material.status === "completed" || material.status === "partial" || material.status === "failed" || material.status === "canceled");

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
          有 {material.coverage.needs_confirmation_units} 处图片、公式、图表或扫描内容未能自动可靠识别，建议展开材料逐处核对后再组卷；也可用本机 OCR 重新解析整份材料。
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
      {canReparse && !confirmReparse && (
        <button type="button" disabled={busy} onClick={() => setConfirmReparse(true)}>
          用本机 OCR 重新解析
        </button>
      )}
      {confirmReparse && (
        <div role="group" aria-label="确认重新解析" className="reparse-confirm">
          <p>
            将用当前解析器（含本机 OCR）从头重跑整份材料，旧的重点出处可能变为不可用，需要重新确认重点。
          </p>
          <button type="button" disabled={busy} onClick={() => void updateTask("reparse")}>
            {busy ? "正在提交…" : "确认重新解析"}
          </button>
          <button type="button" disabled={busy} onClick={() => setConfirmReparse(false)}>
            暂不重新解析
          </button>
        </div>
      )}
      {activeTask && (
        <button type="button" disabled={busy} onClick={() => updateTask("cancel")}>
          取消解析
        </button>
      )}
      {message && <p role="alert">{message}</p>}
    </div>
  );
}
