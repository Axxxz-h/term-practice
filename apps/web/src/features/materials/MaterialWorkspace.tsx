"use client";

import { useCallback, useEffect, useState } from "react";
import type { Course } from "../course/CourseList";
import { MaterialUpload } from "./MaterialUpload";
import { MaterialDeleteDialog } from "./MaterialDeleteDialog";
import { ParseCoverage } from "./ParseCoverage";
import { SourcePreview } from "./SourcePreview";
import type { Material, MaterialDetail } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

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

  return (
    <section aria-labelledby="materials-heading">
      <header className="tab-head">
        <div>
          <p className="section-kicker">STEP 01 · SOURCE MATERIALS</p>
          <h3 id="materials-heading">{course.name} · 课程材料</h3>
        </div>
        <p className="tab-lead">导入课件并核对解析结果。后续重点与模拟题只会引用这里确认过的材料内容。</p>
      </header>
      {message && <p role="alert">{message}</p>}
      <div className="materials-layout">
        <div className="stack">
          <MaterialUpload courseId={course.id} onUploaded={addUploaded} />
          <div className="panel material-list-panel">
            {loading ? (
              <p role="status">正在加载材料…</p>
            ) : materials.length === 0 ? (
              <p className="empty-state">还没有导入课件。</p>
            ) : (
              <ul aria-label="课程材料">
                {materials.map((material) => (
                  <li key={material.id}>
                    <button type="button" onClick={() => void loadDetail(material.id)}>
                      {material.original_name} · 第 {material.version} 版
                    </button>
                    <ParseCoverage material={material} onChanged={() => updateMaterial(material.id)} />
                    <button type="button" className="btn-danger-ghost btn-sm" onClick={() => setRemoveTarget(material)}>移除材料</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
        {active && (
          <div className="panel material-detail">
            <h3>{active.original_name} · 第 {active.version} 版</h3>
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
