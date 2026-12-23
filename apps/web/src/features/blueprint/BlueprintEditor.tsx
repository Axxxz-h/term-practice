"use client";

import { useEffect, useMemo, useState } from "react";
import type { Course } from "../course/CourseList";
import { allocateDifficultyCounts, DifficultyAllocation } from "./DifficultyAllocation";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const controls = [
  ["single_choice", "单选"],
  ["multi_select", "多选"],
  ["true_false", "判断"],
  ["short_text", "短文本"],
  ["long_text", "长文本"],
  ["numeric_text", "数值文本"],
] as const;

interface RubricCriterion {
  name: string;
  points: string;
}

interface BlueprintRow {
  id: string;
  type_name: string;
  control: string;
  scoring_mode: string;
  question_count: number;
  points_per_question: string;
  difficulty_percentages: number[];
  is_custom: boolean;
  question_requirement: string;
  sample_format: string;
  rubric_criteria: RubricCriterion[];
  numeric_unit: string;
  numeric_tolerance: string;
}

interface BlueprintPayload {
  target_score: string;
  duration_minutes: number;
  rows: Array<Omit<BlueprintRow, "id">>;
  exam_scope: string;
  timer_enabled: boolean;
}

interface ValidationSnapshot {
  valid: boolean;
  calculated_total: string;
  target_score: string;
  difference: string;
  errors: Array<{ field: string; message: string; row_index: number | null }>;
}

interface BlueprintSnapshot {
  version: number;
  status: "draft" | "validated";
  payload: BlueprintPayload;
  validation: ValidationSnapshot;
}

const defaultRows: BlueprintRow[] = [
  {
    id: "sample-1",
    type_name: "单项选择",
    control: "single_choice",
    scoring_mode: "automatic",
    question_count: 10,
    points_per_question: "2",
    difficulty_percentages: [60, 30, 10],
    is_custom: false,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [],
    numeric_unit: "",
    numeric_tolerance: "",
  },
  {
    id: "sample-2",
    type_name: "多项选择",
    control: "multi_select",
    scoring_mode: "automatic",
    question_count: 5,
    points_per_question: "4",
    difficulty_percentages: [60, 30, 10],
    is_custom: false,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [],
    numeric_unit: "",
    numeric_tolerance: "",
  },
  {
    id: "sample-3",
    type_name: "判断",
    control: "true_false",
    scoring_mode: "automatic",
    question_count: 10,
    points_per_question: "1",
    difficulty_percentages: [60, 30, 10],
    is_custom: false,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [],
    numeric_unit: "",
    numeric_tolerance: "",
  },
  {
    id: "sample-4",
    type_name: "简答",
    control: "long_text",
    scoring_mode: "rubric",
    question_count: 4,
    points_per_question: "5",
    difficulty_percentages: [60, 30, 10],
    is_custom: false,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [{ name: "核心采点", points: "5" }],
    numeric_unit: "",
    numeric_tolerance: "",
  },
  {
    id: "sample-5",
    type_name: "综合分析",
    control: "long_text",
    scoring_mode: "rubric",
    question_count: 2,
    points_per_question: "15",
    difficulty_percentages: [60, 30, 10],
    is_custom: false,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [
      { name: "结论", points: "5" },
      { name: "过程", points: "5" },
      { name: "依据", points: "5" },
    ],
    numeric_unit: "",
    numeric_tolerance: "",
  },
];

function newCustomRow(id: string): BlueprintRow {
  return {
    id,
    type_name: "自定义题型",
    control: "short_text",
    scoring_mode: "automatic",
    question_count: 1,
    points_per_question: "1",
    difficulty_percentages: [60, 30, 10],
    is_custom: true,
    question_requirement: "",
    sample_format: "",
    rubric_criteria: [],
    numeric_unit: "",
    numeric_tolerance: "",
  };
}

function normalizePayload(payload: BlueprintPayload): BlueprintRow[] {
  return payload.rows.map((row, index) => ({
    ...row,
    id: `loaded-${index}`,
    points_per_question: String(row.points_per_question),
    numeric_unit: row.numeric_unit ?? "",
    numeric_tolerance: row.numeric_tolerance == null ? "" : String(row.numeric_tolerance),
    rubric_criteria: row.rubric_criteria.map((criterion) => ({
      name: criterion.name,
      points: String(criterion.points),
    })),
  }));
}

function formatScore(score: number): string {
  if (!Number.isFinite(score)) return "0";
  return Number.isInteger(score) ? String(score) : score.toFixed(1).replace(/\.0$/, "");
}

function safeScore(row: BlueprintRow): number {
  const points = Number(row.points_per_question);
  return Number.isFinite(points) ? Math.max(0, row.question_count) * points : 0;
}

export function BlueprintEditor({ course }: { course: Course }) {
  const [examScope, setExamScope] = useState("");
  const [chapters, setChapters] = useState<number[]>([]);
  useEffect(() => {
    setChapters([]);
    if (!examScope.trim()) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const reply = await fetch(apiBase + "/api/scope?scope=" + encodeURIComponent(examScope),
          { signal: controller.signal });
        if (reply.ok) {
          const data = await reply.json();
          if (!controller.signal.aborted) setChapters(data.chapters ?? []);
        }
      } catch { /* Range preview is optional while offline. */ }
    }, 260);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [examScope]);
  const [rows, setRows] = useState<BlueprintRow[]>(defaultRows);
  const [targetScore, setTargetScore] = useState("100");
  const [durationMinutes, setDurationMinutes] = useState(90);
  const [timerEnabled, setTimerEnabled] = useState(false);
  const [version, setVersion] = useState<number | null>(null);
  const [savedStatus, setSavedStatus] = useState<"draft" | "validated" | null>(null);
  const [validation, setValidation] = useState<ValidationSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  const totalScore = useMemo(() => rows.reduce((sum, row) => sum + safeScore(row), 0), [rows]);
  const parsedTargetScore = Number(targetScore);
  const scoreDifference = Number.isFinite(parsedTargetScore) ? parsedTargetScore - totalScore : 0;
  const paperDifficulty = useMemo(() => {
    const total = [0, 0, 0];
    for (const row of rows) {
      const allocation = allocateDifficultyCounts(row.question_count, row.difficulty_percentages);
      if (allocation) allocation.forEach((count, index) => (total[index] += count));
    }
    return total;
  }, [rows]);
  const totalQuestions = paperDifficulty.reduce((sum, count) => sum + count, 0);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const response = await fetch(`${apiBase}/api/courses/${course.id}/blueprints/latest`, {
          credentials: "include",
          cache: "no-store",
        });
        if (!response.ok) {
          if (active) setMessage("无法读取考试蓝图，请稍后重试。");
          return;
        }
        const snapshot = (await response.json()) as BlueprintSnapshot | null;
        if (!active || !snapshot) return;
        setRows(normalizePayload(snapshot.payload));
        setTargetScore(snapshot.payload.target_score);
        setDurationMinutes(snapshot.payload.duration_minutes);
        setExamScope(snapshot.payload.exam_scope);
        setTimerEnabled(snapshot.payload.timer_enabled);
        setVersion(snapshot.version);
        setSavedStatus(snapshot.status);
        setValidation(snapshot.validation);
      } catch {
        if (active) setMessage("考试蓝图暂时无法加载，请检查网络。");
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [course.id]);

  function changed() {
    setValidation(null);
    setSavedStatus(null);
    setMessage("");
  }

  function updateRow(index: number, update: Partial<BlueprintRow>) {
    changed();
    setRows((current) => current.map((row, rowIndex) => (rowIndex === index ? { ...row, ...update } : row)));
  }

  function changeControl(index: number, control: string) {
    const row = rows[index];
    const objective = ["single_choice", "multi_select", "true_false"].includes(control);
    const scoringMode = objective ? "automatic" : control === "long_text" ? "rubric" : row.scoring_mode;
    const rubricCriteria =
      scoringMode === "rubric" && row.rubric_criteria.length === 0
        ? [{ name: "核心采点", points: row.points_per_question }]
        : row.rubric_criteria;
    updateRow(index, { control, scoring_mode: scoringMode, rubric_criteria: rubricCriteria });
  }

  async function saveBlueprint() {
    setSaving(true);
    setMessage("");
    const payload: BlueprintPayload = {
      target_score: targetScore,
      duration_minutes: durationMinutes,
      rows: rows.map(({ id: _id, ...row }) => row),
      exam_scope: examScope,
      timer_enabled: timerEnabled,
    };
    try {
      const response = await fetch(`${apiBase}/api/courses/${course.id}/blueprints`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as { detail?: string };
        setMessage(body.detail ?? "保存失败，请检查网络后重试。");
        return;
      }
      const snapshot = (await response.json()) as BlueprintSnapshot;
      setVersion(snapshot.version);
      setSavedStatus(snapshot.status);
      setValidation(snapshot.validation);
      setMessage(
        snapshot.status === "validated"
          ? `已保存第 ${snapshot.version} 版有效蓝图。`
          : `已保存第 ${snapshot.version} 版草稿；校验未通过，暂不能用于组卷。`,
      );
    } catch {
      setMessage("保存失败，请检查网络后重试。");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="blueprint-heading" className="blueprint">
      <header className="tab-head">
        <div>
          <p className="section-kicker">STEP 02 · EXAM BLUEPRINT</p>
          <h3 id="blueprint-heading"><span className="course-prefix">{course.name} · </span>考试蓝图</h3>
        </div>
        <p className="tab-lead">配置题型、题数和分值。系统会核对总分，并按每行设置分配难度题数。</p>
      </header>
      {loading ? (
        <p role="status">正在加载考试蓝图…</p>
      ) : (
        <>
          <fieldset className="form-card whole-settings">
            <legend>整卷设置</legend>
            <label>
              目标总分
              <input
                aria-label="目标总分"
                type="number"
                min={0.5}
                step={0.5}
                value={targetScore}
                onChange={(event) => {
                  changed();
                  setTargetScore(event.target.value);
                }}
              />
            </label>
            <label>
              考试时长（分钟）
              <input
                aria-label="考试时长（分钟）"
                type="number"
                min={1}
                step={1}
                value={durationMinutes}
                onChange={(event) => {
                  changed();
                  setDurationMinutes(Number(event.target.value));
                }}
              />
            </label>
            <label>
              考试范围（可选）
              <textarea
                aria-label="考试范围" placeholder="例如，第1至第4章、 第6章"
                value={examScope}
                onChange={(event) => {
                  changed();
                  setExamScope(event.target.value);
                }}
              />
            </label>
            {chapters.length > 0 && <p role="status">识别到的章节 · {chapters.join("、")}</p>}
            <p>考试范围只用于筛选和排序，不作为重点、题目或答案的内容来源；材料未覆盖时需补充材料。</p>
            <label>
              <input
                type="checkbox"
                checked={timerEnabled}
                onChange={(event) => {
                  changed();
                  setTimerEnabled(event.target.checked);
                }}
              />
              模拟答题启用计时
            </label>
          </fieldset>

          <div aria-live="polite" className="blueprint-summary">
            <p>当前题目合计：{totalQuestions} 题；按有效难度比例汇总。</p>
            <p>
              题目分值合计：{formatScore(totalScore)} / {targetScore || "0"} 分。
              {Number.isFinite(parsedTargetScore) && scoreDifference !== 0 && (
                <span role="alert"> 差额 {formatScore(scoreDifference)} 分。</span>
              )}
            </p>
            <ul aria-label="整卷实际难度分布">
              {["基础", "常规", "综合"].map((label, index) => (
                <li key={label}>
                  {label}：{paperDifficulty[index]} 题（
                  {totalQuestions ? ((paperDifficulty[index] * 100) / totalQuestions).toFixed(2) : "0.00"}%）
                </li>
              ))}
            </ul>
          </div>

          <div>
            {rows.map((row, index) => {
              const rowScore = safeScore(row);
              const rowDifficulty = allocateDifficultyCounts(row.question_count, row.difficulty_percentages);
              return (
                <fieldset key={row.id} aria-label={`题型 ${index + 1}`} className="form-card blueprint-row">
                  <legend>题型 {index + 1}</legend>
                  <label>
                    题型名称
                    <input
                      aria-label={`题型名称 ${index + 1}`}
                      value={row.type_name}
                      onChange={(event) => updateRow(index, { type_name: event.target.value })}
                    />
                  </label>
                  <label>
                    作答控件
                    <select
                      aria-label={`作答控件 ${index + 1}`}
                      value={row.control}
                      onChange={(event) => changeControl(index, event.target.value)}
                    >
                      {controls.map(([value, label]) => (
                        <option key={value} value={value}>{label}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    评分方式
                    <select
                      aria-label={`评分方式 ${index + 1}`}
                      value={row.scoring_mode}
                      onChange={(event) => {
                        const mode = event.target.value;
                        const rubricCriteria =
                          mode === "rubric" && row.rubric_criteria.length === 0
                            ? [{ name: "核心采点", points: row.points_per_question }]
                            : row.rubric_criteria;
                        updateRow(index, { scoring_mode: mode, rubric_criteria: rubricCriteria });
                      }}
                    >
                      <option value="automatic">自动判分</option>
                      <option value="rubric">评分量表</option>
                    </select>
                  </label>
                  <label>
                    题数
                    <input
                      aria-label={`题数 ${index + 1}`}
                      type="number"
                      min={1}
                      step={1}
                      value={row.question_count}
                      onChange={(event) => updateRow(index, { question_count: Number(event.target.value) })}
                    />
                  </label>
                  <label>
                    单题分值
                    <input
                      aria-label={`单题分值 ${index + 1}`}
                      type="number"
                      min={0}
                      step={0.5}
                      value={row.points_per_question}
                      onChange={(event) => updateRow(index, { points_per_question: event.target.value })}
                    />
                  </label>
                  <p>
                    本题型总分：{formatScore(rowScore)} 分；分值占比：
                    {totalScore ? ((rowScore * 100) / totalScore).toFixed(2) : "0.00"}%
                  </p>
                  <DifficultyAllocation
                    questionCount={row.question_count}
                    percentages={row.difficulty_percentages}
                    label={`题型 ${index + 1} 难度分配`}
                    onChange={(difficultyIndex, value) => {
                      const percentages = [...row.difficulty_percentages];
                      percentages[difficultyIndex] = value;
                      updateRow(index, { difficulty_percentages: percentages });
                    }}
                  />
                  <p>
                    本行分配：{rowDifficulty ? rowDifficulty.join(" / ") : "比例未通过校验"} 题（基础 / 常规 / 综合）
                  </p>
                  <label>
                    自定义题型
                    <input
                      aria-label={`自定义题型 ${index + 1}`}
                      type="checkbox"
                      checked={row.is_custom}
                      onChange={(event) => updateRow(index, { is_custom: event.target.checked })}
                    />
                  </label>
                  {row.is_custom && (
                    <label>
                      题面要求
                      <textarea
                        aria-label={`题面要求 ${index + 1}`}
                        value={row.question_requirement}
                        onChange={(event) => updateRow(index, { question_requirement: event.target.value })}
                      />
                    </label>
                  )}
                  <label>
                    题型示例（可选）
                    <textarea
                      aria-label={`题型示例 ${index + 1}`}
                      value={row.sample_format}
                      onChange={(event) => updateRow(index, { sample_format: event.target.value })}
                    />
                  </label>
                  {row.scoring_mode === "rubric" && (
                    <fieldset>
                      <legend>每题评分量表</legend>
                      {row.rubric_criteria.map((criterion, criterionIndex) => (
                        <div key={`${row.id}-criterion-${criterionIndex}`}>
                          <label>
                            采分点名称
                            <input
                              aria-label={`采分点名称 ${index + 1}-${criterionIndex + 1}`}
                              value={criterion.name}
                              onChange={(event) => {
                                const rubricCriteria = row.rubric_criteria.map((item, itemIndex) =>
                                  itemIndex === criterionIndex ? { ...item, name: event.target.value } : item,
                                );
                                updateRow(index, { rubric_criteria: rubricCriteria });
                              }}
                            />
                          </label>
                          <label>
                            采分点分值
                            <input
                              aria-label={`采分点分值 ${index + 1}-${criterionIndex + 1}`}
                              type="number"
                              min={0}
                              step={0.5}
                              value={criterion.points}
                              onChange={(event) => {
                                const rubricCriteria = row.rubric_criteria.map((item, itemIndex) =>
                                  itemIndex === criterionIndex ? { ...item, points: event.target.value } : item,
                                );
                                updateRow(index, { rubric_criteria: rubricCriteria });
                              }}
                            />
                          </label>
                          <button
                            type="button"
                            className="btn-danger-ghost btn-sm"
                            onClick={() =>
                              updateRow(index, {
                                rubric_criteria: row.rubric_criteria.filter((_, itemIndex) => itemIndex !== criterionIndex),
                              })
                            }
                          >
                            删除采分点
                          </button>
                        </div>
                      ))}
                      <button
                        type="button"
                        className="btn-ghost btn-sm"
                        onClick={() =>
                          updateRow(index, {
                            rubric_criteria: [...row.rubric_criteria, { name: "新采分点", points: "0.5" }],
                          })
                        }
                      >
                        添加采分点
                      </button>
                    </fieldset>
                  )}
                  {row.control === "numeric_text" && row.scoring_mode === "automatic" && (
                    <>
                      <label>
                        数值单位
                        <input
                          aria-label={`数值单位 ${index + 1}`}
                          value={row.numeric_unit}
                          onChange={(event) => updateRow(index, { numeric_unit: event.target.value })}
                        />
                      </label>
                      <label>
                        判分容差
                        <input
                          aria-label={`判分容差 ${index + 1}`}
                          type="number"
                          min={0}
                          step="any"
                          value={row.numeric_tolerance}
                          onChange={(event) => updateRow(index, { numeric_tolerance: event.target.value })}
                        />
                      </label>
                    </>
                  )}
                  <button type="button" className="btn-danger-ghost btn-sm" onClick={() => { changed(); setRows((current) => current.filter((_, i) => i !== index)); }}>
                    删除题型
                  </button>
                </fieldset>
              );
            })}
          </div>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => {
              changed();
              setRows((current) => [...current, newCustomRow(`custom-${Date.now()}`)]);
            }}
            disabled={rows.length >= 10}
          >
            添加题型
          </button>
          {rows.length >= 10 && <p>每卷最多 10 个题型分组。</p>}
          {rows.length === 0 && <p role="alert">至少保留一种题型。</p>}
          {validation && (
            <div aria-label="最近一次校验结果" className="blueprint-validation">
              <p>{savedStatus === "validated" ? "最近保存版本已通过校验。" : "最近保存版本是草稿，请修正以下问题。"}</p>
              {validation.errors.length > 0 && (
                <ul>
                  {validation.errors.map((issue, index) => <li key={`${issue.field}-${index}`}>{issue.message}</li>)}
                </ul>
              )}
            </div>
          )}
          <div className="blueprint-footer">
            {version !== null && <p>最近保存版本：第 {version} 版（{savedStatus === "validated" ? "已通过校验" : "待修正"}）</p>}
            {message && <p role="status">{message}</p>}
            <button type="button" className="btn-primary" onClick={() => void saveBlueprint()} disabled={saving}>
              {saving ? "正在保存…" : "保存蓝图版本"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
