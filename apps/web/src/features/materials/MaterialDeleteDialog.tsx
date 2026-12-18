"use client";

import { useState } from "react";
import { createPortal } from "react-dom";
import type { Material } from "./types";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function MaterialDeleteDialog({
  material,
  onClose,
  onDeleted,
}: {
  material: Material;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}/api/materials/${material.id}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as { detail?: string };
        setError(body.detail ?? "材料暂时无法移除。");
        return;
      }
      onDeleted();
      onClose();
    } catch {
      setError("网络暂时不可用，材料尚未移除。");
    } finally {
      setBusy(false);
    }
  }

  const dialog = (
    <div role="dialog" aria-modal="true" aria-labelledby="remove-material-heading">
      <h3 id="remove-material-heading">移除“{material.original_name}”？</h3>
      <p>将删除这份材料及其出处片段。如果它有旧版本，旧版本会恢复为当前材料。</p>
      {error && <p role="alert">{error}</p>}
      <button type="button" className="btn-ghost" disabled={busy} onClick={onClose}>保留材料</button>
      <button type="button" className="btn-danger" disabled={busy} onClick={remove}>确认移除</button>
    </div>
  );
  return typeof document === "undefined" ? dialog : createPortal(dialog, document.body);
}
