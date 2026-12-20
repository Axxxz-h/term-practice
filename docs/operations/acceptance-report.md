# A01—A22 确定性验收报告

执行日期：2026-12-18。测试运行于 Windows 11 Pro x64、Chrome for Testing 160.0.8195.19（Chromium revision 1259）、Microsoft Edge 159.0.4402.55。浏览器版本、软硬件限制和手动设备记录见 [browser-matrix.md](browser-matrix.md)。

## 场景结果

| 编号 | 自动化证据 | 结果 |
|---|---|---|
| A01 | `test_a01_mixed_readable_and_scanned_pdf_is_reported_with_a_gap`；Playwright 混合 PDF 上传场景 | 通过 |
| A02 | `test_a02_pptx_and_docx_source_locations_are_preserved`；Playwright 幻灯片、章节定位场景 | 通过 |
| A03 | `test_a03_score_mismatch_blocks_a_paper` | 通过 |
| A04 | `test_a04_default_paper_matches_31_questions_and_100_points`；`test_a17_integer_difficulty_allocation_matches_the_five_blueprint_rows` | 通过 |
| A05 | `test_a05_custom_type_requires_supported_control_and_scoring`；蓝图自定义题型 Web 测试 | 通过 |
| A06 | `test_a06_repeated_material_is_not_reported_as_teacher_certainty` | 通过 |
| A07 | `test_a07_missing_question_evidence_stays_a_gap` | 通过 |
| A08 | `test_a08_subjective_scoring_failure_requires_student_review`；浏览器自评流程 | 通过 |
| A09 | `test_a09_confirmed_focus_keeps_its_original_evidence_snapshot`；更新蓝图与材料版本后旧试卷及成绩快照不变 | 通过 |
| A10 | `full_loop.spec.ts`；自动保存与结果页 Web 单测 | 通过 |
| A11 | 删除后试卷/作答立即撤权集成验收 | 通过 |
| A12 | 单机模式已移除账号功能：无需 Cookie/登录即可读写课程，`/api/auth/*` 接口全部返回 404 | 通过 |
| A13 | 服务端到期冻结答案集成验收；浏览器断网刷新后仍按服务端截止时间倒计时，离线草稿重连后只作复盘 | 通过 |
| A14 | 举报题、排除本次参考分、保留答题记录集成验收；浏览器举报流程 | 通过 |
| A15 | 解析超时恢复、组卷取消与迟到响应丢弃集成验收；解析重试浏览器场景 | 通过 |
| A16 | 多选严格匹配、数值单位和容差判分测试 | 通过 |
| A17 | 五行难度分配、最大余数平手顺序测试 | 通过 |
| A18 | 重复交卷和组卷幂等；新卷实质重复时提示材料不足且不发布 | 通过 |
| A19 | Chromium 与 Edge 在 360、390、768、1440 CSS 像素下检查答题布局和横向溢出 | 自动化通过；真机检查待做 |
| A20 | 2,000/8,000 Unicode 码点边界、超限输入、粘贴、公式和刷新恢复 | 桌面自动化通过；原生中文输入法待做 |
| A21 | 全层删除、过期租约恢复、23/24 小时 SLA 集成验收 | 通过 |
| A22 | 未覆盖考试范围标为材料缺口并阻止生成 | 通过 |

## 执行记录

- `pytest services/api/tests/acceptance -q`：23 passed。
- 后端全量 `pytest -q`：137 passed。
- 后端全量 `pytest -q`（含模型适配器、上传同意留存和组卷时的同意校验）：152 passed；移除账号功能后 144 passed（删除账号会话测试与不再适用的多用户隔离用例）。
- Ruff `check app tests scripts`：通过。
- SQLite 上执行 Alembic `upgrade head`：通过，升级至 `0010_local_owner`；`alembic check` 无差异；本地 PostgreSQL 同步升级成功。
- Web 单测：8 个文件、22 tests passed。
- 真实环境端到端（2026-12-18，`apps/web` 生产构建 + 本机 FastAPI/worker/PostgreSQL/Redis/S3 mock，`MODEL_PROVIDER=fake`）：无登录打开课程列表 → 创建课程 → 上传 3 页中文 PDF 并解析完成 → 查看片段 → 保存考试蓝图 → 从材料整理重点（提取 40 个草稿点、确认 3 个）→ 生成模拟卷 → 独立作答 2 道单选 → 提交后 4/4 分 → 手动加入复习清单并显示 → 删除课程。过程中暴露并修复单选 radio 跨题互斥问题，复测 `ALL STEPS PASSED` 且无网络错误。
- TypeScript `tsc --noEmit`：通过。
- Playwright 全量：18 passed，覆盖 Chromium 与 Edge；其中 `attempt-expiry.spec.ts` 验证刷新后倒计时按服务端时间与固定截止时间继续，不因页面重载而重置。
- 视觉改版回归（2026-12-18）：Liquid Glass 设计系统与 Apple/NASA 风格排版上线后，Web 单测 22 passed、`tsc --noEmit` 与 Next 生产构建通过；Playwright 18 passed（默认命令，Chromium + Edge）；真实后端全流程脚本通过且无网络或控制台错误，覆盖无登录建课、上传解析、蓝图、重点确认、组卷、作答评分、手动复习与删课。
- 实际使用优化回归（2026-12-19）：后端 `pytest -q` 148 passed（新增未完成作答查询与开始作答幂等复用测试），Ruff 通过；Web 单测 23 passed、`tsc --noEmit`、Next 生产构建与 Playwright 18 passed（Chromium + Edge）通过。真实后端浏览器脚本验证：新标签/清缓存后自动恢复未完成作答及已同步答案；组卷中刷新后自动恢复任务并在完成后显示模拟卷；真实材料中的疑似公式乱码得到汇总提示与片段标记；测试课程清理后 `ALL STEPS PASSED`、PROBLEMS 为空。
- 真实模型接入回归（2026-12-19）：通过本地 `.env` 配置 OpenAI-compatible 模型服务（`agnes-3.0-flash`，本机代理 `MODEL_PROXY_URL` 显式转发），强化提示词要求答案/解析逐字摘自引用证据、自动判分题 `rubric=[]`，并在重试时向模型反馈上次校验错误；后端 `pytest -q` 150 passed、Ruff 通过。真实浏览器全流程（含外部模型处理同意勾选）约 4 秒生成 2 道单选题，完成作答、交卷与 4/4 评分，`REAL MODEL FLOW PASSED` 且无网络或控制台错误。测试通过 `conftest.py` 隔离开发机 `.env`，避免本地模型配置污染确定性测试。
- 恢复个人本地运行（2026-12-20）：按要求移除邮箱注册、登录与旧数据认领，恢复单一本机用户，旧课程与多课件组合能力保持不变。后端 `pytest -q` 160 passed、Ruff 通过；Web 单测 8 个文件 24 passed、`tsc --noEmit` 与 Next 生产构建通过；Playwright 20 passed（Chromium + Edge，含无需登录直接进入工作区场景）。真实生产浏览器冒烟无控制台或网络错误，旧课程「231」「演示课程」无需登录直接可见，`/api/auth/*` 返回 404。
- Next.js production build：通过。
- Compose YAML 解析：通过。
- 性能清单 CLI：100 条请求，课程类型按概念 34、计算 33、案例 33 分配；自动生成三份 100 页可读合成 PDF 并写入样本路径。
- `git diff --check`：通过。

本地适配器测试使用 httpx mock transport 验证 OpenAI-compatible 请求、返回 JSON 解析、HTTP/超时错误脱敏和错误证据拒绝。没有调用任何真实模型服务。

## 尚未形成的真实样本结论

本报告验证可重复的功能和边界规则，不表示真实课程内容质量、模型生成速度或学生体验已经达标。当前自动生成使用确定性测试 Provider；没有提交真实模型的 100 次性能请求，也没有招募 15 名学生或完成每门课程 20 题的人工质量抽检。上述结果应按 [content-review.md](content-review.md) 和 [pilot-metrics.md](pilot-metrics.md) 的口径另行采集，达标前不宣称内容或性能门槛通过。

真机 iOS Safari、Android Chrome 的系统键盘与输入法检查也尚未运行；具体缺项见 [browser-matrix.md](browser-matrix.md)。
