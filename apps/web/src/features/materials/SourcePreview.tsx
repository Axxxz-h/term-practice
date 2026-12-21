"use client";

import { useState } from "react";
import type { SourceChunk } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const errorLabels: Record<string, string> = {
  empty_page: "此页没有可提取文字",
  empty_source: "此位置没有可提取文字",
  invalid_file: "文件无法读取",
  parse_timeout: "解析超时，可从未完成位置重试",
  unreadable_chart: "图表内容未能自动提取，请人工核对",
  unreadable_formula: "公式内容需要人工核对",
  unreadable_image: "图片或扫描内容未能可靠识别，请人工核对",
  unit_parse_failed: "此位置解析失败，可重试或手动补充",
};

interface SourcePreviewProps {
  materialId: string;
  chunks: SourceChunk[];
  onSaved: () => void;
}

function locationLabel(chunk: SourceChunk): string {
  const location = chunk.location;
  if (location.image === true) return "图片内容";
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

export function ocrBadgeLabel(chunk: SourceChunk): string | null {
  const ocr = chunk.location.ocr;
  if (!ocr || typeof ocr !== "object") return null;
  const images = typeof ocr.images === "number" ? ocr.images : 0;
  const recognized = typeof ocr.recognized_images === "number" ? ocr.recognized_images : 0;
  const score = typeof ocr.avg_score === "number" ? Math.round(ocr.avg_score * 100) : null;
  const mode = ocr.full_page ? "整页 OCR" : "本机 OCR";
  const parts = [mode];
  if (recognized > 0) {
    parts.push(images > 1 ? `识别 ${recognized}/${images} 张图` : "已识别图片");
  }
  if (score !== null && recognized > 0) parts.push(`置信度 ${score}%`);
  return parts.join(" · ");
}

export function looksGarbledFormula(text: string): boolean {
  const compact = text.replace(/\s+/g, "");
  if (compact.length < 40) return false;
  if (/\)\s*,\s*\(/.test(text)) return true;
  if (/(max|min|log|exp|INT)\s*(max|min|log|exp|INT)/i.test(text)) return true;
  const denseSymbols = compact.match(/[()[\]{}|<>/\\=,+*^_]{3,}/g) ?? [];
  if (denseSymbols.length >= 2) return true;
  const open = (compact.match(/\(/g) ?? []).length;
  const close = (compact.match(/\)/g) ?? []).length;
  return Math.abs(open - close) >= 4 && compact.length < 800;
}

export function SourcePreview({ materialId, chunks, onSaved }: SourcePreviewProps) {
  const attention = chunks.filter((chunk) => chunk.status === "needs_confirmation" || chunk.status === "failed");
  const suspected = chunks.filter((chunk) => looksGarbledFormula(chunk.text));
  return (
    <section aria-labelledby="source-preview-heading">
      <h3 id="source-preview-heading">出处与解析缺口</h3>
      {attention.length > 0 && (
        <div role="status" className="parse-quality-summary">
          <strong>解析质量提示</strong>
          <p>
            当前有 {attention.length} 个片段需要核对。图片与扫描页已自动尝试本机 OCR，但低置信度内容、复杂公式或图表仍可能缺失或乱码。
            请对照原课件检查下方标出的片段，必要时填写补充文字并勾选确认。
          </p>
        </div>
      )}
      {suspected.length > 0 && (
        <div role="status" className="parse-quality-summary is-garbled">
          <strong>疑似公式或乱码</strong>
          <p>
            检测到 {suspected.length} 个片段的公式符号顺序异常或括号不匹配，直接用于出题可能导致题面错误。
            建议先展开下方标有“疑似公式/乱码”的片段，对照原课件核对或补充。
          </p>
        </div>
      )}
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

  const needsAttention = chunk.status === "needs_confirmation" || chunk.status === "failed";
  const garbled = looksGarbledFormula(chunk.text);
  const ocrLabel = ocrBadgeLabel(chunk);
  const className = [needsAttention ? "chunk-attention" : "", garbled ? "chunk-garbled" : ""].filter(Boolean).join(" ");
  return (
    <li>
      <article className={className || undefined}>
        <h4>{locationLabel(chunk)}</h4>
        {ocrLabel && <span className="chunk-ocr-badge">{ocrLabel}</span>}
        {garbled && <span className="chunk-quality-badge">疑似公式/乱码，请对照原课件核对</span>}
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
