import { CourseWorkspace } from "../features/course/CourseWorkspace";

export default async function Home() {
  let connected = false;
  try {
    const response = await fetch(`${process.env.API_BASE_URL ?? "http://localhost:8000"}/health`, { cache: "no-store" });
    connected = response.ok && (await response.json()).status === "ok";
  } catch {
    connected = false;
  }
  return (
    <main className="shell">
      <header className="hero">
        <div className="hero-orbit" aria-hidden="true">
          <svg viewBox="0 0 480 280" fill="none">
            <ellipse cx="300" cy="140" rx="170" ry="58" stroke="rgba(160,205,255,0.24)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <ellipse cx="300" cy="140" rx="126" ry="42" stroke="rgba(160,205,255,0.16)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <ellipse cx="300" cy="140" rx="216" ry="78" stroke="rgba(160,205,255,0.1)" strokeWidth="1" transform="rotate(-16 300 140)" />
            <circle cx="164" cy="196" r="4" fill="#9fe3ff" />
            <circle cx="164" cy="196" r="10" fill="rgba(159,227,255,0.18)" />
            <circle cx="420" cy="86" r="2.6" fill="#b8b0ff" />
            <circle cx="252" cy="170" r="2" fill="rgba(255,255,255,0.8)" />
          </svg>
        </div>
        <div className="hero-bar">
          <div className="brand">
            <span className="brand-orb" aria-hidden="true" />
            <span className="brand-name">TERM PRACTICE</span>
          </div>
          <div className="hero-tools">
            <p className={connected ? "status-pill is-online" : "status-pill is-offline"}>
              <span className="status-dot" aria-hidden="true" />
              {connected ? "API 已连接" : "API 暂不可用"}
            </p>
          </div>
        </div>
        <p className="hero-eyebrow">期末复习 · 材料驱动 · 模拟组卷</p>
        <h1>期末练场</h1>
        <p className="hero-lead">你的材料、重点与模拟卷已经各就各位。</p>
        <ul className="hero-stats" aria-hidden="true">
          <li><span>01</span>多份课件组合导入，逐页可溯源</li>
          <li><span>02</span>整理重点，逐条确认出处</li>
          <li><span>03</span>生成模拟卷，按蓝图演练</li>
        </ul>
      </header>
      <CourseWorkspace />
      <footer className="site-footer">
        <span>Term Practice · Local Study Workspace</span>
        <span>Materials in, exam-ready out.</span>
      </footer>
    </main>
  );
}