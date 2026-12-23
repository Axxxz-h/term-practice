"use client";

import { Formula } from "../ui/Formula";

import { useCallback, useEffect, useMemo, useState } from "react";
import { QuestionReportButton } from "./QuestionReportButton";
import { ReviewQueue } from "./ReviewQueue";
import { RubricSelfCheck } from "./RubricSelfCheck";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const OPTION_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";

type EvidenceItem = {
  id?: string;
  text?: string;
  unit_key?: string;
  material_id?: string;
  material_name?: string;
  location?: { page?: number | string; slide?: number | string; [key: string]: unknown };
};

type ScoreItem = {
  question_id: string;
  number: number;
  type_name: string;
  points_awarded: string;
  max_points: string;
  status: string;
  feedback: string;
  excluded: boolean;
  rubric: Array<{ name: string; points: string }>;
  self_checks: boolean[] | null;
  self_awarded_points: string | null;
  control?: string;
  text?: string;
  options?: string[];
  reference_answer?: unknown;
  explanation?: string;
  evidence?: EvidenceItem[];
  user_answer?: unknown;
};

type ReviewItem = { id: string; question_id: string; review_reason: string };

type Result = {
  total_awarded: string;
  total_max: string;
  result?: { answered_count?: number; total_questions?: number; timed_out?: boolean };
  scores: ScoreItem[];
  review_items: ReviewItem[];
};

type FilterKey = "all" | "wrong" | "review";
type VerdictTone = "correct" | "partial" | "wrong" | "review" | "excluded";

function getVerdict(score: ScoreItem): { key: string; label: string; tone: VerdictTone } {
  if (score.excluded) return { key: "excluded", label: "已排除", tone: "excluded" };
  if (score.status === "needs_review" && score.self_awarded_points != null) return { key: "self", label: "已自评", tone: "review" };
  if (score.status === "needs_review") return { key: "review", label: "待复核", tone: "review" };
  const earned = Number(score.points_awarded);
  const max = Number(score.max_points);
  if (max > 0 && earned >= max) return { key: "correct", label: "答对", tone: "correct" };
  if (!(earned > 0)) return { key: "wrong", label: "答错", tone: "wrong" };
  return { key: "partial", label: "部分得分", tone: "partial" };
}

function optionLabel(index: number) {
  return OPTION_LABELS[index] ?? String(index + 1);
}

function normalizeChoice(value: unknown) {
  return String(value).replace(/\s+/g, "").trim().toLowerCase();
}

function choiceValues(value: unknown): unknown[] {
  if (value === null || value === undefined || value === "") return [];
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== undefined && item !== "");
  return [value];
}

function isUnanswered(value: unknown) {
  if (value === null || value === undefined) return true;
  if (typeof value === "string") return value.trim().length === 0;
  if (Array.isArray(value)) return value.length === 0;
  return false;
}

function matchesOption(value: unknown, option: string, index: number) {
  const raw = String(value).trim();
  if (raw.toUpperCase() === optionLabel(index)) return true;
  return normalizeChoice(value) === normalizeChoice(option);
}

function sameChoiceSet(reference: unknown, user: unknown, options: string[]) {
  const keys = (value: unknown) =>
    choiceValues(value)
      .map((item) => {
        const index = options.findIndex((option, optionIndex) => matchesOption(item, option, optionIndex));
        return index >= 0 ? `option:${index}` : `raw:${normalizeChoice(item)}`;
      })
      .sort();
  const referenceKeys = keys(reference);
  const userKeys = keys(user);
  if (referenceKeys.length === 0) return false;
  return referenceKeys.length === userKeys.length && referenceKeys.every((key, index) => key === userKeys[index]);
}

function formatChoiceAnswer(value: unknown, options: string[]) {
  const values = choiceValues(value);
  if (values.length === 0) return "未作答";
  return values
    .map((item) => {
      const index = options.findIndex((option, optionIndex) => matchesOption(item, option, optionIndex));
      return index >= 0 ? optionLabel(index) : String(item);
    })
    .join("、");
}

function formatBoolean(value: unknown) {
  if (value === true || value === "true" || value === "正确" || value === "对") return "正确";
  return "错误";
}

function formatOpenAnswer(value: unknown, control = "") {
  if (isUnanswered(value)) return "未作答";
  if (typeof value === "boolean" || control === "true_false") return formatBoolean(value);
  if (Array.isArray(value)) return value.map((item) => String(item)).join("；");
  return String(value);
}

function evidenceLocation(item: EvidenceItem) {
  const page = item.location?.page;
  if (typeof page === "number" || (typeof page === "string" && page.trim())) return `第 ${page} 页`;
  if (item.unit_key?.startsWith("page:")) return `第 ${item.unit_key.slice(5)} 页`;
  const slide = item.location?.slide;
  if (typeof slide === "number" || (typeof slide === "string" && slide.trim())) return `第 ${slide} 页`;
  return item.unit_key?.trim() ?? "";
}

export function ResultSummary({ attemptId }: { attemptId: string }) {
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [filter, setFilter] = useState<FilterKey>("all");
  const load = useCallback(async () => {
    try {
      const response = await fetch(`${apiBase}/api/attempts/${attemptId}/result`, { credentials: "include", cache: "no-store" });
      if (!response.ok) throw new Error("暂时无法加载参考评分。");
      setResult(await response.json() as Result);
      setError("");
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "暂时无法加载参考评分。");
    }
  }, [attemptId]);
  useEffect(() => { void load(); }, [load, refresh]);

  const sortedScores = useMemo(
    () => [...(result?.scores ?? [])].sort((left, right) => (left.number ?? 0) - (right.number ?? 0)),
    [result?.scores],
  );
  const counts = useMemo(() => {
    let correct = 0;
    let wrong = 0;
    let review = 0;
    for (const score of sortedScores) {
      if (score.excluded) continue;
      if (score.status === "needs_review") {
        if (score.self_awarded_points == null) review += 1;
        continue;
      }
      const earned = Number(score.points_awarded);
      const max = Number(score.max_points);
      if (max > 0 && earned >= max) correct += 1;
      else wrong += 1;
    }
    return { correct, wrong, review };
  }, [sortedScores]);
  const visibleScores = useMemo(() => {
    if (filter === "wrong") {
      return sortedScores.filter((score) => {
        if (score.excluded || score.status === "needs_review") return false;
        return Number(score.points_awarded) < Number(score.max_points);
      });
    }
    if (filter === "review") {
      return sortedScores.filter((score) => !score.excluded && score.status === "needs_review" && score.self_awarded_points == null);
    }
    return sortedScores;
  }, [filter, sortedScores]);

  if (!result) return <div className="loading-screen">
    <p role="status" className="loading-pill">{error || "正在整理参考评分与逐题解析…"}</p>
    {error && <button type="button" className="btn-ghost btn-sm" onClick={() => { setError(""); void load(); }}>重试</button>}
  </div>;

  const counted = sortedScores.filter(s => !s.excluded);
  const automatic = counted.filter(s => s.status !== "needs_review");
  const self = counted.filter(s => s.status === "needs_review" && s.self_awarded_points != null);
  const pending = counted.filter(s => s.status === "needs_review" && s.self_awarded_points == null);
  const sum = (items: ScoreItem[], key: "points_awarded" | "max_points" | "self_awarded_points") =>
    Number(items.reduce((n, s) => n + Number(s[key] ?? 0), 0).toFixed(6));
  const earned = Number((sum(automatic, "points_awarded") + sum(self, "self_awarded_points")).toFixed(6));
  const questionNumbers = Object.fromEntries(result.scores.map((score) => [score.question_id, score.number]));
  const filters: Array<{ key: FilterKey; label: string; count: number }> = [
    { key: "all", label: "全部", count: sortedScores.length },
    { key: "wrong", label: "错题", count: counts.wrong },
    { key: "review", label: "待复核", count: counts.review },
  ];

  return <section aria-labelledby="result-summary-heading">
    <div className="result-hero">
      <div className="result-hero-score">
        <p className="section-kicker">ANSWER REVIEW</p>
        <h4 id="result-summary-heading">参考评分与逐题解析</h4>
        {(pending.length || self.length) ? <>
          <p className="score-hero">{pending.length ? "已评" : "综合"} {earned}/{sum([...automatic, ...self], "max_points")} 分</p>
          <p>自动评分 {sum(automatic, "points_awarded")}/{sum(automatic, "max_points")} 分</p>
          {!!self.length && <p>量表自评 {sum(self, "self_awarded_points")}/{sum(self, "max_points")} 分</p>}
          {!!pending.length && <p>待复核 {sum(pending, "max_points")} 分，暂不计入已评总分</p>}
        </> : <p className="score-hero">{result.total_awarded}/{result.total_max} 分</p>}
        {result.result && <>
          <p className="result-hero-meta">
            已作答 {result.result.answered_count ?? 0}/{result.result.total_questions ?? sortedScores.length} 题
            {result.result.timed_out ? " · 到时自动交卷" : ""}
          </p>
        </>}
      </div>
      <dl className="result-stats" aria-label="答题统计">
        <div className="result-stat is-correct"><dt>答对</dt><dd>{counts.correct}</dd></div>
        <div className="result-stat is-wrong"><dt>错题</dt><dd>{counts.wrong}</dd></div>
        <div className="result-stat is-review"><dt>待复核</dt><dd>{counts.review}</dd></div>
      </dl>
    </div>

    {sortedScores.length > 0 && <div className="result-toolbar">
      <div className="result-filters" role="group" aria-label="筛选题目">
        {filters.map((item) => <button
          key={item.key}
          type="button"
          className="result-filter"
          aria-pressed={filter === item.key}
          onClick={() => setFilter(item.key)}
        >
          {item.label}<span>{item.count}</span>
        </button>)}
      </div>
      <p className="result-toolbar-hint">答案、详细解析与原文依据仅在交卷后展示</p>
    </div>}

    {sortedScores.length === 0
      ? <p className="result-empty-state">本次作答暂无题目评分。</p>
      : visibleScores.length === 0
        ? <p className="result-empty-state">当前筛选下没有题目，切回「全部」查看逐题解析。</p>
        : <ol className="result-question-list">
          {visibleScores.map((score) => {
            const verdict = getVerdict(score);
            const options = Array.isArray(score.options) ? score.options : [];
            const hasOptions = options.length > 0;
            const referenceValues = choiceValues(score.reference_answer);
            const userValues = choiceValues(score.user_answer);
            const unanswered = isUnanswered(score.user_answer);
            const choiceCorrect = hasOptions && sameChoiceSet(score.reference_answer, score.user_answer, options);
            const evidenceItems = (score.evidence ?? []).filter((item): item is EvidenceItem =>
              Boolean(item && typeof item.text === "string" && item.text.trim().length > 0),
            );
            const manualQueued = result.review_items.some(
              (item) => item.question_id === score.question_id && item.review_reason === "manual",
            );
            return <li key={score.question_id} className={`result-card is-${verdict.tone}`}>
              <article aria-labelledby={`result-question-${score.question_id}`}>
                <header className="result-card-head">
                  <div className="result-card-title">
                    <span className="result-qnum">第 {score.number} 题</span>
                    <span className="result-type">{score.type_name}</span>
                  </div>
                  <div className="result-card-badges">
                    <span className={`result-verdict is-${verdict.tone}`}>{verdict.label}</span>
                    <span className="result-points">{score.excluded ? "已排除" : score.status === "needs_review" && score.self_awarded_points == null ? `待评 / ${score.max_points} 分` : `${score.self_awarded_points ?? score.points_awarded} / ${score.max_points} 分`}</span>
                  </div>
                </header>

                <h5 id={`result-question-${score.question_id}`} className="result-stem">
                  {score.text?.trim() ? <Formula text={score.text}/> : `第 ${score.number} 题`}
                </h5>

                {hasOptions && <>
                  <ul className="result-options" aria-label="选项与作答对照">
                    {options.map((option, index) => {
                      const isCorrect = referenceValues.some((value) => matchesOption(value, option, index));
                      const isSelected = userValues.some((value) => matchesOption(value, option, index));
                      const selectedWrong = isSelected && !isCorrect;
                      return <li
                        key={`${score.question_id}-option-${index}`}
                        className={`result-option${isCorrect ? " is-correct" : ""}${selectedWrong ? " is-wrong" : ""}${isSelected ? " is-selected" : ""}`}
                      >
                        <span className="result-option-letter">{optionLabel(index)}</span>
                        <span className="result-option-text"><Formula text={option}/></span>
                        <span className="result-option-tags">
                          {isCorrect && <span className="result-option-tag is-correct">正确答案</span>}
                          {isSelected && <span className={`result-option-tag ${isCorrect ? "is-correct" : "is-wrong"}`}>你的作答</span>}
                        </span>
                      </li>;
                    })}
                  </ul>
                  <div className="result-answer-strip" aria-label="参考答案与你的作答">
                    <div className="result-answer-pill is-reference">
                      <span>正确答案</span>
                      <strong>{formatChoiceAnswer(score.reference_answer, options)}</strong>
                    </div>
                    <div className={`result-answer-pill ${unanswered ? "is-empty" : choiceCorrect ? "is-correct" : "is-wrong"}`}>
                      <span>你的作答</span>
                      <strong>{unanswered ? "未作答" : formatChoiceAnswer(score.user_answer, options)}</strong>
                    </div>
                  </div>
                </>}

                {!hasOptions && <div className="result-answer-compare">
                  <div className="result-answer-box is-reference">
                    <span className="result-answer-label">参考答案</span>
                    <p><Formula text={formatOpenAnswer(score.reference_answer, score.control)}/></p>
                  </div>
                  <div className={`result-answer-box ${unanswered ? "is-empty" : verdict.tone === "correct" ? "is-correct" : "is-user"}`}>
                    <span className="result-answer-label">你的作答</span>
                    <p>{formatOpenAnswer(score.user_answer, score.control)}</p>
                  </div>
                </div>}

                <section className="result-explanation" aria-label={`第 ${score.number} 题详细解析`}>
                  <div className="result-block-heading">
                    <span className="result-spark" aria-hidden="true">✦</span>
                    <h6>详细解析</h6>
                  </div>
                  {score.explanation?.trim()
                    ? <p><Formula text={score.explanation}/></p>
                    : <p className="result-empty-copy">本题暂无文字解析，可结合参考答案与原文依据复盘。</p>}
                </section>

                {score.rubric.length > 0 && score.status !== "needs_review" && <section className="result-rubric" aria-label={`第 ${score.number} 题评分说明`}>
                  <div className="result-block-heading">
                    <span className="result-spark is-neutral" aria-hidden="true">◎</span>
                    <h6>评分说明</h6>
                  </div>
                  <ul>
                    {score.rubric.map((criterion, index) => <li key={`${score.question_id}-rubric-${index}`}>
                      <span>{criterion.name}</span>
                      <strong>{criterion.points} 分</strong>
                    </li>)}
                  </ul>
                </section>}

                {score.status === "needs_review" && score.rubric.length > 0 && <RubricSelfCheck
                  attemptId={attemptId}
                  questionId={score.question_id}
                  criteria={score.rubric}
                  initialChecks={score.self_checks}
                  onCreated={() => setRefresh((value) => value + 1)}
                />}

                {score.feedback?.trim() && <div className="result-feedback">
                  <span>评分反馈</span>
                  <p>{score.feedback}</p>
                </div>}

                {score.self_awarded_points !== null && <p className="result-self-score">量表自评：<strong>{score.self_awarded_points}/{score.max_points} 分</strong></p>}

                {evidenceItems.length > 0 && <details className="result-evidence">
                  <summary>
                    <span className="result-evidence-title">原文依据</span>
                    <span className="result-evidence-count">{evidenceItems.length} 条已导入材料原文</span>
                  </summary>
                  <ol className="result-evidence-list">
                    {evidenceItems.map((item, index) => <li key={item.id ?? `${score.question_id}-evidence-${index}`}>
                      <div className="result-evidence-meta">
                        {item.material_name && <span className="result-evidence-file">{item.material_name}</span>}
                        {evidenceLocation(item) && <span className="result-evidence-loc">{evidenceLocation(item)}</span>}
                      </div>
                      <blockquote>{item.text?.trim()}</blockquote>
                    </li>)}
                  </ol>
                </details>}

                <footer className="result-card-actions">
                  <button
                    type="button"
                    className="btn-ghost btn-sm"
                    disabled={manualQueued}
                    onClick={async () => {
                      await fetch(`${apiBase}/api/attempts/${attemptId}/review-items`, {
                        method: "POST",
                        credentials: "include",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ question_id: score.question_id, reason: "manual" }),
                      });
                      setRefresh((value) => value + 1);
                    }}
                  >{manualQueued ? "已在复习清单" : "手动加入复习"}</button>
                  <QuestionReportButton attemptId={attemptId} questionId={score.question_id} onReported={() => setRefresh((value) => value + 1)} />
                </footer>
              </article>
            </li>;
          })}
        </ol>}

    <ReviewQueue items={result.review_items} questionNumbers={questionNumbers} />
  </section>;
}