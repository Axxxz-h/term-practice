# 期末练场 · Term Practice

**把老师的课件变成你的模拟卷。** 导入一学期的 PPTX、PDF、Word 和截图，选好考试范围，按题型与分值生成试卷。交卷后，从每道题的解析回到课件原文。

[官网](https://axxxz-h.github.io/term-practice/) · [36 秒演示](https://axxxz-h.github.io/term-practice/#video) · [在线试做 5 题](https://axxxz-h.github.io/term-practice/#demo) · [下载 Windows x64 免安装版](https://github.com/Axxxz-h/term-practice/releases/latest/download/Term-Practice-Windows-x64.zip) · [下载源码包](https://github.com/Axxxz-h/term-practice/archive/refs/heads/main.zip) · [Windows 启动](#直接启动) · [模型配置](#模型配置) · [常见问题](#常见问题)

![期末练场首页，左侧可创建课程，右侧可试做一道例题](docs/images/home.webp)

## 今天想怎么复习？

| 你的目标 | 打开这里 | 是否需要模型 |
| --- | --- | --- |
| 先试做一道题 | 首页「随手练」，点选答案、查看依据 | 不需要 |
| 只有十分钟 | 导入材料 → 快速练习，凭记忆补全后半句，再翻开原文 | 不需要 |
| 按老师的题型考一次 | 考试蓝图 → 确认重点 → 生成模拟卷，支持计时和自动保存 | 正式出题需要 |
| 专攻薄弱点 | 错题本 → 重练已交卷的题目，标记掌握或恢复复习 | 不需要 |

## 直接启动

**Windows x64 免安装版**　从 [Releases](https://github.com/Axxxz-h/term-practice/releases/latest) 下载 `Term-Practice-Windows-x64.zip`，完整解压到可写目录，双击 `启动期末练场.exe`。保留启动窗口，用随包的「示例课件-数据结构.docx」试试快速练习。升级前请备份 `data` 和个人配置。程序未作代码签名，请核对发布页 SHA-256。

**从源码启动**　Windows 用户准备 **Python 3.12、3.13 或 3.14**，安装时勾选加入 PATH。无需账号、Docker、Node 或独立数据库。

1. 下载并解压源码包，双击 `首次安装.bat`。首次安装需要网络，依赖与本机 OCR 模型会下载到本地。
2. 双击 `启动期末练场.bat`，浏览器会打开 [本地工作台](http://localhost:3000)。关闭命令行窗口或按 Ctrl+C 即可停止服务。
3. 点击「新建课程」，输入课程名并按回车。打开材料，拖入课件，核对识别结果后就能进行快速练习。

> 默认使用演示模式。首页示例题和本地模板可以体验操作，模板题不适合用于评估真实成绩。正式组卷前请配置模型。

macOS 和 Linux 用户可在源码根目录创建 Python 虚拟环境后启动本地服务。免安装包仅支持 Windows x64。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ./services/api
cd services/api
python -m app.local_server
```

## 模型配置

把根目录的 `.env.example` 复制为 `.env`，填入你使用的 OpenAI 兼容服务配置并重启。以下是示例，密钥和模型名需要自行填写。

```dotenv
MODEL_PROVIDER=openai-compatible
MODEL_BASE_URL=https://api.openai.com/v1
MODEL_API_KEY=
MODEL_NAME=
MODEL_PROVIDER_LABEL=OpenAI
MODEL_DATA_EXTERNAL=true
```

点击右上角模型状态可查看说明。「测试连接」只查询服务的模型列表，不发送课件、不调用出题接口。部分兼容服务未提供列表接口，需另行核实模型名称。

**数据流向**　OCR、快速练习与作答记录均在本机处理。使用外部模型组卷时，相关材料片段与出题要求会发给指定服务，可能产生费用。请核对服务商及材料授权，保留外部处理提示。不要分享 `.env`。

## 从课件到试卷

![多格式材料导入和原文核对](docs/images/course.webp)

- **多份材料一起用**　支持 PPTX、PDF、DOCX、PNG、JPG、JPEG、WebP。同名文件重传会生成新版本，低置信度 OCR 内容留待确认。
- **按老师划定的范围复习**　输入「第1章至第3章、第5章」可预览章节编号。范围只用于筛选材料。建议逐条核对重点及对应来源。
- **核对答案依据**　组卷校验选项数量、分值、引用及部分数字、数学符号和否定关系。题干和解析支持带定界符的 LaTeX 公式。自动校验无法保证语义正确，发现疑题可举报并选择排除分数。
- **看懂分数**　分开展示自动评分、量表自评、待复核分值。未复核的题目暂不计入已评分母。

<details>
<summary>查看快速练习界面</summary>

![快速练习，回忆后核对原文](docs/images/memory.webp)

</details>

## 常见问题

**没有 API Key 能用吗？** 可以直接使用导入、离线 OCR、重点整理和快速练习。仅解析时可将 `MODEL_PROVIDER` 设为 `unavailable`。

**组卷提示重复或证据不足怎么办？** 先缩小题量，检查选中的重点和材料覆盖情况。演示模式只能组合已有片段，相同材料会很快耗尽可用题目。

**如何备份或换电脑？** 先关闭服务，把完整的 `data/` 目录复制到备份位置。换电脑后重新运行安装脚本，在关停状态下恢复数据目录。若设置过 `DATA_DIR`，请以启动窗口显示的位置为准。浏览器中尚未同步的草稿不在此备份内。

**玻璃效果为什么有差异？** 界面参考 [Liquid Glass UI](https://liquidglass.onemorethink.dev/docs)。使用圆角边缘法线、折射率和 SVG 位移贴图采样实际背景，结合背景模糊、指针高光和选中态滑动。推荐 Chromium 或 Edge。其他浏览器可能仅显示磨砂效果。支持系统减少动态效果偏好。

## 本机 OCR 说明

- 依赖（已写入 `services/api/pyproject.toml`）：`rapidocr`、`onnxruntime`、`pypdfium2`、`pillow`。
- RapidOCR 的 wheel 自带检测 / 识别模型文件，安装完成后识别过程无需联网。
- 识别策略偏保守：空白图、极低置信度或纯符号结果不会通过；长边过小的图片会先放大，暗底截图会尝试反相与对比度增强后再识别。
- 复杂数学公式、手写内容、严重模糊或严重倾斜的图片仍可能识别不全，会标记为「待确认」，建议对照原课件补充；升级识别能力后，可在材料卡片上点击「用本机 OCR 重新解析」重跑旧材料。
- 本机 OCR 本身不调用任何大模型；只有在生成模拟卷时，系统才会把本课程确认过的材料片段发送给你在 `.env` 中配置的模型服务（上传前会显示外部处理说明）。

## 数据放在哪里

课程数据默认保存在仓库根目录的 `data/` 中，可在 `.env` 中设置 `DATA_DIR`。

- `data/practice.db`：SQLite 数据库（课程、材料解析、蓝图、重点、模拟卷、作答记录等）。
- `data/uploads/`：上传的原始课件与图片文件。

## 分享给其他人

- 直接把仓库克隆或打包分享给对方，对方第一次双击 `首次安装.bat`，之后双击 `启动期末练场.bat` 即可。
- 如果要带着现有课程数据一起分享，再复制 `data/` 目录。**不要分享 `.env`**（里面可能有模型 API Key）；让对方复制 `.env.example` 为 `.env` 并填写自己的模型配置。
- 不配置模型也能启动、上传、OCR 解析课件和浏览材料；生成模拟卷需要接入模型服务。

### 手动安装（可选）

使用 Python 3.12 至 3.14。

```powershell
cd services\api
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

> 只有从旧版 PostgreSQL 迁移历史数据时，才需要额外安装 `psycopg`：`.\.venv\Scripts\python.exe -m pip install -e ".[legacy-migration]"`。

## 从源码重新构建前端（维护者可选）

运行时直接使用 `services/api/app/static` 里的预构建静态页面，不需要 Node。修改了 `apps/web` 源码后，需要 Node 22 + pnpm，或直接使用现有依赖目录：

```powershell
.\scripts\build_static_frontend.ps1
```

## 自动验证命令

在后端开发环境中安装测试依赖并验证。

```powershell
cd services\api
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m pytest -q
```

在前端开发环境运行单测和浏览器测试。以下浏览器测试需要已安装 Edge。

```powershell
cd apps\web
pnpm install --frozen-lockfile
pnpm test
pnpm exec playwright install chromium
pnpm test:e2e
```

## 常用配置

在 `.env` 中可配置：

- `HOST` / `PORT`：监听地址与端口，默认 `127.0.0.1:3000`。
- `OPEN_BROWSER`：启动时是否自动打开浏览器，默认 `true`。
- `DATA_DIR`：本地数据目录。
- `MODEL_*`：模型服务（`openai-compatible` 需要 `MODEL_BASE_URL`、`MODEL_API_KEY`、`MODEL_NAME` 等）。

完整示例见 `.env.example`。不要提交或分享含密钥的 `.env`。

## 旧版架构说明

`infra/` 与旧 PostgreSQL / Redis / S3 代码只作为历史开发资料保留，便携版本运行时不会连接它们。

## 许可证

[MIT](LICENSE) · [图标与公式渲染许可](docs/third-party-notices.md)