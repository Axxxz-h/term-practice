"use client";

import { Formula } from "../ui/Formula";

export interface ExamQuestion {
  id: string;
  number: number;
  type_name: string;
  control: string;
  scoring_mode: string;
  text: string;
  points: string;
  difficulty: string;
  options: string[];
  evidence: Array<{
    id: string;
    unit_key: string;
    location: Record<string, string | number>;
    text: string;
  }>;
}

export interface ExamSnapshot {
  id: string;
  status: string;
  simulation: boolean;
  total_score: string;
  question_count: number;
  questions: ExamQuestion[];
}

export function ExamPreview({ exam, onStart }: { exam: ExamSnapshot; onStart?: () => void }) {
  return (
    <section aria-labelledby="exam-preview-heading">
      <h3 id="exam-preview-heading">模拟卷预览</h3>
      <p>
        {exam.question_count} 题 · {exam.total_score} 分 · {exam.simulation ? "模拟题" : "试卷"}
      </p>
      {onStart && <button type="button" className="btn-primary" onClick={onStart}>开始作答</button>}
      <ol aria-label="模拟卷题目">
        {exam.questions.map((question) => (
          <li key={question.id}>
            <article aria-labelledby={`exam-question-${question.id}`}>
              <h4 id={`exam-question-${question.id}`}>
                {question.number}. {question.type_name} · {question.points} 分 · {question.difficulty}
              </h4>
              <p><Formula text={question.text}/></p>
              {question.options.length > 0 && (
                <ul aria-label={`第 ${question.number} 题选项`}>
                  {question.options.map((option, index) => (
                    <li key={`${index}-${option}`}>
                      <span className="option-letter">{String.fromCharCode(65 + index)}.</span> <Formula text={option}/>
                    </li>
                  ))}
                </ul>
              )}
              <details>
                <summary>查看材料出处</summary>
                <ul>
                  {question.evidence.map((source) => (
                    <li key={source.id}>
                      {source.unit_key} · {formatLocation(source.location)}：{source.text}
                    </li>
                  ))}
                </ul>
              </details>
            </article>
          </li>
        ))}
      </ol>
    </section>
  );
}

function formatLocation(location: Record<string, string | number>) {
  const page = location.page;
  return page ? `第 ${page} 页` : Object.values(location).join(" · ") || "原文位置";
}
