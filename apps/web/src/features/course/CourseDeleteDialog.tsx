"use client";

import { useState } from "react";
import { createPortal } from "react-dom";
import type { Course } from "./CourseList";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

interface CourseDeleteDialogProps {
  course: Course;
  onClose: () => void;
  onDeleted: (deletionId: string) => void;
}

export function CourseDeleteDialog({ course, onClose, onDeleted }: CourseDeleteDialogProps) {
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [accepted, setAccepted] = useState(false);

  async function confirmDelete() {
    setDeleting(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}/api/courses/${encodeURIComponent(course.id)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!response.ok) {
        setError("删除请求未完成，请重试。");
        return;
      }
      const result = await response.json();
      setAccepted(true);
      onDeleted(result.deletion_id);
    } catch {
      setError("暂时无法连接服务，请检查网络后重试。");
    } finally {
      setDeleting(false);
    }
  }

  const dialog = (
    <section role="dialog" aria-modal="true" aria-labelledby="delete-course-title">
      <h2 id="delete-course-title">{accepted ? "删除请求已受理" : `删除“${course.name}”？`}</h2>
      {accepted ? (
        <>
          <p role="status">课程已从列表移除，后台正在清理相关数据。</p>
          <button type="button" className="btn-primary" onClick={onClose}>关闭</button>
        </>
      ) : (
        <>
          <p>删除后课程将立即无法访问，相关数据会在后台清理。</p>
          <button type="button" className="btn-danger" onClick={confirmDelete} disabled={deleting}>
            {deleting ? "提交中…" : "确认删除"}
          </button>
          <button type="button" className="btn-ghost" onClick={onClose} disabled={deleting}>取消</button>
          {error && <p role="alert">{error}</p>}
        </>
      )}
    </section>
  );
  return typeof document === "undefined" ? dialog : createPortal(dialog, document.body);
}