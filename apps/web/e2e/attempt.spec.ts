import { expect, test } from "@playwright/test";

import { mockAuthenticatedSession } from "../tests/e2e/support";

test("A08/A09/A10/A13/A14 works through mobile answers, self-check, reporting, and submit", async ({ page }) => {
  let selfChecks: boolean[] | null = null;
  let excluded = false;
  let submitted = false;
  await page.setViewportSize({ width: 375, height: 667 });
  await mockAuthenticatedSession(page);
  await page.route("**/api/courses", (route) => route.fulfill({ json: [{ id: "course-1", name: "通识课", created_at: 1 }] }));
  await page.route("**/api/courses/course-1/blueprints/latest", (route) => route.fulfill({ json: {
    id: "blueprint-1", version: 1, status: "validated", payload: { target_score: "2", duration_minutes: 30, exam_scope: "第一章", rows: [{ type_name: "简答题", question_count: 1 }] },
  } }));
  await page.route("**/api/courses/course-1/focus/latest", (route) => route.fulfill({ json: {
    id: "focus-1", version: 1, status: "confirmed", material_version_ids: ["material-1"], gaps: [],
  } }));
  await page.route("**/api/courses/course-1/materials", (route) => route.fulfill({ json: [{ id: "material-1", is_current: true, status: "completed", original_name: "lecture.pdf", coverage: { total_units: 1, parsed_units: 1, needs_confirmation_units: 0, failed_units: 0, percent: 100 } }] }));
  await page.route("**/api/courses/course-1/exams/latest", (route) => route.fulfill({ json: null }));
  await page.route("**/api/courses/course-1/exams", (route) => route.fulfill({ status: 202, json: {
    id: "job-1", status: "queued", completed_questions: 0, total_questions: 1, gaps: [], exam_id: null,
  } }));
  await page.route("**/api/courses/course-1/exam-jobs/job-1", (route) => route.fulfill({ json: {
    id: "job-1", status: "completed", completed_questions: 1, total_questions: 1, gaps: [], exam_id: "exam-1",
  } }));
  await page.route("**/api/courses/course-1/exams/exam-1", (route) => route.fulfill({ json: {
    id: "exam-1", status: "published", simulation: true, total_score: "2", question_count: 1,
    questions: [{ id: "question-1", number: 1, type_name: "简答题", control: "long_text", scoring_mode: "rubric", text: "解释概念", points: "2", difficulty: "基础", options: [], evidence: [] }],
  } }));
  await page.route("**/api/courses/course-1/exams/exam-1/attempts", (route) => route.fulfill({ status: 201, json: { id: "attempt-1" } }));
  await page.route("**/api/attempts/attempt-1", (route) => route.fulfill({ json: {
    id: "attempt-1", status: submitted ? "submitted" : "in_progress", started_at: 100, deadline_at: 1000, server_time: 100, timed_out: false, answers: [],
    questions: [{ id: "question-1", number: 1, type_name: "简答题", control: "long_text", text: "解释概念", points: "2", options: [] }],
  } }));
  await page.route("**/api/attempts/attempt-1/answers", async (route) => {
    await route.fulfill({ json: { version: 1, answer: (route.request().postDataJSON() as { answer: string }).answer } });
  });
  await page.route("**/api/attempts/attempt-1/submit", (route) => {
    submitted = true;
    return route.fulfill({ json: {
      id: "result-1", timed_out: false, answered_count: 1, total_questions: 1, answers: [], submitted_at: 101,
    } });
  });
  await page.route("**/api/attempts/attempt-1/result", (route) => route.fulfill({ json: {
    total_awarded: excluded ? "0" : "2", total_max: excluded ? "0" : "2", scores: [{ question_id: "question-1", number: 1, type_name: "简答题", points_awarded: excluded ? "0" : "0", max_points: excluded ? "0" : "2", status: excluded ? "excluded" : "needs_review", feedback: "参考评分暂不可用", excluded, rubric: [{ name: "定义", points: "1" }, { name: "公理", points: "1" }], self_checks: selfChecks, self_awarded_points: selfChecks ? String(selfChecks.filter(Boolean).length) : null }], review_items: selfChecks?.some((item) => !item) ? [{ id: "review-1", question_id: "question-1", review_reason: "self_check" }] : [],
  } }));
  await page.route("**/api/attempts/attempt-1/self-check", async (route) => {
    selfChecks = (route.request().postDataJSON() as { checks: boolean[] }).checks;
    await route.fulfill({ json: { question_id: "question-1", self_checks: selfChecks, self_awarded_points: "1", max_points: "2", needs_review: true } });
  });
  await page.route("**/api/attempts/attempt-1/questions/question-1/report", async (route) => {
    excluded = (route.request().postDataJSON() as { exclude_from_attempt_score: boolean }).exclude_from_attempt_score;
    await route.fulfill({ status: 201, json: { id: "report-1", question_id: "question-1", reason: "题目答案有问题", exclude_from_attempt_score: excluded, status: "active" } });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "打开材料" }).click();
  await page.getByRole("navigation", { name: "课程工作区" }).getByRole("button", { name: "生成模拟卷" }).click();
  await page.getByRole("button", { name: "生成模拟卷", exact: true }).last().click();
  await page.getByRole("button", { name: "开始作答" }).click();
  const answer = await page.getByLabel("作答内容");
  await answer.fill("一段较长的答案，手机端也能继续编辑。");
  await expect(page.getByText("已同步")).toBeVisible();
  await page.getByRole("button", { name: "提交试卷" }).click();
  await expect(page.getByText("已交卷，已收到 1/1 题答案。")).toBeVisible();
  await page.getByLabel("定义 · 1 分").check();
  await page.getByRole("button", { name: "保存自评" }).click();
  await expect(page.getByText("自评分：1/2")).toBeVisible();
  await expect(page.getByText(/自勾复习/)).toBeVisible();
  await page.getByRole("button", { name: "题目或答案有问题" }).click();
  await page.getByLabel("问题说明").fill("题目答案需要老师核对");
  await page.getByLabel("从本次参考分排除").check();
  await page.getByRole("button", { name: "提交问题" }).click();
  await expect(page.getByText(/已排除/)).toBeVisible();
});
