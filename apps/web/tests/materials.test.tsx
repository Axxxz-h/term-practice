import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MaterialUpload } from "../src/features/materials/MaterialUpload";
import { MaterialDeleteDialog } from "../src/features/materials/MaterialDeleteDialog";
import { ParseCoverage } from "../src/features/materials/ParseCoverage";
import { SourcePreview } from "../src/features/materials/SourcePreview";
import type { Material } from "../src/features/materials/types";

const material: Material = {
  id: "material-1",
  course_id: "course-1",
  original_name: "week-1.pdf",
  format: "pdf",
  version: 1,
  is_current: true,
  size_bytes: 100,
  status: "partial",
  created_at: 1,
  coverage: {
    total_units: 3,
    parsed_units: 2,
    needs_confirmation_units: 1,
    failed_units: 1,
    percent: 67,
  },
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("material import and review", () => {
  it("uploads selected files with session credentials and reports queued state", async () => {
    const onUploaded = vi.fn();
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ external_model_processing: false, provider_label: null, notice_version: "model-processing-v1" }),
      })
      .mockResolvedValueOnce({ ok: true, json: async () => material });
    vi.stubGlobal("fetch", fetchMock);
    render(<MaterialUpload courseId="course-1" onUploaded={onUploaded} />);
    const file = new File(["%PDF"], "week-1.pdf", { type: "application/pdf" });

    fireEvent.change(screen.getByLabelText("选择课件文件"), {
      target: { files: [file] },
    });

    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(material));
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/courses/course-1/materials",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
    expect(screen.getByRole("status").textContent).toContain("已接收");
  });

  it("requires consent before upload when course excerpts go to an external model", async () => {
    const onUploaded = vi.fn();
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          external_model_processing: true,
          provider_label: "校方配置的模型服务",
          notice_version: "model-processing-v1",
        }),
      })
      .mockResolvedValueOnce({ ok: true, json: async () => material });
    vi.stubGlobal("fetch", fetchMock);
    render(<MaterialUpload courseId="course-1" onUploaded={onUploaded} />);
    const fileInput = await screen.findByLabelText("选择课件文件") as HTMLInputElement;
    expect(fileInput.disabled).toBe(true);
    expect(screen.getByText(/发送给 校方配置的模型服务/)).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(fileInput.disabled).toBe(false);
    fireEvent.change(fileInput, {
      target: { files: [new File(["source"], "week-1.pdf", { type: "application/pdf" })] },
    });

    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(material));
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://localhost:8000/api/courses/course-1/materials",
      expect.objectContaining({
        headers: { "X-Model-Data-Consent": "model-processing-v1" },
      }),
    );
  });

  it("shows readable coverage gaps and lets the student retry failed work", async () => {
    const onChanged = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => material }));
    render(<ParseCoverage material={material} onChanged={onChanged} />);

    expect(screen.getByText("部分内容待确认")).toBeTruthy();
    expect(screen.getByText(/已解析 2\/3 个位置；1 处待确认/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重试失败位置" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("asks for explicit confirmation before reparsing with local OCR", async () => {
    const onChanged = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => material });
    vi.stubGlobal("fetch", fetchMock);
    render(<ParseCoverage material={material} onChanged={onChanged} />);

    fireEvent.click(screen.getByRole("button", { name: "用本机 OCR 重新解析" }));
    expect(screen.getByText(/从头重跑整份材料/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "暂不重新解析" }));
    expect(screen.queryByRole("button", { name: "确认重新解析" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "用本机 OCR 重新解析" }));
    fireEvent.click(screen.getByRole("button", { name: "确认重新解析" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/materials/material-1/reparse",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("shows OCR metadata badge and image label for parsed image content", () => {
    render(
      <SourcePreview
        materialId="material-1"
        chunks={[
          {
            id: "chunk-ocr",
            unit_key: "page:1",
            chunk_index: 0,
            text: "Gradient descent update rule",
            status: "parsed",
            location: {
              page: 1,
              image: true,
              ocr: {
                engine: "rapidocr",
                images: 1,
                recognized_images: 1,
                failed_images: 0,
                lines: 1,
                avg_score: 0.96,
                full_page: true,
              },
            },
            error_codes: [],
            user_transcription: null,
          },
        ]}
        onSaved={vi.fn()}
      />,
    );

    expect(screen.getByText("图片内容")).toBeTruthy();
    expect(screen.getByText("整页 OCR · 已识别图片 · 置信度 96%")).toBeTruthy();
  });

  it("requires explicit confirmation before saving a source transcription", async () => {
    const onSaved = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <SourcePreview
        materialId="material-1"
        chunks={[
          {
            id: "chunk-1",
            unit_key: "page:2",
            chunk_index: 0,
            text: "",
            status: "needs_confirmation",
            location: { page: 2 },
            error_codes: ["unreadable_image"],
            user_transcription: null,
          },
        ]}
        onSaved={onSaved}
      />,
    );

    expect(screen.getByText("第 2 页")).toBeTruthy();
    expect(screen.getByText("图片或扫描内容未能可靠识别，请人工核对")).toBeTruthy();
    const save = screen.getByRole("button", { name: "保存确认内容" }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText("补充并核对这处内容"), {
      target: { value: "A = B" },
    });
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/materials/material-1/chunks/chunk-1/transcription",
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
  });

  it("prefills extracted text and explains why saving is disabled until confirmed", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <SourcePreview
        materialId="material-1"
        chunks={[
          {
            id: "chunk-2",
            unit_key: "page:1",
            chunk_index: 0,
            text: "第一章 算法引论",
            status: "needs_confirmation",
            location: { page: 1 },
            error_codes: ["unreadable_image"],
            user_transcription: null,
          },
        ]}
        onSaved={vi.fn()}
      />,
    );

    const box = screen.getByLabelText("补充并核对这处内容") as HTMLTextAreaElement;
    expect(box.value).toBe("第一章 算法引论");
    const save = screen.getByRole("button", { name: "保存确认内容" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect(screen.getByText("请勾选“我已对照原课件确认这段文字”后再保存。")).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string)).toEqual({
      text: "第一章 算法引论",
      confirmed: true,
    });
  });

  it("flags suspected garbled formulas before they are used for exam generation", () => {
    render(
      <SourcePreview
        materialId="material-1"
        chunks={[
          {
            id: "chunk-garbled",
            unit_key: "page:5",
            chunk_index: 4,
            text: "最坏情况下的时间复杂性：\n),(maxmax INT(N)T\nNDI\n ),(max\n1\nINet\nk\ni\niiDI N",
            status: "transcribed",
            location: { page: 5 },
            error_codes: ["unreadable_image"],
            user_transcription: null,
          },
        ]}
        onSaved={vi.fn()}
      />,
    );

    expect(screen.getByText("疑似公式或乱码")).toBeTruthy();
    expect(screen.getByText(/检测到 1 个片段的公式符号顺序异常或括号不匹配/)).toBeTruthy();
    expect(screen.getByText("疑似公式/乱码，请对照原课件核对")).toBeTruthy();
  });

  it("asks before deleting a material and keeps the session cookie", async () => {
    const onDeleted = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ removed: true }) });
    vi.stubGlobal("fetch", fetchMock);
    render(
      <MaterialDeleteDialog material={material} onClose={vi.fn()} onDeleted={onDeleted} />,
    );

    expect(screen.getByRole("heading", { name: "移除“week-1.pdf”？" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "确认移除" }));

    await waitFor(() => expect(onDeleted).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/materials/material-1",
      expect.objectContaining({ method: "DELETE", credentials: "include" }),
    );
  });
});
