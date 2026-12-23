# 维护 Windows 免安装版与产品官网

## Windows x64

请使用干净的仓库副本、已安装 pip 的 Python 3.12–3.14、Git 与 Windows 自带的 .NET Framework 4.x 编译器。若修改了前端，先在 apps/web 安装锁定的依赖，再从仓库根目录运行 `./scripts/build_static_frontend.ps1` 并将新静态资源加入 Git。构建脚本只会复制 Git 跟踪的服务端应用文件。

1. 核对 scripts/windows/Launcher.cs 中的版本、依赖清单、Python 下载地址和校验值。依赖清单对应 Windows x64 的 CPython 3.13。
2. 在仓库根目录运行 `python scripts/windows/package.py`。脚本将下载官方嵌入式运行时并验证 SHA-256，在新的临时目录安装二进制依赖并编译启动器，默认拒绝覆盖已有 ZIP。
3. 从 dist 目录取出完整 ZIP，解压到含中文的短路径。检查无个人 data、密钥、数据库和自建配置。双击启动，试用随包课件、截图 OCR、考试蓝图和错题重练。
4. 在 GitHub Release 上传 `Term-Practice-Windows-x64.zip`，校验 SHA-256 并注明签名状态。保持文件名稳定，官网和 README 使用 latest/download 链接。

## 官网

site 目录为自包含静态页面，无密钥和后台接口。运行 `python -m http.server 3439 --bind 127.0.0.1 --directory site` 后打开 http://127.0.0.1:3439/ 。更新配图时请使用示例课件和独立的数据目录。

- site/mark.svg 与 apps/web/public/mark.svg 共用同一标识。site/optics.js 从 apps/web/src/features/ui/refraction.ts 编译为 ES2020 模块。
- 发布前检查移动端横向溢出、五题全答、单独重练错题、视频播放、下载链接，以及海报和视频片尾的目标地址。
- 提交 site 后执行 `git subtree push --prefix=site origin gh-pages`。GitHub Pages 的发布源为 gh-pages 分支根目录。确认部署成功后再核对公网链接。
