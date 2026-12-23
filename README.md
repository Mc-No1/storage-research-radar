# 储能研究雷达 v2.0（Energy Storage Research Radar）

面向储能科研人员、工程师、产业研究人员与政策关注者的跨技术路线、跨信息类型每日更新情报平台。基于**Python 3.10+ 标准库（零第三方依赖）+ SQLite WAL + 原生响应式静态前端**构建。

> **重要来源声明**：本项目基于 `储能研究雷达_可运行重建版_非原站源码_20261223.zip` 升级重构，**并非** ChatGPT Sites 原站（`https://storage-research-radar.hillyeasel2.chatgpt.site/`）的官方源码导出，也不包含原站历史数据库或部署密钥。

## 核心特性

1. **四大资讯板块独立正交**：`科研进展`、`市场报告`、`政策文件`、`产业动态` 始终保留独立入口。**点击任意板块入口自动清除技术筛选**，彻底根治此前“切到政策/产业/报告后板块被清空”的回归问题。
2. **严格锂电二级分类**：可展开的“锂电池”技术树严格区分 **全固态锂电池** 与 **非全固态锂电池**（半固态、准固态、凝胶、液态锂硫等绝不误入全固态）；固态程度模糊条目显式标注 **“全固态未确认”**；非锂固态电池独立归入 **“其他固态电池”**。
3. **20 个独立真实连接器**：覆盖 Crossref（已修复未来日期/无关词 bug）、OpenAlex、Europe PMC、Joule、Nature Energy、中国政府网官方 JSON、国家发改委（含文号与政策解读）、国家能源局（政策/产业智能分流）、欧盟能源总司、美国联邦公报 DOE/FERC、IRENA、DOE OSTI 国家实验室、Ember、IEA（403 监控）、CNESA 项目与企业动态、Energy-Storage.news、PV Magazine、Utility Dive。
4. **可追溯与防伪造日期**：区分 `published_at` / `event_at` / `updated_at` / `fetched_at`；保留 `day`/`month`/`year`/`unknown` 精度与 `date_evidence`；禁用抓取时间或 Crossref `created` 冒充发布日。
5. **每日北京时间 08:00 持久化调度与故障容错**：`scheduler_state` 持久化防重启重复触发，支持失败源延迟重试、分源异常隔离、互斥锁、历史数据零清除、分层去重（DOI > URL > 公文字号 > 同标题同日）与 SQLite 在线备份恢复。

## 快速启动

需要 **Python 3.10+**，**零第三方包依赖**（Windows 无需额外安装 `tzdata`）。

### Windows PowerShell
```powershell
$env:RADAR_ADMIN_TOKEN = 'replace-with-a-long-random-token'
# 若本地开启了 TUN/Fake-IP 代理（198.18.0.0/15 / 2001:2::/48），开发调试可设：
# $env:RADAR_ALLOW_BENCHMARK_NET = '1'
python server.py
# 访问 http://localhost:8080/
```

### macOS / Linux
```bash
export RADAR_ADMIN_TOKEN='replace-with-a-long-random-token'
python3 server.py
# 访问 http://localhost:8080/
```

## 常用 CLI 操作

```bash
# 执行首次真实历史回填采集
python server.py --backfill

# 执行一次增量日常采集（也可仅指定部分 source_id）
python server.py --refresh
python server.py --refresh --sources gov_cn_json,cnesa_projects

# 查看当前库与 20 个来源健康状态 JSON
python server.py --status

# 执行 SQLite 在线热备份（保存至 data/backups/）
python server.py --backup

# 运行全部自动化单元与集成测试
python -m unittest discover -s tests -v
```

## 管理接口（需要 `X-Admin-Token`）

```bash
# 手动触发采集（并发时返回 HTTP 409）
curl -X POST http://localhost:8080/api/refresh \
  -H "X-Admin-Token: $RADAR_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"batch":"daily"}'

# 触发在线安全备份
curl -X POST http://localhost:8080/api/backup \
  -H "X-Admin-Token: $RADAR_ADMIN_TOKEN"
```

公开只读接口：`GET /api/health`、`GET /api/categories`、`GET /api/items`（支持 `kind`、`tech`、`region`、`sort=published|fetched`、`q`、`ids`、`limit`、`offset`）、`GET /api/status`、`GET /api/sources`。

## 定时更新配置（防双触发原则）

**只保留一个主调度入口：**
- **方案 A（推荐，常驻服务器/Docker）**：保持 `RADAR_DISABLE_SCHEDULE=0`（默认），内置调度器每日北京时间 `08:00` 自动执行，并持久化状态至 SQLite `scheduler_state` 表。
- **方案 B（无常驻平台 / 外部调度）**：设置 `RADAR_DISABLE_SCHEDULE=1` 关闭内置定时器，改用 `.github/workflows/daily.yml`（`0 0 * * *` UTC = 08:00 CST）或系统 crontab 调用 `POST /api/refresh`。

## Docker 部署

```bash
cp .env.example .env
# 编辑 .env，设置强随机 RADAR_ADMIN_TOKEN（生产环境保持 RADAR_ALLOW_BENCHMARK_NET=0）
docker compose up -d --build
```

持久化卷 `radar-data` 挂载于 `/app/data`，包含 `radar.sqlite3` 与 `backups/`。

## 备份与回滚

1. **备份**：`python server.py --backup` 或 `POST /api/backup`，调用 SQLite 原生在线 Backup API 生成一致性快照。
2. **回滚**：停止服务后，将目标备份覆盖 `data/radar.sqlite3` 并删除旧 `radar.sqlite3-wal`、`radar.sqlite3-shm` 文件后重启服务。
3. **从旧基线 v1 数据库升级**：直接启动 v2.0 即可；`radar/storage.py:setup()` 会自动执行无损 `ALTER TABLE` 迁移并回填 `item_tech_tags` 与 `item_sources`，**不清空任何历史记录**。

## 故障排查

- **全部来源报 `ssrf_blocked` 且解析为 `198.18.x.x` 或 `2001:2::x`**：说明本地使用了 TUN/Fake-IP 代理。仅在本地开发调试时设置 `RADAR_ALLOW_BENCHMARK_NET=1`；公网生产服务器务必保持 `0`。
- **个别来源报 `access_denied` (HTTP 403)**：表示目标站点存在 WAF/反爬限制（如 IEA、Nature Energy 偶发 Client Challenge）。系统会诚实记录状态并保留历史记录，不阻塞其余来源。
- **某板块显示“当前组合筛选无匹配结果”**：说明当前技术标签过窄，点击卡片内“查看全部 XX”或“重置筛选”即可恢复。

## 交付文档索引

- [AUDIT_REPORT.md](AUDIT_REPORT.md) — 基线审计及缺陷复现报告
- [SOURCES.md](SOURCES.md) — 20 个真实信息源清单、验证状态与限制
- [TAXONOMY.md](TAXONOMY.md) — 正交分类与严格判定规范
- [TEST_REPORT.md](TEST_REPORT.md) — 自动化测试、真实采集与双端 E2E 验收报告
- [CHANGELOG.md](CHANGELOG.md) — 与 v0.1 重建基线的变更对比
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — 已知问题、受限源与未验证项
