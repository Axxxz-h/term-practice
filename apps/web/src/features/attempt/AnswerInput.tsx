"use client";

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
  if (control === "single_choice") {
    return <fieldset disabled={disabled} aria-label="单选答案">
      {options.map((option) => <label key={option}>
        <input type="radio" name="single-choice" checked={value === option} onChange={() => onChange(option)} /> {option}
      </label>)}
    </fieldset>;
  }
  if (control === "multi_select") {
    const selected = Array.isArray(value) ? value : [];
    return <fieldset disabled={disabled} aria-label="多选答案">
      {options.map((option) => <label key={option}>
        <input type="checkbox" checked={selected.includes(option)} onChange={(event) => onChange(event.target.checked ? [...selected, option] : selected.filter((item) => item !== option))} /> {option}
      </label>)}
    </fieldset>;
  }
  if (control === "true_false") {
    return <fieldset disabled={disabled} aria-label="判断答案">
      {[true, false].map((option) => <label key={String(option)}>
        <input type="radio" name="true-false" checked={value === option} onChange={() => onChange(option)} /> {option ? "正确" : "错误"}
      </label>)}
    </fieldset>;
  }
  const text = typeof value === "string" ? value : "";
  const maxLength = control === "long_text" ? 8000 : 2000;
  const length = Array.from(text).length;
  return <div>
    <textarea
      aria-label="作答内容"
      value={text}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      rows={control === "long_text" ? 8 : 3}
    />
    <small role={length > maxLength ? "alert" : undefined}>
      {length}/{maxLength} 字{length > maxLength ? "，超出上限，无法同步" : ""}
    </small>
  </div>;
}
