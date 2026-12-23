"use client";

import { useEffect, useRef, useState } from "react";
import { CircleHelp, SlidersHorizontal, X } from "lucide-react";

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const modes = { fake: "演示模式", unavailable: "仅解析", "openai-compatible": "模型已配置" };

export function ApiStatus() {
  const [mode, setMode] = useState<keyof typeof modes>();
  const [offline, setOffline] = useState<boolean>();
  const [settings, setSettings] = useState(false);
  const [checkResult, setCheckResult] = useState("");
  async function testModel() {
    setCheckResult("正在连接…");
    try {
      const response = await fetch(apiBase + "/api/config/model-check", {method:"POST"});
      if (!response.ok) throw Error();
      setCheckResult((await response.json()).message);
    } catch { setCheckResult("无法连接本机服务，请重试。"); }
  }
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    const check = async () => {
      try {
        const response = await fetch(apiBase + "/api/config/data-processing", { cache: "no-store", signal: controller.signal });
        if (!response.ok) {
          const health = await fetch(apiBase + "/health", { cache: "no-store", signal: controller.signal });
          if (health.ok && (await health.json()).status === "ok") {
            setMode(undefined);
            setOffline(false);
            return;
          }
          throw Error();
        }
        const data = await response.json();
        setMode(data.model_mode);
        setOffline(false);
      } catch { if (!controller.signal.aborted) setOffline(true); }
    };
    void check();
    window.addEventListener("online", check);
    return () => { controller.abort(); window.removeEventListener("online", check); };
  }, []);

  function open(detail: boolean) {
    setSettings(detail);
    ref.current?.showModal();
  }

  return <div className="system-tools">
    <button className="mode" onClick={() => open(true)} title="模型与数据">
      <i data-offline={offline}/>{offline ? "服务离线" : mode ? modes[mode] : offline === false ? "API 已连接" : "本地工作台"}
      <SlidersHorizontal size={16}/>
    </button>
    <button className="help" aria-label="使用指南" onClick={() => open(false)}><CircleHelp size={21}/></button>
    <dialog ref={ref} className="settings-sheet" aria-labelledby="guide-heading"
      onClick={e => { if (e.target === ref.current) ref.current.close(); }}>
      <article>
        <button onClick={() => ref.current?.close()} aria-label="关闭" className="help"><X size={20}/></button>
        <h2 id="guide-heading">{settings ? "模型与数据" : "使用指南"}</h2>
        {settings ? <>
          <p>{mode === "openai-compatible" ? "已配置出题模型。组卷前请核对服务提供方及材料处理说明。" :
            mode === "fake" ? "正在使用本地演示题，适合体验流程。正式组卷需要配置模型。" :
            "本地可解析材料，使用快速练习。请确认本机服务和模型配置。"}</p>
          {mode === "openai-compatible" && <>
            <button className="btn-primary" disabled={checkResult==="正在连接…"} onClick={testModel}>测试连接</button>
            <p role="status">{checkResult || "仅查询服务商的模型列表，不发送课程材料。"}</p>
          </>}
          <p>在项目根目录将 .env.example 复制为 .env，填写以下字段，保存后重启服务。</p>
          <pre>{"MODEL_PROVIDER=openai-compatible\nMODEL_BASE_URL=服务地址\nMODEL_NAME=模型名称\nMODEL_API_KEY=你的密钥\nMODEL_PROVIDER_LABEL=服务商名称"}</pre>
          <p>OCR 和快速练习在本机完成。使用外部模型组卷时会发送相关课件片段。请勿分享 .env 文件。</p>
        </> : <>
          <p><b>01　创建课程</b><br/>输入课程名，打开材料并上传 PDF、PPTX、DOCX 或截图。</p>
          <p><b>02　开始练习</b><br/>材料解析完成后，可直接用快速练习回忆原文，或设置考试蓝图，核对重点和出处。</p>
          <p><b>03　模拟与复盘</b><br/>确认重点后生成试卷。交卷后对照量表自评，进入错题本重练。</p>
          <button className="btn-primary" onClick={() => setSettings(true)}>查看模型配置</button>
        </>}
      </article>
    </dialog>
  </div>;
}
