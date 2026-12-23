# 储能研究雷达｜版本变更记录（CHANGELOG.md）

## v3.3.0（2026-12-23）— GitHub Actions + GitHub Pages 免费移动端静态快照模式

- **静态快照导出与 WAL 合并**：
  - 新增 `radar/exporter.py`，并抽取 `radar/storage.py:build_categories_payload()` / `export_all_items()` / `checkpoint_db()` 供动态服务与静态导出共用。
  - `server.py` 新增 `--export-static <dir>` 与 `--checkpoint` CLI 参数，一键输出 `index.html`（注入 `<meta name="radar-mode" content="static">`）、`tokens.css`、`style.css`、`app.js`、`.nojekyll` 及 `data/status.json`、`data/categories.json`、`data/items.json`。
- **前端双模式与子路径兼容**：
  - `web/index.html` 资源引用统一改为相对路径 `./`，兼容 `https://<user>.github.io/<repo>/` 子路径部署；补充内联 SVG favicon（消除 `/favicon.ico` 404）。
  - `web/app.js` 新增静态快照模式（零 `/api/*` 请求泄漏），完整复刻正交筛选、交叉计数、关键词搜索、排序、收藏、分页与来源健康弹窗；侧栏与页脚诚实标注“Pages 快照”与导出更新时间。
- **自动化部署与文档**：
  - 新增 `.github/workflows/daily.yml`（替换原面向外部 `RADAR_URL` 的 webhook 触发脚本；如需自建公网后端 webhook 可从 `v3.2` 归档取回）：每日 `00:00 UTC`（北京时间 `08:00`）增量采集、WAL checkpoint、健康汇总写入 `$GITHUB_STEP_SUMMARY`、提交更新后的 `data/radar.sqlite3`（带 `[skip ci]`）并部署 GitHub Pages；`push` 到 `main`/`master` 时仅重建发布现有快照。
  - 更新 `.gitignore` 放行纯公开情报数据库 `data/radar.sqlite3`，继续忽略 `data/backups/`、`*-wal`、`*-shm`、`dist/`、`*.zip`、`.env`。
  - 新增 `GITHUB_PAGES.md` 上线指南与 `tests/test_static_export.py`（单元测试 **20/20 OK**）。

## v3.2.0（2026-12-23）— 实证审计缺陷清零 + 4 个免费 S0/S1 权威源扩充（24/24 全绿）

依据 `empirical-web-research` 实证审计结果完成全部 6 项修复与 4 个新源接入（在线备份：`data/backups/radar_20261223_093627.sqlite3`）：

- **数据清洗与分类精度修复**：
  - `radar/taxonomy.py`：统一归一化 Unicode 连字符（`\u2010`–`\u2015`、`−`）修复 `All‐Solid‐State` 漏标（`li-all-solid`: `21 → 22`）；排查 `non-lithium`/`非锂` 与企业财报/电池护照/锂硫误标，`solid_state_status='unverified'` 从 `15` 精确收窄至 `8` 篇真正模棱两可的固态电池论文。
  - 新增 `is_noise_item()` 过滤快递包装、纯钙钛矿太阳能电池、无储能语境电网频率扰动及 `Correction`/`Corrigendum` 勘误，清除历史噪声 **5 条** + arXiv 非储能论文 **2 条**。
  - `radar/storage.py`：新增 `strip_doc_suffix()` 与 ±20 天政策标题跨栏目/跨部委去重（合并重复政策 **4 条**，如 `发改能源〔2026〕1565号` 3→1、`发改办体改〔2026〕715号` 2→1，所有来源 URL 保留至 `item_sources`）；强制 `http://www.nea.gov.cn/` 规范化为 `https://`（修复 **1 条**）；`upsert_item()` 支持在重复记录携带更高精度已核验日期（如 `month → day`）时自动升级。
  - 历史日期回填：全量重抓升级 **`Energy-Storage.news` 300 条 + `PV Magazine` 3 条 + `Utility Dive` 1 条** 至日精度（产业动态日精度 `13/317 → 317/317`，100%）；修复 `Ember` `China Energy Transition Review 2026` 缺失日期（`2026-09-08`），实现全库 **`494 / 494`（100.0%）** 日期已核验。
  - 诚实更名：`oecd_iea_reports` 更名为 **`OECD · 官方能源报告(DOI API 10.1787)`**（注：`10.1787` 为 OECD 前缀，IEA 直连 API 需付费令牌），清理旧 `source_runs` 残留 1 条。
- **新增 4 个免费 S0/S1 权威数据源（20 → 24 源，24/24 OK）**：
  - `miit_policies`（**S0**，工信部官方 JSON 检索 API `search-front-server`）：新增 **4 条**（含《新型储能制造业高质量发展行动方案》及官方解读）。
  - `samr_standards`（**S0**，国家标准全文公开系统 `openstd.samr.gov.cn`）：新增 **12 项** 储能/固态电池国家标准（含 `GB/T 48093.1-2026`、`GB/Z 214-2026`、`GB/T 48213-2026`、`GB/T 48211-2026`、`GB/T 48393-2026`，精确解析未来实施日期）。
  - `arxiv_rss`（**S1**，arXiv 官方每日 RSS `cond-mat.mtrl-sci` + `physics.chem-ph`）：收窄相关性过滤后保留 **2 篇** 高相关预印本。
  - `eia_today_rss`（**S0**，U.S. EIA `todayinenergy.xml` 官方简报 RSS）：实测 200 OK（21 篇候选，排除纯天然气储气简报，当前窗口 0 篇电力/电池储能）。
- **验证与打包**：单元测试扩充至 **19/19 OK**；数据库最终 **`494 条`**（研究论文 **113** · 市场报告 **16** · 政策文件 **48** · 产业动态 **317**）。

## v3.1.0（2026-12-23）— Taste Skill 2.6 `inline` 情报台账与单色秩序重构

- 严格遵循 `design-taste-frontend`（Taste Skill 2.6 `dashboard` + `inline` 方向与 `subskills/workspace/SKILL.md`）重构前端：
  - **去模板化视觉体系（`web/tokens.css`）**：重构为哑光纸面（浅色 `#f8f8f6`）/ 深灰岩（深色 `#111211`）+ 单一矿石松青强调色（`#145345` / `#6eb8a3`）；彻底移除彩色胶囊徽章、4 格彩色图标方块、阴影悬浮卡片与发光绿点。
  - **紧凑范围与占比条**：以单行可点击分布条 + 3px 连续分段比例条替代占高的 4 格 KPI 卡片，桌面端（`1440×900`）首屏直出 7 条情报，手机端（`390×844`）首屏直出 4 条情报且滚动高度缩减约 21%（`6017px → 4755px`）。
  - **行内证据抽屉（`inline`）**：新增 `详情` 原地展开抽屉，展示完整摘要、发布日期核验精度、收录时间、来源机构、全部技术分类与原文/PDF 链接；`收起详情` 自动将键盘焦点归还至对应 `详情` 按钮。
  - **导航与移动端优化**：将侧栏 `全部技术` 移至 `锂电池` 折叠树上方；移动端默认折叠次级筛选面板（`Escape` 收起并回焦），板块切换条在 `390px` 与 `320px` 下使用精简短标签单行完整展示，无横向裁剪。
  - **验证结果**：`look.mjs` 5 视口（`1440/1024/768/390/320`）零报错；Headless Chrome E2E 验证 `详情` 展开、回焦、`全固态锂电` × `政策文件` 不重置交叉筛选及深色模式切换全部通过。

## v3.0.0（2026-12-23）— shadcn/ui New York × Bento 工作台重构（design-system + ui-styling + ui-ux-pro-max）

- 按用户新配置的 ClaudeKit UI 套件完整重构：
  - 新增 `web/tokens.css`（三层 Token 架构：Primitive → Semantic → Component，完整 OKLCH 浅色/深色变量体系），并在 `radar/app.py` 注册 `/tokens.css` 静态路由。
  - 重建 `web/index.html`、`web/style.css`、`web/app.js` 为现代 shadcn/ui Bento 情报工作台：左侧固定 Sidebar（内容板块 + 锂电池可展开树 + 底部 `20/20` 健康卡）、顶部毛玻璃 Command 搜索框（支持 `⌘K`/`Ctrl+K`）、4 格可点击 Bento 板块概览卡（带占比细条）、2 列等高资讯卡片网格。
  - 保留并强化正交不重置筛选（左侧与顶部/Bento 任意组合，实时交叉计数）。
  - 通过 Chrome Headless 真实截图审查并修复 3 个细节：`[hidden] { display: none !important; }`（修复默认误显“清除筛选”按钮）、剥离 Crossref 摘要前缀 `Abstract `、去重容量文本 `1.6GWh / 1.6 GWh` 及移动端 `2×2`+`3 等分` 规整布局。

## v2.4.0（2026-12-23）— 双向交叉不重置筛选 + Architectural Marine 建筑级 UI

- **彻底修复筛选重置痛点**：
  - 后端 `/api/categories`（`radar/storage.py` + `radar/app.py`）新增 `by_tech_by_kind` 与 `by_kind_by_tech` 双向交叉计数。
  - 前端点击顶部板块时**保留左侧已选技术路线**，点击左侧技术时**保留顶部已选板块**，两侧角标实时更新真实交集计数（为 0 自动淡化）；交集为 0 时提供一键 `显示全部XX` 按钮。
- **依据 `gemini-frontend-design` 与 `mckinsey/DESIGN.md` 重塑高级感**：
  - 跳出米黄/冷白套路，升级为 **深海午夜墨蓝 `#051c2c` + 纯白建筑画布 + 钴蓝 `#1a4cd6`**（另支持 **Deep Marine Midnight** 深色模式）。
  - 严格 3 阶正文字号（`18px` / `14px` / `13px`，零 `< 13px` 小字）、零装饰性彩色圆点与胶囊徽章、锐利建筑感底线导航指示与 `2px` 刊头墨线。

## v2.3.0（2026-12-23）— 顶级配色重塑：Anthropic 暖象牙纸 × Linear 曜石钛黑双主题

- 彻底剔除冷死白 + 默认超链接蓝 + Tailwind 彩虹色点，提取自本地 `awesome-design-md`（Anthropic、Palantir、Linear）：
  - 默认浅色：**暖象牙纸**（`#faf9f5`）、**柔燕麦控件**（`#f1efe6`）、**炭黑墨色**（`#141413`）、**矿物松绿点缀**（`#2b5945`）与低饱和矿物四色小圆点（松绿/灰黛/熟赭/石墨）。
  - 一键切换深色：**曜石钛黑**（`#0a0b0d`）、**石墨钛控件**（`#15171b`）、**柔和钛白**（`#ecece8`）、**冷杉松绿**（`#8fbca6`），偏好持久化至 `localStorage`。
- 刊头标题引入系统衬线字体混排（零外网 CDN），增强出版级研究智库质感。

## v2.2.0（2026-12-23）— 极致减法：Apple Newsroom 极简编辑风重构

针对“高级感不够、字很多不够简洁”的用户反馈，彻底重做信息密度与视觉层级：
- 砍掉双重粘性顶栏、宣传式大 Hero、冗余说明文案与彩虹标签噪声。
- 改为单一 `54px` 毛玻璃顶栏 + Apple Segmented 分段胶囊（`全部` / `科研` / `报告` / `政策` / `产业`）+ 右侧极简 `20/20` 状态圆点。
- 纯白大画布 + 无边框左侧导航轨 + 发丝底线列表（零嵌套卡片框、零阴影），仅保留 `6px` 板块色点与关键警示旗标（`全固态未确认`/`征求意见稿`/`预印本`/`招标`/`投运`）。
- 刊头直出首屏资讯；摘要精简至 2 行、底栏仅保留核心来源/日期/关键参数与无边框书签 SVG（收录时间仅在按最近收录排序时展示）。

## v2.1.0（2026-12-23）— Apple 极简编辑风 UI 重设计（ui-ux-pro-max + apple/DESIGN.md）

- 新增项目设计规范 [DESIGN.md](DESIGN.md)：融合 `awesome-design-md/apple/DESIGN.md` 与 `ui-ux-pro-max`（Minimalism & Swiss Style）。
- 全站重绘 `web/index.html`、`web/style.css`、`web/app.js`：
  - 顶部双层毛玻璃导航：深黑超细 `global-nav`（直出 4 大独立板块入口）+ 浅灰毛玻璃 `sub-nav-frosted`（实时健康圆点与更新时钟）。
  - 去除所有装饰渐变、浮空光晕圆圈与沉重深蓝侧栏；以 `#ffffff` 纯白 Hero 与 `#f5f5f7` 羊皮纸工作区色差天然分区。
  - 单一核心交互色 Action Blue `#0066cc`、Apple Tight 显示排版、18px 圆角零阴影发丝边框卡片、Pill 胶囊搜索框。
  - 全站结构图标升级为统一 `1.75px` 线性内联 SVG（零 emoji 图标），完善 `:focus-visible` 焦点环、`aria-pressed`、`role="status"` 与 `prefers-reduced-motion` 支持。
  - 100% 保留原有正交筛选逻辑、全部 DOM ID、CSP 安全策略（零外网字体 CDN）与 API 兼容。

## v2.0.1（2026-12-23）— 修复 2 个受反爬拦截的数据源，达成 20/20 全绿健康

- 将触发 Fastly `Client Challenge` 的 `nature_energy_rss` 升级为 `nature_energy`（官方 Crossref Journal ISSN `2058-7546` API），实测新增 3 条、去重 2 条。
- 将持续返回 HTTP 403 的 `iea_reports` 升级为 `oecd_iea_reports`（OECD/IEA 官方 Crossref Prefix `10.1787` API），实测新增 4 条官方报告元数据。
- 在 `radar/storage.py` 新增 `prune_stale_source_runs()`，并在 `radar/pipeline.py` 自动清理已下线旧连接器的残留 `source_runs` 记录（绝不删除 `items` 历史数据）。
- 实测 `GET /api/status` 返回 **20/20 OK（0 FAIL）**，总计 **485 条**（日期已核验 **484 条**）；单元测试增至 **17/17 PASS**。

## v2.0.0（2026-12-23）— 全链路重构升级与真实数据源修复

相对基线 `StorageResearchRadar_rebuild_20261223`（v0.1 重建版）的核心变更：

### 致命缺陷修复
1. **修复 Windows 启动崩溃**：`radar/config.py` 对 `ZoneInfo('Asia/Shanghai')` 增加 `timezone(timedelta(hours=8))` 回退，无需 `tzdata` 即可启动。
2. **修复 Crossref 返回未来异常日期与无关论文**：改用 `sort=relevance` + `from-pub-date,until-pub-date,type:journal-article`，严禁使用 `created` 冒充 `published_at`，保留精确日期精度。
3. **修复中国政府网空 HTML 返回 0 条**：改抓官方 `https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json`，保留 `DOCRELPUBTIME`。
4. **修复国家能源局类型混淆与日期丢失**：自动将政策通知/征求意见稿与产业/装机统计公告分流，抽取列表及详情页 `<meta name="publishdate">`。
5. **修复国家发改委覆盖狭窄与文号缺失**：扩展至 `xxgk/zcfb/tz/`、`ghxwj/`、`xwdt/tzgg/`、`xxgk/jd/jd/`，读取 `PubDate` 并修复公文字号正则（完整提取如 `发改办能源〔2026〕814号`）。
6. **修复 SQLite 连接句柄泄漏**：`radar/storage.py` 使用 `@contextlib.contextmanager` 确保每次数据库操作均 commit/rollback 并 `close()`，消除 Windows `WinError 32` 与 FD 泄漏。
7. **修复前端跨维度过滤清空政策/产业/报告板块**：点击内容板块入口自动清除技术筛选；增加组合筛选 0 结果智能提示与一键回退；修复 `YYYY-MM` 日期格式化 `Invalid Date`；修复加载更多闪屏清空已有卡片。

### 架构与功能升级
- 模块化拆分：`radar/config.py`、`taxonomy.py`、`http_client.py`、`storage.py`、`connectors/`、`pipeline.py`、`scheduler.py`、`app.py`。
- 正交数据模型：新增 `item_tech_tags` 多标签表、`item_sources` 多出处聚合表、`schema_migrations` 版本迁移表、`scheduler_state` 持久化调度表；支持 v1 旧基线 SQLite 无损升级与在线备份/恢复。
- 四类资讯扩展至 **20 个独立真实连接器**（科研 5、政策 5、市场报告 4 含 IEA 403 监控、产业动态 6）。
- 安全加固：SSRF 校验（支持开发期 `RADAR_ALLOW_BENCHMARK_NET=1` 显式放行 TUN Fake-IP）、响应体大小限制、重定向检查、CSP/XFO/nosniff/Referrer-Policy 响应头、`hmac.compare_digest` 鉴权、简易限速与 `LIKE ESCAPE '\\'`。
- 测试体系：新增 16 项自动化单元与集成测试（分类严格规则、去重、旧库迁移、备份回滚、故障注入、持久化调度、并发锁、API 与安全）。
