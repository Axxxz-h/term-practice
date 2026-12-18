"use client";

import { useState } from "react";
import type { SourceChunk } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const errorLabels: Record<string, string> = {
  empty_page: "此页没有可提取文字",
  empty_source: "此位置没有可提取文字",
  invalid_file: "文件无法读取",
  parse_timeout: "解析超时，可从未完成位置重试",
  unreadable_chart: "图表内容需要人工核对",
  unreadable_formula: "公式内容需要人工核对",
  unreadable_image: "图片或扫描内容需要人工核对",
  unit_parse_failed: "此位置解析失败，可重试或手动补充",
};

interface SourcePreviewProps {
  materialId: string;
  chunks: SourceChunk[];
  onSaved: () => void;
}

function locationLabel(chunk: SourceChunk): string {
  const location = chunk.location;
  if (typeof location.page === "number") {
    return `第 ${location.page} 页${typeof location.char_start === "number" ? `，字符 ${location.char_start}–${location.char_end}` : ""}`;
  }
  if (typeof location.slide === "number") {
    const title = typeof location.title === "string" ? `「${location.title}」` : "";
    return `第 ${location.slide} 张幻灯片${title}`;
  }
  const section = Array.isArray(location.heading_path) ? location.heading_path.join(" / ") : "文档内容";
  if (typeof location.paragraph === "number") return `${section}，第 ${location.paragraph} 段`;
  if (typeof location.table === "number") return `${section}，表格 ${location.table} 第 ${location.row} 行第 ${location.cell} 格`;
  return section;
}

export function SourcePreview({ materialId, chunks, onSaved }: SourcePreviewProps) {
  return (
    <section aria-labelledby="source-preview-heading">
      <h3 id="source-preview-heading">出处与解析缺口</h3>
      {chunks.length === 0 && <p>解析任务尚未写入可预览片段。</p>}
      <ol>
        {chunks.map((chunk) => (
          <SourceChunkCard key={chunk.id} materialId={materialId} chunk={chunk} onSaved={onSaved} />
        ))}
      </ol>
    </section>
  );
}

function SourceChunkCard({
  materialId,
  chunk,
  onSaved,
}: {
  materialId: string;
  chunk: SourceChunk;
  onSaved: () => void;
}) {
  const [text, setText] = useState(chunk.text);
  const [confirmed, setConfirmed] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const canSave = Boolean(text.trim()) && confirmed;

  async function saveTranscription() {
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(
        `${apiBase}/api/materials/${materialId}/chunks/${chunk.id}/transcription`,
        {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, confirmed }),
        },
      );
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as { detail?: string };
        setMessage(body.detail ?? "补充文字保存失败。");
        return;
      }
      setText("");
      setConfirmed(false);
      setMessage("补充内容已保存，并标记为由你确认。");
      onSaved();
    } catch {
      setMessage("网络暂时不可用，补充内容尚未保存。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li>
      <article>
        <h4>{locationLabel(chunk)}</h4>
        {chunk.text ? <p style={{ whiteSpace: "pre-wrap" }}>{chunk.text}</p> : <p>没有可提取的文字。</p>}
        {chunk.user_transcription && chunk.user_transcription !== chunk.text && (
          <p>
            你确认的补充：<span style={{ whiteSpace: "pre-wrap" }}>{chunk.user_transcription}</span>
          </p>
        )}
        {chunk.status === "transcribed" && <p>此出处已由你补充并确认，可用于后续复习。</p>}
        {chunk.error_codes.length > 0 && (
          <ul aria-label="解析问题">
            {chunk.error_codes.map((code) => (
              <li key={code}>
                {chunk.status === "transcribed" ? "原材料该位置含图片、公式或未识别内容" : errorLabels[code] ?? "需要核对"}
              </li>
            ))}
          </ul>
        )}
        {(chunk.status === "needs_confirmation" || chunk.status === "failed") && (
          <div>
            <label>
              补充并核对这处内容
              <textarea
                value={text}
                maxLength={8000}
                rows={4}
                onChange={(event) => setText(event.currentTarget.value)}
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.currentTarget.checked)}
              />
              我已对照原课件确认这段文字
            </label>
            <button type="button" className="btn-primary btn-sm" disabled={busy || !canSave} onClick={saveTranscription}>
              保存确认内容
            </button>
            {!canSave && (
              <p>
                {text.trim()
                  ? "请勾选“我已对照原课件确认这段文字”后再保存。"
                  : "请填写补充文字，并勾选确认后再保存。"}
              </p>
            )}
          </div>
        )}
        {message && <p role="status">{message}</p>}
      </article>
    </li>
  );
}
