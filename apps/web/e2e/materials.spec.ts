import { expect, test, type Page } from "@playwright/test";

import { mockAuthenticatedSession } from "../tests/e2e/support";

const course = { id: "course-1", name: "线性代数", created_at: 1 };

function material(
  id: string,
  original_name: string,
  format: string,
  status: "partial" | "failed" | "completed",
  coverage: {
    total_units: number;
    parsed_units: number;
    needs_confirmation_units: number;
    failed_units: number;
    percent: number;
  },
) {
  return {
    id,
    course_id: course.id,
    original_name,
    format,
    version: 1,
    is_current: true,
    size_bytes: 1024,
    status,
    created_at: 1,
    coverage,
  };
}

const readableGap = material("pdf-1", "mixed.pdf", "pdf", "partial", {
  total_units: 2,
  parsed_units: 1,
  needs_confirmation_units: 1,
  failed_units: 0,
  percent: 50,
});

const scanDetail = {
  ...readableGap,
  gaps: [
    {
      id: "scan-chunk",
      unit_key: "page:2",
      chunk_index: 0,
      text: "",
      status: "needs_confirmation",
      location: { page: 2, char_start: 0, char_end: 0 },
      error_codes: ["unreadable_image"],
      user_transcription: null,
    },
  ],
  source_chunks: [
    {
      id: "readable-chunk",
      unit_key: "page:1",
      chunk_index: 0,
      text: "向量空间的基",
      status: "parsed",
      location: { page: 1, char_start: 0, char_end: 6 },
      error_codes: [],
      user_transcription: null,
    },
    {
      id: "scan-chunk",
      unit_key: "page:2",
      chunk_index: 0,
      text: "",
      status: "needs_confirmation",
      location: { page: 2, char_start: 0, char_end: 0 },
      error_codes: ["unreadable_image"],
      user_transcription: null,
    },
  ],
  source_chunk_offset: 0,
  source_chunk_limit: 100,
};

async function openCourseList(page: Page) {
  await mockAuthenticatedSession(page);
  await page.route("**/api/courses", (route) => route.fulfill({ json: [course] }));
  await page.route("**/api/config/data-processing", (route) => route.fulfill({
    json: { external_model_processing: false, provider_label: null, notice_version: "model-processing-v1" },
  }));
  await page.goto("/");
}

test("A01 uploads a mixed PDF and shows its scan-page gap", async ({ page }) => {
  let uploaded = false;
  await openCourseList(page);
  await page.route("**/api/courses/course-1/materials", async (route) => {
    if (route.request().method() === "POST") {
      uploaded = true;
      await route.fulfill({ status: 202, json: readableGap });
      return;
    }
    await route.fulfill({ json: uploaded ? [readableGap] : [] });
  });
  await page.route("**/api/materials/pdf-1?*", (route) => route.fulfill({ json: scanDetail }));
  await page.getByRole("button", { name: "打开材料" }).click();

  await page.getByLabel("选择课件文件").setInputFiles({
    name: "mixed.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("PDF fixture with one readable page and one scan page"),
  });

  await expect(page.getByText("第 2 页")).toBeVisible();
  await expect(page.getByText("图片或扫描内容需要人工核对")).toBeVisible();
  await expect(page.getByText("向量空间的基")).toBeVisible();
});

test("A02 shows slide and document section locations", async ({ page }) => {
  const slides = material("pptx-1", "lecture.pptx", "pptx", "completed", {
    total_units: 1,
    parsed_units: 1,
    needs_confirmation_units: 0,
    failed_units: 0,
    percent: 100,
  });
  const notes = material("docx-1", "notes.docx", "docx", "completed", {
    total_units: 1,
    parsed_units: 1,
    needs_confirmation_units: 0,
    failed_units: 0,
    percent: 100,
  });
  await openCourseList(page);
  await page.route("**/api/courses/course-1/materials", (route) => route.fulfill({ json: [slides, notes] }));
  await page.route("**/api/materials/pptx-1?*", (route) =>
    route.fulfill({
      json: {
        ...slides,
        gaps: [],
        source_chunks: [
          {
            id: "slide-chunk",
            unit_key: "slide:3",
            chunk_index: 0,
            text: "矩阵乘法定义",
            status: "parsed",
            location: { slide: 3, title: "矩阵运算", char_start: 0, char_end: 6 },
            error_codes: [],
            user_transcription: null,
          },
        ],
        source_chunk_offset: 0,
        source_chunk_limit: 100,
      },
    }),
  );
  await page.route("**/api/materials/docx-1?*", (route) =>
    route.fulfill({
      json: {
        ...notes,
        gaps: [],
        source_chunks: [
          {
            id: "paragraph-chunk",
            unit_key: "paragraph:4",
            chunk_index: 0,
            text: "特征值和特征向量",
            status: "parsed",
            location: { paragraph: 4, heading_path: ["对角化", "特征值"], char_start: 0, char_end: 9 },
            error_codes: [],
            user_transcription: null,
          },
        ],
        source_chunk_offset: 0,
        source_chunk_limit: 100,
      },
    }),
  );
  await page.getByRole("button", { name: "打开材料" }).click();

  await page.getByRole("button", { name: /lecture\.pptx/ }).click();
  await expect(page.getByText("第 3 张幻灯片「矩阵运算」")).toBeVisible();
  await page.getByRole("button", { name: /notes\.docx/ }).click();
  await expect(page.getByText("对角化 / 特征值，第 4 段")).toBeVisible();
});

test("A15 lets a student retry a failed parse job", async ({ page }) => {
  const failed = material("failed-1", "failed.pdf", "pdf", "failed", {
    total_units: 1,
    parsed_units: 0,
    needs_confirmation_units: 0,
    failed_units: 1,
    percent: 0,
  });
  let retries = 0;
  await openCourseList(page);
  await page.route("**/api/courses/course-1/materials", (route) => route.fulfill({ json: [failed] }));
  await page.route("**/api/materials/failed-1/retry", async (route) => {
    retries += 1;
    await route.fulfill({ status: 202, json: { ...failed, status: "queued" } });
  });
  await page.route("**/api/materials/failed-1?*", (route) =>
    route.fulfill({
      json: {
        ...failed,
        gaps: [],
        source_chunks: [],
        source_chunk_offset: 0,
        source_chunk_limit: 100,
      },
    }),
  );
  await page.getByRole("button", { name: "打开材料" }).click();

  await page.getByRole("button", { name: "重试失败位置" }).first().click();
  await expect.poll(() => retries).toBe(1);
});
