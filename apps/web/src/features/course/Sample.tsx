"use client";
import { useState } from "react";
import { ArrowRight, ArrowUpRight, BookMarked, Check, Layers3, Plus, Sparkles } from "lucide-react";

const questions = [
  { subject: "数据结构", stem: "哪种数据结构遵循先进先出原则？", choices: ["栈", "队列", "二叉树", "堆"], key: 1, note: "队列从队尾入队，从队首出队。", source: "数据结构 · 栈与队列" },
  { subject: "算法设计", stem: "有序数组中，二分查找的最坏时间复杂度是？", choices: ["O(n)", "O(1)", "O(log n)", "O(n²)"], key: 2, note: "每次比较后，待查区间至少缩小一半。", source: "算法设计 · 查找" },
  { subject: "线性代数", stem: "下列哪项是矩阵乘法普遍满足的性质？", choices: ["结合律", "交换律", "消去律", "幂等性"], key: 0, note: "维度相容时，(AB)C = A(BC)。", source: "线性代数 · 矩阵运算" },
];

export function Sample() {
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState<number>();
  const [source, setSource] = useState(false);
  const q = questions[index];
  return <header className="welcome">
    <div className="intro">
      <div className="intro-label"><Sparkles size={17}/> AI 期末复习工作台</div>
      <h1>把课件变成<br/>你的模拟卷<span>。</span></h1>
      <p>导入课件，圈定考试范围，按题型和分值组卷。<br/>交卷后逐题复盘，随时回看原文。</p>
      <div className="intro-actions">
        <button className="start" onClick={() => document.getElementById("course-name")?.focus()}><Plus size={20}/>新建课程</button>
        <a href="#courses">我的课程 <ArrowUpRight size={17}/></a>
      </div>
    </div>
    <section className="sample lens" aria-label="试做示例题">
      <div className="sample-top"><span><Layers3 size={17}/>随手练</span><small>示例 · {q.subject}</small>
        <b>0{index+1} <em>/ 03</em></b>
      </div>
      <div key={index} className="sample-body">
        <h2>{q.stem}</h2>
        <div className="choices">{q.choices.map((choice,i) => (
          <button key={choice} aria-pressed={answer===i}
            data-verdict={answer===undefined ? "" : i===q.key ? "yes" : answer===i ? "no" : ""}
            onClick={() => { setAnswer(i); setSource(false); }}>
            <b>{String.fromCharCode(65+i)}</b>{choice}
            {answer!==undefined && i===q.key && <Check size={16}/>}
          </button>
        ))}</div>
      </div>
      <div className="sample-bottom">
        <button onClick={() => setSource(!source)} aria-expanded={source}><BookMarked size={16}/> {source ? "收起依据" : "查看依据"}</button>
        <button onClick={() => { setIndex((index+1)%questions.length); setAnswer(undefined); setSource(false); }}>下一题 <ArrowRight size={17}/></button>
      </div>
      {(source || answer !== undefined) && <div className="explain" aria-live="polite">
        {source ? q.source : answer===q.key ? "答对了" : "再想想"} · {q.note}
      </div>}
    </section>
  </header>;
}
