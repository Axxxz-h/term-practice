import { CourseWorkspace } from "../features/course/CourseWorkspace";
import { ApiStatus } from "../features/ui/ApiStatus";

export default function Home() {
  return (
    <main className="site">
      <nav className="global-nav" aria-label="全局导航">
        <div className="global-nav-inner">
          <a className="brand" href="/" aria-label="期末练场首页">
            <span className="brand-orb" aria-hidden="true" />
            <span className="brand-name">期末练场</span>
          </a>
          <div className="nav-links" aria-label="页面导航">
            <a href="/#workflow">学习流程</a>
            <a href="/#courses">我的课程</a>
            <a href="/#local">本地空间</a>
          </div>
          <ApiStatus />
        </div>
      </nav>

      <div className="shell" id="top">
        <header className="hero">
          <div className="hero-copy">
            <p className="hero-eyebrow">Term Practice · 本地学习工作台</p>
            <h1>期末练场<span className="hero-period" aria-hidden="true">。</span></h1>
            <p className="hero-lead">把课件，变成一套真正能练的模拟卷。</p>
            <p className="hero-sub">导入多份课件，整理可回溯到原文的重点，按你的考试蓝图生成整套模拟卷。</p>
            <div className="hero-cta-row">
              <a className="hero-cta is-primary" href="#courses">浏览课程</a>
              <a className="hero-cta is-link" href="#workflow">了解学习流程 <span aria-hidden="true">›</span></a>
            </div>
          </div>

          <div className="hero-stage" aria-hidden="true">
            <div className="hero-glow" />
            <div className="hero-tile hero-tile-left">
              <span className="hero-tile-icon">01</span>
              <div>
                <small>课件组合</small>
                <strong>多份材料 · 同课整理</strong>
              </div>
            </div>
            <div className="hero-tile hero-tile-right">
              <span className="hero-tile-icon is-check">✓</span>
              <div>
                <small>出处核对</small>
                <strong>每条解析可回溯</strong>
              </div>
            </div>

            <div className="hero-device">
              <div className="hero-device-bar">
                <span className="device-dots"><i /><i /><i /></span>
                <span>模拟卷预览</span>
                <span className="device-pill">31 题 · 100 分</span>
              </div>
              <div className="hero-device-body">
                <div className="device-heading">
                  <div>
                    <div className="device-kicker">算法分析与设计 · 模拟卷</div>
                    <div className="device-title">期末模拟卷</div>
                  </div>
                  <span className="device-status">已发布</span>
                </div>
                <div className="device-progress"><span /></div>
                <div className="device-question">
                  <div className="device-q-meta"><span>01</span><span>单项选择 · 2 分</span></div>
                  <p>根据课程材料，关于算法与程序的描述，下列说法正确的是？</p>
                  <div className="device-option is-correct"><span>A</span>程序是算法用某种程序设计语言的具体实现</div>
                  <div className="device-option"><span>B</span>算法可以没有输出</div>
                </div>
                <div className="device-foot">
                  <span><i className="device-dot" />材料出处已关联</span>
                  <span>10 单选 · 5 多选 · 10 判断 · 6 主观</span>
                </div>
              </div>
            </div>
          </div>
        </header>

        <section className="hero-steps" id="workflow" aria-label="学习流程">
          <ul className="hero-stats">
            <li>
              <span>01</span>
              <div>
                <strong>组合导入课件</strong>
                <p>同一门课多份 PPT、PDF、Word，同屏核对解析与原文。</p>
              </div>
            </li>
            <li>
              <span>02</span>
              <div>
                <strong>按蓝图整理重点</strong>
                <p>考试范围只做筛选排序，每条重点都能回到材料出处。</p>
              </div>
            </li>
            <li>
              <span>03</span>
              <div>
                <strong>生成整套模拟卷</strong>
                <p>按题型与分值组卷，逐题校验答案、解析与引用。</p>
              </div>
            </li>
          </ul>
        </section>

        <div id="courses" className="workspace-anchor">
          <CourseWorkspace />
        </div>

        <footer className="site-footer" id="local">
          <div className="footer-brand">
            <span className="brand-orb" aria-hidden="true" />
            <span>期末练场</span>
          </div>
          <p>个人本地运行 · 无账号 · 材料与记录保存在本机</p>
          <span className="footer-note">Materials in, exam-ready out.</span>
        </footer>
      </div>
    </main>
  );
}