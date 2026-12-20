import type { Page } from "@playwright/test";

export async function mockAuthenticatedSession(page: Page) {
  await page.route("**/api/auth/status", (route) => route.fulfill({
    json: {
      authenticated: true,
      user: { id: "e2e-user", email: "e2e@example.com" },
      needs_legacy_claim: false,
    },
  }));
  await page.route("**/api/auth/logout", (route) => route.fulfill({ status: 204 }));
}

export async function openAttempt(
  page: Page,
  control: "short_text" | "long_text",
  options: { timerSeconds?: number } = {},
) {
  let savedAnswer: string | null = null;
  let submitted = false;
  let serverTimedOut = false;
  let serverTime = 100;
  const deadlineAt = options.timerSeconds ? serverTime + options.timerSeconds : null;

  await mockAuthenticatedSession(page);
  await page.route("**/api/courses", (route) => route.fulfill({
    json: [{ id: "course-1", name: "通识课", created_at: 1 }],
  }));
  await page.route("**/api/config/data-processing", (route) => route.fulfill({
    json: { external_model_processing: false, provider_label: null, notice_version: "model-processing-v1" },
  }));
  await page.route("**/api/courses/course-1/blueprints/latest", (route) => route.fulfill({
    json: {
      id: "blueprint-1",
      version: 1,
      status: "validated",
      payload: {
        target_score: "2",
        duration_minutes: 30,
        exam_scope: "第一章",
        rows: [{ type_name: "简答题", question_count: 1 }],
      },
    },
  }));
  await page.route("**/api/courses/course-1/focus/latest", (route) => route.fulfill({
    json: { id: "focus-1", version: 1, status: "confirmed", material_version_ids: ["material-1"], gaps: [] },
  }));
  await page.route("**/api/courses/course-1/materials", (route) => route.fulfill({
    json: [{
      id: "material-1",
      is_current: true,
      status: "completed",
      original_name: "lecture.pdf",
      coverage: { total_units: 1, parsed_units: 1, needs_confirmation_units: 0, failed_units: 0, percent: 100 },
    }],
  }));
  await page.route("**/api/courses/course-1/exams/latest", (route) => route.fulfill({ json: null }));
  await page.route("**/api/courses/course-1/exams", (route) => {
    if (route.request().method() === "POST") {
      return route.fulfill({
        status: 202,
        json: { id: "job-1", status: "queued", completed_questions: 0, total_questions: 1, gaps: [], exam_id: null },
      });
    }
    return route.fallback();
  });
  await page.route("**/api/courses/course-1/exam-jobs/job-1", (route) => route.fulfill({
    json: { id: "job-1", status: "completed", completed_questions: 1, total_questions: 1, gaps: [], exam_id: "exam-1" },
  }));
  await page.route("**/api/courses/course-1/exams/exam-1", (route) => route.fulfill({
    json: {
      id: "exam-1",
      status: "published",
      simulation: true,
      total_score: "2",
      question_count: 1,
      questions: [{
        id: "question-1",
        number: 1,
        type_name: "简答题",
        control,
        scoring_mode: "rubric",
        text: "请解释线性代数概念，并写下相关公式。",
        points: "2",
        difficulty: "基础",
        options: [],
        evidence: [],
      }],
    },
  }));
  await page.route("**/api/courses/course-1/exams/exam-1/attempts", (route) => route.fulfill({
    status: 201,
    json: { id: "attempt-1" },
  }));
  await page.route("**/api/courses/course-1/attempts/active", (route) => route.fulfill({ json: null }));
  await page.route("**/api/attempts/attempt-1", (route) => route.fulfill({
    json: {
      id: "attempt-1",
      status: submitted ? "submitted" : "in_progress",
      deadline_at: deadlineAt,
      server_time: serverTime,
      timed_out: serverTimedOut,
      answers: savedAnswer === null ? [] : [{ question_id: "question-1", answer: savedAnswer, version: 1 }],
      questions: [{
        id: "question-1",
        number: 1,
        type_name: "简答题",
        control,
        text: "请解释线性代数概念，并写下相关公式。",
        points: "2",
        options: [],
      }],
    },
  }));
  await page.route("**/api/attempts/attempt-1/answers", async (route) => {
    savedAnswer = (route.request().postDataJSON() as { answer: string }).answer;
    await route.fulfill({ json: { version: 1, answer: savedAnswer } });
  });
  await page.route("**/api/attempts/attempt-1/submit", (route) => {
    submitted = true;
    serverTimedOut = Boolean(options.timerSeconds);
    return route.fulfill({ json: { id: "result-1", timed_out: serverTimedOut, answered_count: 1, total_questions: 1 } });
  });
  await page.route("**/api/attempts/attempt-1/result", (route) => route.fulfill({
    json: { total_awarded: "1", total_max: "2", scores: [], review_items: [] },
  }));

  await page.goto("/");
  await page.getByRole("button", { name: "打开材料" }).click();
  await page.getByRole("navigation", { name: "课程工作区" }).getByRole("button", { name: "生成模拟卷" }).click();
  await page.getByRole("button", { name: "生成模拟卷", exact: true }).last().click();
  await page.getByRole("button", { name: "开始作答" }).click();
  await page.getByLabel("作答内容").waitFor({ state: "visible" });

  return {
    markTimedOut() {
      submitted = true;
      serverTimedOut = true;
    },
    getSavedAnswer() {
      return savedAnswer;
    },
    getDeadlineAt() {
      return deadlineAt;
    },
    advanceServerClock(seconds: number) {
      serverTime += seconds;
    },
  };
}

export async function openCourseExamAfterReload(page: Page) {
  await page.reload();
  await page.getByRole("button", { name: "打开材料" }).click();
  await page.getByRole("navigation", { name: "课程工作区" }).getByRole("button", { name: "生成模拟卷" }).click();
  await page.getByLabel("作答内容").waitFor({ state: "visible" });
}
