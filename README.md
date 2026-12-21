# 期末练场（Term Practice）· 本地单进程学习工作台

个人本地学习工作台：导入多份课件（PPT / PDF / Word / 图片截图），按考试蓝图整理可回溯的重点，生成整套模拟卷并作答复习。

当前版本是**便携单进程版**：不需要 Docker、PostgreSQL、Redis、S3 或 Node 运行时。前端静态页面、FastAPI 接口、SQLite 数据库和后台任务都在同一个进程、同一个端口里运行。

## 核心能力

- **多材料组合**：一门课可以同时导入多份 PPTX、PDF、DOCX，以及 PNG / JPG / JPEG / WebP 图片；同名重传会生成新版本并替换当前版。
- **本机离线 OCR**：基于 RapidOCR + ONNX Runtime，完全在本机运行，不上传图片到云端 OCR。支持：
  - 独立图片材料（截图、拍照笔记、扫描图）；
  - 扫描版 PDF 整页渲染 OCR（低文本页自动切换）；
  - PDF / PPTX / DOCX 内嵌图片 OCR，并忽略装饰性小图标；
  - PPTX 图表标题、类别、系列名与数值提取为可引用文字。
- **解析质量可核对**：低置信度识别结果会保留为「待确认」缺口，不会直接混入出题材料；可人工补充确认，也可随时用当前解析器「重新解析」。
- **重点整理与模拟卷**：考试范围只用于筛选与排序，不作为知识内容来源；每道题与解析都带材料出处。
- **交卷后逐题解析**：作答结束后展示题干、选项对错、正确答案、你的作答、详细解析、评分说明与可展开的原文依据。
- **单用户本地模式**：无需账号、邮箱或登录；所有数据保存本机。

## 直接启动

1. 首次在新电脑使用：双击根目录的 `首次安装.bat`，等待创建 `.venv` 并安装 Python 依赖（仅这一步需要联网）。
2. 双击根目录的 `启动期末练场.bat`。
3. 程序会启动本地服务并自动打开浏览器：`http://localhost:3000`。
4. 关闭弹出的命令行窗口（或按 `Ctrl+C`）即可停止服务。

重复双击时，如果服务已经在运行，会直接打开已有地址，不会重复启动。

> 仓库已包含预构建前端（`services/api/app/static/`），普通使用者不需要安装 Node。如果 `.venv` 已随文件夹一起复制，可直接双击 `启动期末练场.bat`。

## 本机 OCR 说明

- 依赖（已写入 `services/api/pyproject.toml`）：`rapidocr`、`onnxruntime`、`pypdfium2`、`pillow`。
- RapidOCR 的 wheel 自带检测 / 识别模型文件，安装完成后识别过程无需联网。
- 识别策略偏保守：空白图、极低置信度或纯符号结果不会通过；长边过小的图片会先放大，暗底截图会尝试反相与对比度增强后再识别。
- 复杂数学公式、手写内容、严重模糊或严重倾斜的图片仍可能识别不全，会标记为「待确认」，建议对照原课件补充；升级识别能力后，可在材料卡片上点击「用本机 OCR 重新解析」重跑旧材料。
- 本机 OCR 本身不调用任何大模型；只有在生成模拟卷时，系统才会把本课程确认过的材料片段发送给你在 `.env` 中配置的模型服务（上传前会显示外部处理说明）。

## 数据放在哪里

所有个人数据都在本机 `app/data/`（默认位置，可在 `.env` 用 `DATA_DIR` 修改）：

- `data/practice.db`：SQLite 数据库（课程、材料解析、蓝图、重点、模拟卷、作答记录等）。
- `data/uploads/`：上传的原始课件与图片文件。

## 分享给其他人

- 直接把仓库克隆或打包分享给对方，对方第一次双击 `首次安装.bat`，之后双击 `启动期末练场.bat` 即可。
- 如果要带着现有课程数据一起分享，再复制 `data/` 目录。**不要分享 `.env`**（里面可能有模型 API Key）；让对方复制 `.env.example` 为 `.env` 并填写自己的模型配置。
- 不配置模型也能启动、上传、OCR 解析课件和浏览材料；生成模拟卷需要接入模型服务。

### 手动安装（可选）

需要 Python 3.12+：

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

后端：

```powershell
cd services\api
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m pytest -q
```

前端：

```powershell
cd apps\web
.\node_modules\.bin\vitest.cmd run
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

[MIT](LICENSE)