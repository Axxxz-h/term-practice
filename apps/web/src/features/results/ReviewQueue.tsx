"use client";

export function ReviewQueue({
  items,
  questionNumbers = {},
}: {
  items: Array<{ id: string; question_id: string; review_reason: string }>;
  questionNumbers?: Record<string, number>;
}) {
  if (items.length === 0) return <p className="review-empty">当前没有复习清单。</p>;
  return (
    <section aria-labelledby="review-queue-heading" className="review-queue">
      <h4 id="review-queue-heading">待复习清单</h4>
      <ul>
        {items.map((item) => {
          const number = questionNumbers[item.question_id];
          return (
            <li key={item.id}>
              {number ? `第 ${number} 题` : "题目"} · {label(item.review_reason)}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function label(reason: string) {
  return reason === "objective_wrong" ? "答案错误" : reason === "self_check" ? "自勾复习" : "手动标记";
}
