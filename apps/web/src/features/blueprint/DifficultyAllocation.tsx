"use client";

const labels = ["基础", "常规", "综合"] as const;

export function allocateDifficultyCounts(
  questionCount: number,
  percentages: number[],
): [number, number, number] | null {
  if (!Number.isInteger(questionCount) || questionCount < 0) return null;
  if (
    percentages.length !== 3 ||
    percentages.some((value) => !Number.isInteger(value) || value < 0 || value > 100) ||
    percentages.reduce((sum, value) => sum + value, 0) !== 100
  ) {
    return null;
  }

  const products = percentages.map((percentage) => questionCount * percentage);
  const counts = products.map((product) => Math.floor(product / 100));
  const remainders = products.map((product) => product % 100);
  const remaining = questionCount - counts.reduce((sum, count) => sum + count, 0);
  const order = [0, 1, 2].sort(
    (left, right) => remainders[right] - remainders[left] || left - right,
  );
  for (const index of order.slice(0, remaining)) counts[index] += 1;
  return counts as [number, number, number];
}

export function DifficultyAllocation({
  questionCount,
  percentages,
  onChange,
  label = "本题型难度分配",
}: {
  questionCount: number;
  percentages: number[];
  onChange: (index: number, value: number) => void;
  label?: string;
}) {
  const counts = allocateDifficultyCounts(questionCount, percentages);

  return (
    <fieldset>
      <legend>{label}</legend>
      <div>
        {labels.map((difficulty, index) => (
          <label key={difficulty}>
            {difficulty}占比（%）
            <input
              aria-label={`${label}${difficulty}难度占比`}
              type="number"
              min={0}
              max={100}
              step={1}
              value={percentages[index] ?? 0}
              onChange={(event) => onChange(index, Number(event.target.value))}
            />
            <span>{counts ? `${counts[index]} 题` : "待校验"}</span>
          </label>
        ))}
      </div>
      {!counts && <p role="alert">难度比例须为 0 到 100 的整数，合计 100%。</p>}
    </fieldset>
  );
}
