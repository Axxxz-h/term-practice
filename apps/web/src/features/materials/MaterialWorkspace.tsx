"use client";

import { useCallback, useEffect, useState } from "react";
import type { Course } from "../course/CourseList";
import { MaterialUpload } from "./MaterialUpload";
import { MaterialDeleteDialog } from "./MaterialDeleteDialog";
import { ParseCoverage } from "./ParseCoverage";
import { SourcePreview } from "./SourcePreview";
import type { Material, MaterialDetail } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface DataProcessingPolicy {
  external_model_processing: boolean;
  provider_label: string | null;
  notice_version: string;
}

function formatBytes(bytes: number | undefined | null) {
  const value = Number.isFinite(bytes) ? Number(bytes) : 0;
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
  if (value >= 1024) return `${Math.round(value / 1024)} KiB`;
  return `${value} B`;
}

function fileFormat(material: { format?: string | null; original_name: string }) {
  const explicit = material.format?.trim();
  if (explicit) return explicit.toUpperCase();
  const extension = material.original_name.includes(".")
    ? material.original_name.split(".").pop()
    : "";
  return extension?.toUpperCase() || "FILE";
}

function ModelConsentControl({
  material,
  onConfirmed,
}: {
  material: Material;
  onConfirmed: () => void;
}) {
  const [policy, setPolicy] = useState<DataProcessingPolicy | null>(null);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    void fetch(`${apiBase}/api/config/data-processing`, { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((next: DataProcessingPolicy | null) => {
        if (active && next?.external_model_processing) setPolicy(next);
      })
      .catch(() => {
        if (active) setMessage("无法读取外部模型处理说明，请稍后重试。");
      });
    return () => { active = false; };
  }, [material.id]);

  async function confirm() {
    if (!policy) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch(`${apiBase}/api/materials/${material.id}/consent`, {
        method: "POST",
        credentials: "include",
        headers: { "X-Model-Data-Consent": policy.notice_version },
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as { detail?: string };
        setMessage(body.detail ?? "无法更新材料处理同意，请稍后重试。");
        return;
      }
      setMessage("已更新当前外部模型处理同意，可以直接用于组卷。");
      onConfirmed();
    } catch {
      setMessage("网络暂时不可用，处理同意尚未更新。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="upload-note reconsent-note">
      <p>
        这份材料是在旧模型配置下上传的。将其用于生成模拟题前，需要重新确认发送给 {policy?.provider_label ?? "外部模型服务"} 的处理说明。
      </p>
      <label>
        <input
          type="checkbox"
          checked={checked}
          disabled={!policy || busy}
          onChange={(event) => setChecked(event.currentTarget.checked)}
        />
        我已阅读并同意按当前说明处理这份材料的课件片段
      </label>
      <button
        type="button"
        className="btn-primary btn-sm"
        disabled={!policy || !checked || busy}
        onClick={() => void confirm()}
      >
        {busy ? "正在确认…" : "确认材料处理同意"}
      </button>
      {message && <p role="status">{message}</p>}
    </div>
  );
}

export function MaterialWorkspace({ course }: { course: Course }) {
  const [materials, setMaterials] = useState<Material[]>([]);
  const [active, setActive] = useState<MaterialDetail | null>(null);
  const [removeTarget, setRemoveTarget] = useState<Material | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");

  const loadMaterials = useCallback(async () => {
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/materials`, {
        credentials: "include",
        cache: "no-store",
      });
      if (response.status === 401) {
        setMessage("登录状态已失效，请刷新页面重新登录。");
        return;
      }
      if (!response.ok) {
        setMessage("无法读取课程材料，请稍后重试。");
        return;
      }
      setMaterials((await response.json()) as Material[]);
      setMessage("");
    } catch {
      setMessage("课程材料暂时无法加载，请检查网络。");
    } finally {
      setLoading(false);
    }
  }, [course.id]);

  const loadDetail = useCallback(async (materialId: string, offset = 0, append = false) => {
    try {
      const response = await fetch(
        `${apiBase}/api/materials/${materialId}?limit=100&offset=${offset}`,
        { credentials: "include", cache: "no-store" },
      );
      if (!response.ok) {
        setMessage("无法读取材料解析详情。");
        return;
      }
      const detail = (await response.json()) as MaterialDetail;
      setActive((current) => {
        if (append && current?.id === detail.id) {
          const existing = new Set(current.source_chunks.map((chunk) => chunk.id));
          return {
            ...detail,
            source_chunks: [
              ...current.source_chunks,
              ...detail.source_chunks.filter((chunk) => !existing.has(chunk.id)),
            ],
          };
        }
        return detail;
      });
      setMaterials((current) => current.map((item) => (item.id === detail.id ? detail : item)));
      setMessage("");
    } catch {
      setMessage("材料解析详情暂时无法加载。");
    }
  }, []);

  useEffect(() => {
    void loadMaterials();
  }, [loadMaterials]);

  useEffect(() => {
    if (!active && materials.length > 0) void loadDetail(materials[0].id);
  }, [active, loadDetail, materials]);

  useEffect(() => {
    if (!active || (active.status !== "queued" && active.status !== "processing")) return;
    const timer = window.setInterval(() => {
      void loadMaterials();
      void loadDetail(active.id);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [active, loadDetail, loadMaterials]);

  function addUploaded(material: Material) {
    setMaterials((current) => [material, ...current.filter((item) => item.id !== material.id)]);
    setActive(null);
    void loadMaterials();
    void loadDetail(material.id);
  }

  function updateMaterial(materialId: string) {
    void loadMaterials();
    if (active?.id === materialId) void loadDetail(materialId);
  }

  const totalBytes = materials.reduce((sum, item) => sum + (Number.isFinite(item.size_bytes) ? item.size_bytes : 0), 0);
  const readyCount = materials.filter((item) => ["completed", "partial"].includes(item.status)).length;
  const formatCounts = materials.reduce<Record<string, number>>((counts, item) => {
    const key = fileFormat(item);
    counts[key] = (counts[key] ?? 0) + 1;
    return counts;
  }, {});

  return (
    <section aria-labelledby="materials-heading">
      <header className="tab-head">
        <div>
          <p className="section-kicker">STEP 01 · SOURCE MATERIALS</p>
          <h3 id="materials-heading">{course.name} · 课程材料</h3>
        </div>
        <p className="tab-lead">可以同时导入同一门课的多份 PPT、PDF、Word。后续重点与模拟题只会引用这里确认过的材料内容，并标明各自出处。</p>
      </header>
      {message && <p role="alert" className="inline-error">{message}</p>}
      <div className="materials-layout">
        <div className="stack">
          <MaterialUpload courseId={course.id} onUploaded={addUploaded} />
          <div className="panel material-list-panel">
            <div className="material-panel-head">
              <div>
                <p className="section-kicker">ACTIVE COMBO</p>
                <h4>当前课件组合</h4>
              </div>
              <span className="count-badge">{materials.length} 份</span>
            </div>
            {!loading && materials.length > 0 && (
              <div className="material-combo-summary">
                <span>{readyCount} 份可整理重点</span>
                <span>{Object.entries(formatCounts).map(([format, count]) => `${format} ${count}`).join(" · ")}</span>
                <span>合计 {formatBytes(totalBytes)}</span>
              </div>
            )}
            <p className="material-combo-help">多份课件会同屏列出；点击任意一份查看解析缺口和原文片段。同名文件重传会替换当前版本。</p>
            {loading ? (
              <p role="status" className="loading-pill">正在加载材料…</p>
            ) : materials.length === 0 ? (
              <div className="empty-state course-empty">
                <strong>还没有导入课件</strong>
                <p>先上传这一门课的 PPT、PDF 或 Word，支持多份一起使用。</p>
              </div>
            ) : (
              <ul aria-label="课程材料" className="material-cards">
                {materials.map((material) => {
                  const isActive = active?.id === material.id;
                  return (
                    <li key={material.id} className={`material-item ${isActive ? "is-active" : ""}`}>
                      <div className="material-item-top">
                        <button
                          type="button"
                          className="material-select"
                          aria-pressed={isActive}
                          onClick={() => void loadDetail(material.id)}
                        >
                          <span className="material-format" aria-hidden="true">{fileFormat(material)}</span>
                          <span className="material-item-main">
                            <strong>{material.original_name}</strong>
                            <span>第 {material.version} 版 · {formatBytes(material.size_bytes)} · {material.coverage?.percent ?? 0}% 已解析</span>
                          </span>
                        </button>
                        <button
                          type="button"
                          className="btn-danger-ghost btn-sm"
                          onClick={() => setRemoveTarget(material)}
                        >
                          移除材料
                        </button>
                      </div>
                      <ParseCoverage material={material} onChanged={() => updateMaterial(material.id)} />
                      {material.needs_model_consent && (
                        <ModelConsentControl material={material} onConfirmed={() => updateMaterial(material.id)} />
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
        {active && (
          <div className="panel material-detail">
            <header className="material-detail-head">
              <div>
                <p className="section-kicker">SOURCE PREVIEW</p>
                <h3>{active.original_name} · 第 {active.version} 版</h3>
              </div>
              <div className="material-detail-chips">
                <span className="mini-chip">{fileFormat(active)}</span>
                <span className="mini-chip">{formatBytes(active.size_bytes)}</span>
              </div>
            </header>
            <ParseCoverage material={active} onChanged={() => updateMaterial(active.id)} />
            <SourcePreview
              materialId={active.id}
              chunks={active.source_chunks}
              onSaved={() => {
                void loadMaterials();
                void loadDetail(active.id);
              }}
            />
            {active.source_chunks.length >= active.source_chunk_limit && (
              <button
                type="button"
                className="btn-ghost btn-sm"
                onClick={() =>
                  void loadDetail(active.id, active.source_chunks.length, true)
                }
              >
                加载更多出处片段
              </button>
            )}
          </div>
        )}
      </div>
      {removeTarget && (
        <MaterialDeleteDialog
          material={removeTarget}
          onClose={() => setRemoveTarget(null)}
          onDeleted={() => {
            if (active?.id === removeTarget.id) setActive(null);
            void loadMaterials();
          }}
        />
      )}
    </section>
  );
}