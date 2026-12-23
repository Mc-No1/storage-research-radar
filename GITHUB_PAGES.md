# GitHub Pages 免费移动端部署指南

通过 **GitHub Actions + GitHub Pages** 实现免费托管：无需自购服务器、无需电脑常开、手机浏览器打开即可随时查阅（并可“添加到主屏幕”当 App 使用）。

## 已完成的项目适配

1. **静态快照导出 CLI**（[radar/exporter.py](radar/exporter.py)、[server.py](server.py)）：
   - `python server.py --export-static dist/pages`：导出前端静态文件（`index.html`、`tokens.css`、`style.css`、`app.js`、`.nojekyll`）与预处理 JSON（`data/status.json`、`data/categories.json`、`data/items.json`）。
   - `python server.py --checkpoint`：将 SQLite WAL 日志合并回主库文件，便于安全提交 `data/radar.sqlite3`。
2. **前端双模式自动切换**（[web/app.js](web/app.js)、[web/index.html](web/index.html)）：
   - 本地/Docker 动态服务打开时仍走 `/api/*`。
   - 静态快照模式（`index.html` 含 `<meta name="radar-mode" content="static">`）直接读取 `./data/*.json`，不发 `/api/*` 请求（控制台零 404），完整复刻正交筛选、关键词搜索、排序、收藏、分页与来源健康弹窗。
   - 页面资源改为相对路径 `./`，兼容 `https://<username>.github.io/<repo>/` 子路径。
3. **每日自动更新工作流**（[.github/workflows/daily.yml](.github/workflows/daily.yml)）：
   - 每日 `00:00 UTC`（北京时间 `08:00`）自动执行增量采集、WAL 合并、健康汇总（写入 Actions Summary）、提交更新后的 `data/radar.sqlite3`（带 `[skip ci]` 防死循环）并部署 GitHub Pages。
   - 推送代码到 `main`/`master` 时仅重建并部署静态快照，不重复抓取外部源。
   - 生产环境默认强制 `RADAR_ALLOW_BENCHMARK_NET=0` 与 `RADAR_DISABLE_SCHEDULE=1`。
4. **`.gitignore` 调整**：放行纯公开情报数据库 `data/radar.sqlite3`（用于跨日增量保留），继续忽略 `data/backups/`、`*-wal`、`*-shm`、`dist/`、`*.zip`、`.env`。

## 上线步骤（约 5 分钟）

1. 在 GitHub 新建一个 **Public（公开）** 仓库（GitHub Free 的 Pages 与不限分钟数标准 Actions runner 面向公开仓库免费）。
2. 在项目根目录初始化并推送代码与当前历史数据库：
   ```bash
   git init -b main
   git add .
   git commit -m "feat: storage research radar v3.3 with GitHub Pages support"
   git remote add origin https://github.com/<你的用户名>/<仓库名>.git
   git push -u origin main
   ```
   > 推送前请先用 `git status` 确认不包含 `.env`、`data/backups/`、`*.zip`。
3. 打开仓库 **Settings → Pages → Build and deployment**：
   - 将 **Source** 改为 **GitHub Actions**。
4. 打开仓库 **Actions → Daily Refresh & Deploy GitHub Pages**：
   - 点击 **Run workflow** 手动触发一次，检查：
     - **Summary** 中的 `Sources OK: X/24` 汇总；
     - **deploy** 任务完成后给出的 `https://<你的用户名>.github.io/<仓库名>/` 链接。
5. 手机浏览器打开该链接：
   - **iOS Safari**：点底部分享按钮 → **添加到主屏幕**。
   - **Android Chrome / Edge**：点右上角菜单 → **添加到主屏幕 / 安装应用**。

## 重要说明与已知限制

- **海外 runner 抓国内站点可达性**：GitHub Actions 位于海外机房，部分国内政府或行业站点（如 `gov.cn`、`miit.gov.cn`、`openstd.samr.gov.cn`、`nea.gov.cn`、`cnesa.org.cn`）可能出现超时或 `403`。工作流会保留既有历史数据并在 Actions Summary 中列出失败源，**不会清空历史库**。如遇个别国内源持续失败，可在本地偶尔跑 `python server.py --refresh && python server.py --checkpoint` 后 `git push` 补齐。
- **60 天无活动自动暂停**：GitHub 文档说明公开仓库连续 60 天无活动会自动暂停 scheduled workflow；每日数据提交 `[skip ci]` 会持续产生仓库活动，若长期无新数据导致暂停，到 Actions 页面点 **Enable workflow** 即可恢复。
- **容量与配额（`docs.github.com`）**：GitHub Pages 站点硬上限 `1 GB`、月软带宽 `100 GB`、单次部署超时 `10` 分钟。当前 `data/radar.sqlite3` 约 `1 MB`，静态 JSON 导出远小于配额。
- **收藏仅存本机浏览器**：`localStorage` 收藏按浏览器/设备独立保存，不跨设备云同步。
- **版本说明**：本静态导出模式下不支持在线触发采集（`/api/refresh`），仅展示最近一次 Actions 发布的静态快照。
