"use client";

import { useEffect, useState } from "react";
import { ArrowRight, Check, RefreshCw } from "lucide-react";
import { AnswerInput } from "../attempt/AnswerInput";
import type { AnswerValue } from "../attempt/useAutosave";
import { Formula } from "../ui/Formula";
import type { Course } from "./CourseList";

const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
interface Card {
  id: string; text: string; source?: string; mastered?: boolean;
  sources?: string[]; options?: string[]; control?: string;
  reference_answer?: unknown; explanation?: string;
}
function present(answer: unknown): string {
  if (typeof answer === "boolean") return answer ? "正确" : "错误";
  if (Array.isArray(answer)) return answer.join("、");
  if (answer && typeof answer === "object") return Object.values(answer).join(" ");
  return String(answer ?? "");
}

export function StudyDeck({ course, mode, onMaterials }: {
  course: Course; mode: "review" | "recall"; onMaterials: () => void;
}) {
  const url = base + "/api/courses/" + course.id + "/" + mode;
  const review = mode === "review";
  const [cards, setCards] = useState<Card[]>();
  const [mastered, setMastered] = useState(false);
  const [progress, setProgress] = useState(0);
  const [answer, setAnswer] = useState<AnswerValue>(null);
  const [reveal, setReveal] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    setError("");
    fetch(url, {cache: "no-store"}).then(async response => {
      if (!response.ok) throw Error();
      const result = await response.json();
      if (active) setCards(result);
    }).catch(() => { if (active) setError("读取失败，请检查本机服务。"); });
    return () => { active = false; };
  }, [url, retry]);

  const visible = cards?.filter(card => Boolean(card.mastered) === mastered) ?? [];
  const index = progress % (visible.length || 1);
  const card = visible[index];
  function jump(to: number) { setProgress(to); setAnswer(null); setReveal(false); }
  async function mark() {
    setBusy(true);
    try {
      const response = await fetch(url + "/" + card.id, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mastered: !mastered }),
      });
      if (!response.ok) throw Error();
      setCards(cards?.map(c => c.id === card.id ? {...c, mastered: !mastered} : c));
      jump(index < visible.length - 1 ? index : 0);
    } catch { setError("未能更新掌握状态。"); }
    finally { setBusy(false); }
  }

  return <section className="study-deck">
    <h3>{review ? "错题本" : "快速练习"}</h3>
    <p>{review ? "汇总已交卷的错题和手动标记。重练不改变原始成绩。" : "根据课件回忆被遮住的后半句，翻开卡片核对原文。仅在本机运行。"}</p>
    {review && <div className="deck-controls">{[false,true].map(done =>
      <button key={String(done)} disabled={busy} aria-pressed={done===mastered}
        className={done===mastered ? "btn-primary" : "btn-ghost"} onClick={() => { setMastered(done); jump(0); }}>
        {done ? "已掌握" : "待复习"} · {cards?.filter(c => c.mastered === done).length ?? 0}
      </button>)}</div>}
    {error ? <button className="btn-ghost" onClick={() => setRetry(retry+1)}>{error} 重试</button>
      : !cards ? <p>正在读取…</p> : !card ? <div className="empty-state">
        <p>{review ? (mastered ? "还没有标记为已掌握的题目。" : "目前没有待复习的题目。") : "还没有可练习的课件内容。请先导入材料并核对解析结果。"}</p>
        {!review && <button className="btn-primary" onClick={onMaterials}>打开材料</button>}
      </div> : <article className="deck-card" key={card.id}>
        <small>{index+1} / {visible.length}　{card.source ?? card.sources?.join(" · ")}</small>
        <h4><Formula text={review ? card.text : Array.from(card.text).slice(0, Math.ceil(Array.from(card.text).length/2)).join("") + " …"}/></h4>
        <AnswerInput control={card.control ?? "short_text"} options={card.options ?? []} value={answer} onChange={setAnswer} disabled={reveal}/>
        {reveal && <div className="solution">
          <b>{review ? "参考答案" : "原文"}</b>
          <p><Formula text={review ? present(card.reference_answer) : card.text}/></p>
          {card.explanation && <p><Formula text={card.explanation}/></p>}
        </div>}
        <div className="deck-controls">
          <button className="btn-primary" onClick={() => setReveal(!reveal)}>{reveal ? "收起" : review ? "核对答案" : "查看原文"}</button>
          {review && <button disabled={busy} className="btn-ghost" onClick={mark}><Check size={16}/>{mastered ? "重新复习" : "标为已掌握"}</button>}
          <button className="btn-ghost" disabled={busy} onClick={() => jump(index+1)}>{visible.length > 1 ? <>下一题 <ArrowRight size={16}/></> : <>重练 <RefreshCw size={16}/></>}</button>
        </div>
      </article>}
  </section>;
}
