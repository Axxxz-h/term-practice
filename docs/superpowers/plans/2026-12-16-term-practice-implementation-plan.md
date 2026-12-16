# 期末练场开发计划

> **执行说明：** 实施时逐项完成本计划并勾选。建议使用 `superpowers:subagent-driven-development` 分任务实现和复核，或使用 `superpowers:executing-plans` 在一个会话中分批实现。

**目标：** 从空项目搭建期末练场首版，让学生在私有课程空间内导入资料、配置题型、确认有出处的重点、完成模拟卷并依据反馈复习。

**架构：** 建立一个模块化应用后端、一个异步任务进程和一个响应式 Web 前端。后台任务负责文件解析、重点整理与组卷；数据库保存版本快照和作答记录，对象存储保存原文件；所有检索和模型调用限定在课程与学生权限范围内。

**技术栈建议：** Next.js 与 TypeScript 前端；Python FastAPI API 与异步 worker；PostgreSQL（含 pgvector）；Redis 任务队列；S3 兼容文件存储；前端 Vitest/Playwright，后端 pytest。以模型与文件解析适配接口隔离外部供应商。首个项目任务将记录并锁定当时受支持的运行时和依赖版本；本计划不依赖特定模型供应商。

**设计基线：** [期末练场产品设计说明 v1.1](../specs/2026-12-16-term-practice-design.md)

**仓库现状：** 应用仓库从空 Git 项目初始化；没有既有代码或既定技术栈，因此任务 1 从项目骨架开始，锁定运行时和依赖版本。

## 全局约束

- 首版支持可提取文本的 PDF、PPTX、DOCX；单文件不超过 30 MB，每门课程最多 10 份、合计 100 MB。
- 考试范围只用于筛选和排序，不作为重点、题目或答案的内容来源；材料缺口必须可见。
- 默认难度逐题型行分配为基础/常规/综合 60/30/10，以最大余数法取整，余数相同按基础、常规、综合分配。
- 示例蓝图共 31 题、100 分；默认难度整卷汇总 19/10/2 题，约 61.29%/32.26%/6.45%。
- 题型分值之和须等于目标总分；不一致时拒绝组卷；单选/判断全对才得分，多选少选或错选为 0 分。
- 每道已发布重点、题目和答案都必须有有效材料出处；材料不足时提示缺口，不发布残卷或重复卷。
- 初次组卷后每个不合格题目最多定向重试两次；取消任务停止新调用，无法撤回的在途结果必须丢弃。
- 已发布试卷和作答记录不随课件、重点或蓝图修改而变化；记录生成所用的版本快照。
- 计时截止时间以服务端为准；截止后恢复的本机草稿仅用于复盘，不计入原成绩；重复交卷保持幂等。
- 客观分、AI 主观参考分和学生自评分分别保存与呈现；AI 评分不可用时由学生自勾采分点或手动标记，未复核题显示“待复核”。
- 删除后立即撤销服务端访问，24 小时内清除文件、索引、派生内容和任务结果；清理记录不得保留课程内容。
- 仅覆盖桌面 Chrome/Edge/Safari、iOS Safari 和 Android Chrome 的验收时最新与前两个主版本；验收最低宽度 360 CSS 像素。
- 短文本最多 2,000 个 Unicode 码点，长文本含公式最多 8,000 个；超限拒绝插入并提示，不静默截断；公式以纯文本或 Unicode 符号保存。
- 所有功能验收按设计说明 A01—A22；生成内容需按设计说明第 14.2 节做课程抽样审查，试点和性能样本按第 14.3 节执行。
- 每个任务通过对应测试后单独提交，便于回退或复核；不得把失败测试隐藏在后续任务中。
- 首版私有账户默认使用邮箱/密码登录，密码以 Argon2id 保存；服务端使用随机会话令牌和 HttpOnly/Secure/SameSite cookie。本地邮件测试使用 Mailpit，短信、微信和社交登录暂缓。
- API 路由统一由 `services/api/app/api/router.py` 注册；每个领域路由都使用 `get_current_user` 获取权限上下文。

---

## 项目文件结构

这些是空项目的初始建议路径。实施者先创建下列边界，再按每个任务逐步加入模块。

```text
apps/web/
  src/app/                     # 页面与布局
  src/features/                # course、materials、blueprint、focus、exam、review
  src/lib/api-client.ts        # 会话与 API 调用
  tests/                       # 前端组件和端到端测试
services/api/
  app/api/router.py            # 稳定的 API 路由汇总入口
  app/api/routes/              # HTTP 路由与响应模型
  app/core/                    # 配置、会话、日志、权限与当前用户依赖
  app/domain/                  # 可独立测试的领域规则和模型
  app/repos/                   # 数据库读写和课程隔离过滤
  app/services/                # 应用流程编排
  app/jobs/                    # 解析、提取、组卷和清理任务
  tests/unit/                  # 领域规则和服务单测
  tests/integration/           # 数据库、队列、文件存储集成测试
  migrations/                  # 数据库迁移
infra/compose.yaml             # 本地 PostgreSQL、Redis、S3 兼容存储
docs/operations/runbook.md     # 任务、删除、供应商故障和试点操作说明
```

公共领域接口固定如下；后续任务不得复制或重新定义其含义：

```python
ParsedSourceChunk(material_version_id, location_kind, location_ref, text, confidence, status)
BlueprintInput(target_score, duration_minutes, rows)
BlueprintRow(label, answer_control, scoring_mode, question_count, points_each, difficulty_percentages)
BlueprintValidation(is_valid, computed_score, score_delta, errors, allocations)
FocusPoint(id, title, summary, evidence_ids, evidence_kind, priority, status)
QuestionDraft(type_label, prompt, answer_control, points, difficulty, answer_key, rubric, evidence_ids, focus_point_id)
AttemptAnswer(question_id, answer_text, saved_at, synced_at)
UserPrincipal(id, email)
get_current_user(request) -> UserPrincipal
FocusVersion(id, point_ids, material_versions, blueprint_version_id, confirmed_at)
Score(points_awarded, max_points, feedback, source_evidence_ids)
ReviewItem(id, attempt_id, question_id, focus_point_id, status, review_reason)
QuestionReportLookup.contains_active_report(question_id) -> bool
```

任务 1 建立 `api/router.py` 并将健康路由挂入；后续 HTTP 路由只在该汇总文件注册。任务 2 实现 `get_current_user`，之后所有私有路由复用该权限依赖。组卷任务依赖 `QuestionReportLookup` 抽象；先在任务 6 定义与测试，任务 8 再提供持久化实现，避免组卷校验依赖尚未创建的报告表。

## Task 1: 初始化项目、开发环境与契约测试

**目标交付：** 空项目可以一条命令启动数据库、队列和对象存储；API、Web、worker 有健康检查和最小 CI。

**创建文件：**

- `apps/web/package.json`、`apps/web/tsconfig.json`、`apps/web/src/app/layout.tsx`、`apps/web/src/app/page.tsx`
- `services/api/pyproject.toml`、`services/api/app/main.py`、`services/api/app/api/router.py`、`services/api/app/core/settings.py`
- `infra/compose.yaml`、`.env.example`、`.gitignore`
- `services/api/tests/unit/test_health.py`、`apps/web/tests/health.test.ts`

**接口：** `create_app(settings) -> FastAPI`；中心 API router 挂载健康路由；`GET /health -> {"status":"ok"}`；Web 首页能读取 API 健康状态。后续任务的路由只注册在 `api/router.py`，不复制 app 初始化。

- [ ] 在项目根目录检查 Git 状态；已有仓库与分支时保留，不重新初始化。建立 monorepo 目录，安装并锁定 Python 与 Node 依赖，写 `.env.example`，不得提交真实密钥。
- [ ] 写 `test_health.py` 并运行 `pytest services/api/tests/unit/test_health.py -q`；预期因 API 尚不存在而失败。
- [ ] 实现 FastAPI 配置、健康路由和启动命令；加入不泄露密钥的配置检查。
- [ ] 写 Web 健康状态测试并运行 `pnpm --dir apps/web test -- health.test.ts`；预期首页健康状态通过。
- [ ] 配置 compose 的 PostgreSQL/pgvector、Redis、本地 S3 兼容存储和 Mailpit，并运行启动检查。
- [ ] 完整检查 `pytest services/api/tests/unit -q`、`pnpm --dir apps/web test`；提交项目骨架。

## Task 2: 会话、课程隔离、版本表与删除基础

**目标交付：** 学生登录后建立私有课程；所有读取都通过当前用户过滤；删除会立即关闭权限并安排可追踪的清理任务。

**创建文件：**

- `services/api/app/domain/course.py`、`services/api/app/domain/deletion.py`
- `services/api/app/repos/course_repo.py`、`services/api/app/repos/deletion_repo.py`
- `services/api/app/api/routes/auth.py`、`services/api/app/api/routes/courses.py`
- `services/api/app/core/security.py`、`services/api/app/services/course_service.py`、`services/api/app/jobs/purge_course.py`
- `services/api/migrations/versions/0001_users_courses.py`
- `services/api/tests/unit/test_course_service.py`、`services/api/tests/integration/test_course_isolation.py`
- `services/api/tests/integration/test_auth_sessions.py`
- `apps/web/src/features/course/CourseList.tsx`、`CourseCreateForm.tsx`、`CourseDeleteDialog.tsx`

邮箱注册需验证邮件，支持重置密码。开发环境使用 Mailpit；生产 SMTP 通过配置注入，不绑定到会话领域逻辑。

**接口：** `CourseService.create(user_id, name)`、`CourseService.get_owned(user_id, course_id)`、`CourseService.delete(user_id, course_id)`；路由 `GET/POST /api/courses` 与 `DELETE /api/courses/{course_id}`。删除仅创建删除墓碑/outbox 并立即撤销权限，返回 `202` 和 `deletion_id`；删除状态由任务 9 的 `GET /api/deletions/{deletion_id}` 提供。

`get_current_user(request) -> UserPrincipal` 读取并校验服务端会话；材料、蓝图、重点、组卷、答题和复习路由都通过它取得 user id，再用课程归属过滤数据。

认证路由为 `POST /api/auth/register`、`POST /api/auth/verify-email`、`POST /api/auth/login`、`POST /api/auth/logout`、`POST /api/auth/password-reset/request` 和 `POST /api/auth/password-reset/complete`。邮箱 token 一次性且短时有效；密码重置后撤销已有会话。

- [ ] 写跨用户访问和删除 API 的失败测试；测试用户甲读取/删除用户乙课程均返回 404。
- [ ] 写邮箱验证、错误密码、密码重置、会话过期和 cookie 安全属性测试。
- [ ] 建用户、会话、课程和删除墓碑表；每个 repo 查询必须显式接收 `user_id`。
- [ ] 实现邮箱注册/验证、密码重置、Argon2id 密码校验、服务端会话和安全 cookie；失效或未验证会话不得访问课程。
- [ ] 实现课程创建/列表；Web 只显示当前用户的课程。
- [ ] 实现删除状态切换：请求一经受理，课程与相关任务立即不可读写，重复删除返回同一墓碑。
- [ ] 写删除 API 幂等和撤销访问测试，运行 `pytest services/api/tests/unit/test_course_service.py services/api/tests/integration/test_course_isolation.py services/api/tests/integration/test_auth_sessions.py -q`。
- [ ] Web 增加确认式删除交互和删除状态提示；验证用户不能通过改 URL 访问别人的课程。

## Task 3: 材料上传、文本抽取与出处索引

**目标交付：** PDF、PPTX、DOCX 变成可追溯文本片段；部分解析与任务失败都明确显示，并可恢复。

**创建文件：**

- `services/api/app/domain/material.py`、`services/api/app/domain/source_chunk.py`
- `services/api/app/services/material_service.py`、`services/api/app/services/parsers/pdf.py`、`pptx.py`、`docx.py`
- `services/api/app/jobs/parse_material.py`、`services/api/app/repos/material_repo.py`
- `services/api/app/api/routes/materials.py`
- `services/api/migrations/versions/0002_materials_chunks.py`
- `services/api/tests/unit/test_parser_locations.py`、`services/api/tests/integration/test_material_upload.py`
- `apps/web/src/features/materials/MaterialUpload.tsx`、`ParseCoverage.tsx`、`SourcePreview.tsx`

**接口：** `POST /api/courses/{course_id}/materials` 创建解析任务；`GET /api/materials/{id}` 返回状态与覆盖；`POST /api/materials/{id}/retry` 从已完成片段续跑。每个片段输出 `ParsedSourceChunk`。

- [ ] 定义 `ParsedSourceChunk` 数据结构和 parser 错误枚举；先写成功、空页、解析失败三类通用 fixture 测试。
- [ ] 实现文件大小/数量/扩展名校验、对象存储隔离路径和上传授权；无权课程上传为 404。
- [ ] 独立实现 PDF 解析器并先写页码/页内片段测试；扫描页和无文本页返回显式缺口。
- [ ] 独立实现 PPTX 解析器并先写幻灯片编号/标题测试；每张幻灯片各自保留定位。
- [ ] 独立实现 DOCX 解析器并先写章节/段落定位测试；不制造不稳定的排版页码。
- [ ] 对公式和图表无法可靠读取的源位置生成待确认片段，不把空文本当作解析成功。
- [ ] 把解析作为可重试/取消的后台任务；任务重试从未完成的页/幻灯片/段落开始。
- [ ] 运行 `pytest services/api/tests/unit/test_parser_locations.py services/api/tests/integration/test_material_upload.py -q`。
- [ ] 实现材料列表和覆盖页；运行 Playwright 覆盖 A01/A02 与失败重试显示。

## Task 4: 蓝图验证、难度分配和题型控件

**目标交付：** 纯领域逻辑确定题量、题分、总分、难度分配和可用作答控件；非法蓝图不能进入组卷任务。

**创建文件：**

- `services/api/app/domain/blueprint.py`、`services/api/app/domain/grading.py`
- `services/api/app/api/routes/blueprints.py`、`services/api/app/services/blueprint_service.py`
- `services/api/migrations/versions/0003_blueprints.py`
- `services/api/tests/unit/test_blueprint_validation.py`、`services/api/tests/unit/test_difficulty_allocation.py`
- `apps/web/src/features/blueprint/BlueprintEditor.tsx`、`DifficultyAllocation.tsx`

**接口：** `validate_blueprint(data: BlueprintInput) -> BlueprintValidation`；`allocate_difficulty(question_count, percentages) -> {basic, regular, comprehensive}`。采用整数乘积和整数余数比较，不用浮点数。

难度分配用如下整数算法；`percentages` 顺序固定为基础、常规、综合。

```python
def allocate_difficulty(question_count: int, percentages: tuple[int, int, int]) -> tuple[int, int, int]:
    products = [question_count * percentage for percentage in percentages]
    counts = [product // 100 for product in products]
    remainders = [product % 100 for product in products]
    remaining = question_count - sum(counts)
    order = sorted(range(3), key=lambda index: (-remainders[index], index))
    for index in order[:remaining]:
        counts[index] += 1
    return tuple(counts)
```

- [ ] 写 `calculate_exam_score(rows)` 的测试，验证题数 × 单题分值求和与目标总分差额。
- [ ] 对目标 100、配置合计 95 写拒绝组卷测试；错误必须列出计算总分与 5 分差额。
- [ ] 写 `allocate_difficulty(count, percentages)` 基础测试，覆盖余数、平手顺序和 0 题难度档。
- [ ] 为 A04 对第 8.2 节示例逐行断言 `6/3/1、3/2/0、6/3/1、3/1/0、1/1/0`，并断言整卷为 31 题、100 分、`19/10/2`。
- [ ] 写蓝图范围测试：百分比和不为 100、无效题数/分值、自定义控件未知、题型分组超 10、题量超 100。
- [ ] 实现独立的蓝图行字段校验与难度分配；用前述测试验证每种错误都返回对应字段。
- [ ] 实现蓝图版本保存和目标总分校验；生成整卷路由只接受校验成功的版本。
- [ ] 将自定义标签映射到单选/多选/判断/短文本/长文本/数值文本控件；长文本绑定量表。
- [ ] 实现蓝图草稿保存与版本；Web 实时显示行总分、整卷总分和行内/整卷难度分布。
- [ ] 运行 `pytest services/api/tests/unit/test_blueprint_validation.py services/api/tests/unit/test_difficulty_allocation.py -q` 并完成 A03—A05/A16/A17。

## Task 5: 有材料依据的重点整理与范围缺口

**目标交付：** 重点卡片可核对出处、证据类型和优先级；考试范围不提供内容，范围超出材料时阻止相关生成。

**创建文件：**

- `services/api/app/domain/focus.py`、`services/api/app/services/focus_service.py`
- `services/api/app/api/routes/focus.py`、`services/api/app/repos/focus_repo.py`
- `services/api/migrations/versions/0004_focus_points.py`
- `services/api/tests/unit/test_focus_evidence.py`、`services/api/tests/integration/test_focus_scope.py`
- `apps/web/src/features/focus/FocusReview.tsx`、`EvidencePanel.tsx`

**接口：** `extract_focus(course_id, material_version_ids, blueprint_id, exam_scope) -> list[FocusPoint]`；`confirm_focus(user_id, course_id, point_ids, edits) -> FocusVersion`。模型生成必须提供可解析的 `evidence_ids`。

- [ ] 写测试：课件重复只能标“课件反复涉及”；学生标记“老师明确要求”保存为用户确认；无出处点为待确认。
- [ ] 写测试：考试范围指出材料不存在的章节时产出 gap，不由模型根据范围文字补写知识点。
- [ ] 实现模型输出结构验证、出处存在性校验、支持理由与手动优先级。
- [ ] 将“优先/普通/补充/排除”保存为重点版本；一旦确认，组卷使用该版本快照。
- [ ] 运行 `pytest services/api/tests/unit/test_focus_evidence.py services/api/tests/integration/test_focus_scope.py -q`；Web 完成 A06/A07/A22。

## Task 6: 组卷流水线、来源校验、重试与去重

**目标交付：** 组卷只发布满足蓝图、答案依据和来源要求的完整试卷；错误题目最多重试两次；取消任务不产生晚到试卷。

**创建文件：**

- `services/api/app/domain/question.py`、`services/api/app/domain/exam.py`
- `services/api/app/domain/question_report.py`
- `services/api/app/services/model_provider.py`、`services/api/app/services/exam_builder.py`、`services/api/app/services/exam_validator.py`
- `services/api/app/jobs/build_exam.py`、`services/api/app/repos/exam_repo.py`
- `services/api/app/api/routes/exams.py`
- `services/api/migrations/versions/0005_exams_questions.py`
- `services/api/tests/unit/test_exam_validator.py`、`services/api/tests/integration/test_exam_jobs.py`
- `apps/web/src/features/exam/ExamSetup.tsx`、`ExamBuildProgress.tsx`、`ExamPreview.tsx`

**接口：** `ModelProvider.generate_json(schema, evidence_chunks, blueprint_row) -> QuestionDraft`；`ExamBuilder.build(course_id, blueprint_version_id, focus_version_id, material_versions) -> Exam`；`ExamValidator.validate(exam) -> list[ValidationError]`。

本任务定义 `QuestionReportLookup` 协议，组卷校验只询问题目是否有有效举报；本任务测试使用 fake lookup。举报表与真实存储在任务 8 实现。

- [ ] 建 deterministic FakeModelProvider；先测 JSON 结构解析、超时和无效内容响应。
- [ ] 写单题校验测试：缺出处、来源不存在、答案不匹配、量表分值不等于题分时拒绝。
- [ ] 写整卷校验测试：总分、题型数目、题数和难度整数与蓝图任一不符都拒绝。
- [ ] 写重试测试：首次生成后最多再试两次；第三次仍失败则返回明确 gap。
- [ ] 写任务终态测试：取消后没有新模型调用；在途响应晚到时丢弃结果。
- [ ] 写幂等测试：同一个 generation key 的重复请求不会创建第二张试卷。
- [ ] 实现模型供应商端口；每个请求仅接受一个 `QuestionDraft` schema 和证据片段集合。
- [ ] 实现来源检索：题型、重点必须属于当前课程；无适配证据返回 gap，不跨课程查询。
- [ ] 实现单题生成；QuestionDraft 中题面、答案、解析和量表均绑定对应 evidence ids。
- [ ] 实现整卷 validator；题量、题分、来源或报告黑名单任一不合格都阻止发布。
- [ ] 实现最近试卷逐题比较题干和考查目标；实质重复题进入单题重生成。
- [ ] 实现题目定向重试次数；后台 worker 重启不能清零计数。
- [ ] 实现取消终态守卫；数据库发布事务检查任务仍为 active 后才写入完整试卷。
- [ ] 运行 `pytest services/api/tests/unit/test_exam_validator.py services/api/tests/integration/test_exam_jobs.py -q`，完成 A15/A18。

## Task 7: 作答、服务端计时和幂等提交

**目标交付：** 一个完整发布卷可在桌面与手机上作答，自动保存；服务端截止时间有效；重试提交只形成一份结果。

**创建文件：**

- `services/api/app/domain/attempt.py`、`services/api/app/services/attempt_service.py`
- `services/api/app/api/routes/attempts.py`、`services/api/app/repos/attempt_repo.py`
- `services/api/migrations/versions/0006_attempts_answers.py`
- `services/api/tests/unit/test_attempt_timer.py`、`services/api/tests/integration/test_attempt_submit.py`
- `apps/web/src/features/attempt/AttemptPage.tsx`、`AnswerInput.tsx`、`useAutosave.ts`
- `apps/web/tests/e2e/attempt.spec.ts`

**接口：** `save_answer(user_id, attempt_id, answer) -> AttemptAnswer`；`submit_attempt(user_id, attempt_id, idempotency_key) -> AttemptResult`。截止时间以服务端 UTC 时间计算。

- [ ] 写测试：未授权答题、每题答案版本、重复 `idempotency_key`、到期后刷新和截止后写入拒绝。
- [ ] 实现短文本/长文本/数值输入控件及 2,000/8,000 Unicode 码点限制，超限不截断。
- [ ] 自动保存并显式显示“仅在本机/已同步”；断网恢复时保留草稿，刷新后同步状态可恢复。
- [ ] 实现服务器端计时、到期提交已收到答案、到期后草稿仅复盘不改成绩。
- [ ] 写 Playwright 流程，验证 A10/A13、手机输入法与提交按钮可见性。
- [ ] 运行 `pytest services/api/tests/unit/test_attempt_timer.py services/api/tests/integration/test_attempt_submit.py -q` 和 `pnpm --dir apps/web exec playwright test tests/e2e/attempt.spec.ts`。

## Task 8: 客观判分、主观参考评分、举报与错题复习

**目标交付：** 交卷后客观题可复核判分，主观题评分失败不阻塞结果；错题、量表自勾、手动标记和问题题可形成透明复习清单。

**创建文件：**

- `services/api/app/services/objective_grader.py`、`services/api/app/services/rubric_feedback.py`
- `services/api/app/domain/review_item.py`、`services/api/app/services/review_service.py`
- `services/api/app/api/routes/reviews.py`、`services/api/app/api/routes/question_reports.py`
- `services/api/app/repos/question_report_repo.py`
- `services/api/migrations/versions/0007_review_reports.py`
- `services/api/tests/unit/test_grading_rules.py`、`services/api/tests/integration/test_review_fallback.py`
- `apps/web/src/features/results/ResultSummary.tsx`、`RubricSelfCheck.tsx`、`QuestionReportButton.tsx`、`ReviewQueue.tsx`

**接口：** `grade_objective(question, answer) -> Score`；`create_review_items(attempt_id, rubric_feedback, self_checks, manual_marks) -> list[ReviewItem]`；`report_question(user_id, question_id, exclude_from_attempt_score) -> ReportStatus`。

- [ ] 写客观题失败测试：单选/判断全错零分；多选少选/错选零分；数值题单位和容差匹配；不可靠填空使用量表。
- [ ] 写 AI 评分服务不可用测试：答案保留、显示待复核、自勾/手动标记才创建复习项，不默认全对/全错。
- [ ] 实现客观评分、主观参考得分/自评分分栏保存和逐项采分记录。
- [ ] 实现举报题暂停进入新卷；本卷参考分仅按学生选择排除；原始作答与成绩快照仍可查。
- [ ] 写来源跳转和版本回链测试，验证修改材料后旧试卷/旧答案不变。
- [ ] 运行 `pytest services/api/tests/unit/test_grading_rules.py services/api/tests/integration/test_review_fallback.py -q`，完成 A08/A09/A14/A16。

## Task 9: 分层删除、24 小时清理与隔离验证

**目标交付：** 删除课程立即撤销权限并停止任务；后台逐层清理所有内容，24 小时内形成可核验的完成记录。

**创建文件：**

- `services/api/app/jobs/purge_course.py`、`services/api/app/jobs/deletion_sweeper.py`、`services/api/app/jobs/deletion_deadline_monitor.py`、`services/api/app/services/deletion_manifest.py`
- `services/api/app/repos/object_store_repo.py`、`vector_repo.py`、`task_repo.py`
- `services/api/app/api/routes/deletions.py`
- `services/api/tests/integration/test_delete_all_layers.py`、`test_delete_deadline.py`、`test_delete_sweeper_recovery.py`
- `docs/operations/runbook.md`

**接口：** `purge_course(deletion_id) -> DeletionResult`；结果逐项记录 `files_deleted`、`vectors_deleted`、`derived_rows_deleted`、`jobs_cancelled`、`completed_at`。持久 tombstone/outbox 在任务队列外记录所有待删除工作；周期 sweeper 重新投递；deadline monitor 提醒临近/逾期任务。`GET /api/deletions/{deletion_id}` 只返回清理阶段和完成状态，不返回课程内容。墓碑只保存不可回溯课程内容的 ID 和状态。

- [ ] 在一笔数据库事务中写入删除墓碑和 outbox，再投递清理任务；数据库失败不得出现“已删除但没任务”的状态。
- [ ] 写队列清空/worker 重启测试：周期 sweeper 从持久 outbox 发现未完成删除并重新投递；已完成 tombstone 不会重复创建任务。
- [ ] 写故障注入测试：对象存储、向量索引、派生行或 worker 结果任一层失败时保留未完成阶段并重试。
- [ ] 实现按层幂等清理与进度查询；所有用户 API 先检查课程墓碑并立即撤销访问。
- [ ] 清理 worker 每完成一个层级就持久化该层结果；重试按对象 ID 幂等删除且保留不含课程内容的墓碑状态。
- [ ] 实现 23 小时预警和 24 小时 SLA 违约告警；告警只含墓碑 ID、失败层与错误码，不包含用户内容。
- [ ] 用可控时钟的集成测试核对所有层不可读取和 24 小时硬时限。
- [ ] 验证服务端删除状态同步到浏览器，本机离线草稿在下次连接清除；隐私运行手册说明人工检查步骤。
- [ ] 运行 `pytest services/api/tests/integration/test_delete_all_layers.py services/api/tests/integration/test_delete_deadline.py services/api/tests/integration/test_delete_sweeper_recovery.py -q`，完成 A11/A12/A21。

## Task 10: 整卷浏览器验收与输入兼容

**目标交付：** 核心流程在设计要求的浏览器版本和宽度上完成，中文、长文本、公式与离线输入可恢复。

**创建文件：**

- `apps/web/tests/e2e/responsive.spec.ts`、`answer-limits.spec.ts`
- `apps/web/playwright.config.ts`
- `docs/operations/browser-matrix.md`

- [ ] 验收开始时锁定并记录桌面 Chrome/Edge/Safari、iOS Safari、Android Chrome 的具体版本和设备；测试中不升级版本。
- [ ] 对 360、390、768、1440 CSS 像素视口运行核心流程截图/布局检查，确保无横向溢出。
- [ ] 测试 2,000/8,000 码点的边界值：等于上限可保存，超出 1 码点拒绝插入并提示；粘贴不静默截断。
- [ ] 测试中文输入法组词、多行公式文本、Unicode 数学字符、自动保存/刷新和键盘弹出时的操作可见性。
- [ ] 在真实 iOS 与 Android 设备按锁定的浏览器矩阵手动核对系统软键盘、组词、保存和提交；记录设备型号、系统与浏览器版本。
- [ ] 运行 `pnpm --dir apps/web exec playwright test tests/e2e/responsive.spec.ts tests/e2e/answer-limits.spec.ts`，完成 A19/A20。

## Task 11: A01—A22 端到端、质量抽检和试点门槛

**目标交付：** 全部确定性验收可重复运行；模型内容按约定抽样审查；性能与用户指标使用规定的最小样本量和分母。

**创建文件：**

- `services/api/tests/acceptance/test_a01_a22.py`
- `services/api/tests/fixtures/courses/`（按许可自制，不放入受版权保护的教师课件）
- `services/api/scripts/generate_perf_sample.py`
- `docs/operations/content-review.md`、`pilot-metrics.md`
- `apps/web/tests/e2e/full_loop.spec.ts`

- [ ] 建三套合成课程 fixture：概念、计算、案例；定位测试资料、材料缺口与评分量表。
- [ ] 将 A01—A22 建成端到端或集成验收；内容生成接口用确定性 FakeProvider 跑确定性规则。
- [ ] 准备课程评审表：每门 20 题、覆盖所有题型；记录严重缺陷与一般问题。严重缺陷为零、一般通过率至少 90% 才可进试点。
- [ ] 若复查触发，逐题回归原样本，并另抽 20 道未检新题；不足样本时生成补充卷；样本不够不得报通过。
- [ ] 在锁定环境中执行至少 100 次有效生成请求，三类材料各至少 30 次；失败/超时计入分母，至少 95% 完整卷在 5 分钟内交付。
- [ ] 体验至少 15 名不同学生，每种课程至少 3 人；记录配置主动用时、退出原因、首卷完成率和复习清单使用率。
- [ ] 运行 `pytest services/api/tests/acceptance -q`、完整后端单测/集成测试、`pnpm --dir apps/web test` 和完整 Playwright；输出按 A01—A22 编号的验收报告。

## 需求追踪

| 验收 ID | 验收内容 | 实施任务 |
|---|---|---|
| A01 | 混合可读与扫描 PDF，显示解析缺口 | 任务 3、任务 11 |
| A02 | PPTX/DOCX 来源定位 | 任务 3、任务 11 |
| A03 | 总分不符时阻止组卷 | 任务 4、任务 11 |
| A04 | 示例蓝图为 31 题/100 分，并核对难度分配 | 任务 4、任务 11 |
| A05 | 自定义题型映射到受支持控件和评分方式 | 任务 4、任务 11 |
| A06 | 课件重复出现不等于老师必考 | 任务 5、任务 11 |
| A07 | 题型证据不足时显示缺口，不补材料外题 | 任务 5—6、任务 11 |
| A08 | 主观评分不可用时自勾、手动标记与待复核状态 | 任务 8、任务 11 |
| A09 | 材料/蓝图变更后旧试卷与成绩保持快照 | 任务 2、任务 5—8、任务 11 |
| A10 | 自动保存、断网恢复和同步状态 | 任务 7、任务 10—11 |
| A11 | 删除后立即撤销课程访问 | 任务 2、任务 9、任务 11 |
| A12 | 跨用户课程数据隔离 | 任务 2、任务 9、任务 11 |
| A13 | 计时到期断网时以服务端答案结算 | 任务 7、任务 10—11 |
| A14 | 举报题、从本次参考分排除和保留原记录 | 任务 6、任务 8、任务 11 |
| A15 | 解析/生成重试、缺口终止与取消 | 任务 3、任务 6、任务 9、任务 11 |
| A16 | 多选和数值填空判分规则 | 任务 4、任务 8、任务 11 |
| A17 | 最大余数法、平手顺序和整卷实际占比 | 任务 4、任务 11 |
| A18 | 幂等交卷、实质不重复新卷 | 任务 6—7、任务 11 |
| A19 | 支持浏览器、视口和移动端布局 | 任务 10—11 |
| A20 | 中文、长文本、公式和字符上限 | 任务 7、任务 10—11 |
| A21 | 24 小时内清理文件、索引、派生行、任务结果 | 任务 2、任务 9、任务 11 |
| A22 | 未覆盖的考试范围标记缺口 | 任务 5、任务 11 |
| 14.2 内容质量复核 | 任务 11 |
| 14.3 试点和性能指标 | 任务 11 |

## 设计自检

- 每个 A01—A22 都映射到具体任务和可留存的测试/评审记录；A04 单独核对题量、总分与难度示例。
- 31 题蓝图明确检查 100 分及逐行难度 6/3/1、3/2/0、6/3/1、3/1/0、1/1/0，汇总 19/10/2。
- 24 小时删除拆分立即撤销访问和后台全层清理，并覆盖对象存储、索引、派生行、任务输出与离线端。
- LLM 质量、内容审核、超时取消和模型结果可靠性都不能只靠 mock 测试；计划包含真实供应商抽样、人工课程评审、故障注入和固定条件的性能样本。
- 未引用未定义函数；所有跨任务领域数据结构与服务契约在文件结构章给出。
