"use client";

import { Formula } from "../ui/Formula";

import { useId, useState } from "react";

type Answer = string | string[] | boolean | null;

export function AnswerInput({
  control,
  options,
  value,
  onChange,
  disabled = false,
}: {
  control: string;
  options: string[];
  value: Answer;
  onChange: (value: Answer) => void;
  disabled?: boolean;
}) {
  const [limitNotice, setLimitNotice] = useState(false);
  const groupId = useId();
  if (control === "single_choice") {
    return <fieldset disabled={disabled} aria-label="单选答案" className="answer-options">
      {options.map((option, index) => <label key={`${index}-${option}`} className="option-pill">
        <input type="radio" name={`single-choice-${groupId}`} checked={value === option} onChange={() => onChange(option)} /> <span>{String.fromCharCode(65 + index)}.</span> <Formula text={option}/>
      </label>)}
    </fieldset>;
  }
  if (control === "multi_select") {
    const selected = Array.isArray(value) ? value : [];
    return <fieldset disabled={disabled} aria-label="多选答案" className="answer-options">
      {options.map((option, index) => <label key={`${index}-${option}`} className="option-pill">
        <input type="checkbox" checked={selected.includes(option)} onChange={(event) => onChange(event.target.checked ? [...selected, option] : selected.filter((item) => item !== option))} /> <span>{String.fromCharCode(65 + index)}.</span> <Formula text={option}/>
      </label>)}
    </fieldset>;
  }
  if (control === "true_false") {
    return <fieldset disabled={disabled} aria-label="判断答案" className="answer-options">
      {[true, false].map((option) => <label key={String(option)} className="option-pill">
        <input type="radio" name={`true-false-${groupId}`} checked={value === option} onChange={() => onChange(option)} /> {option ? "正确" : "错误"}
      </label>)}
    </fieldset>;
  }
  const text = typeof value === "string" ? value : "";
  const maxLength = control === "long_text" ? 8000 : 2000;
  const length = Array.from(text).length;
  return <div className="answer-text">
    <textarea
      aria-label="作答内容"
      value={text}
      disabled={disabled}
      onChange={(event) => {
        const next = event.target.value;
        if (Array.from(next).length > maxLength) {
          setLimitNotice(true);
          return;
        }
        setLimitNotice(false);
        onChange(next);
      }}
      rows={control === "long_text" ? 8 : 3}
    />
    <small role={limitNotice ? "status" : undefined} aria-live={limitNotice ? "polite" : undefined}>
      {length}/{maxLength} 字{limitNotice ? "，超出内容未插入。" : ""}
    </small>
  </div>;
}
