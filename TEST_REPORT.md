# 储能研究雷达 v2.0｜测试与验收报告（TEST_REPORT.md）

- 执行时间：2026-12-23（CST, UTC+8）
- 执行环境：Windows / Python 3.13.12 / SQLite 3.50.4 / Node v26.13.1
- 结论总览：自动化单元测试、真实外网回填采集、去重幂等刷新、实时 HTTP API 端到端检验与 JS 语法检查**全部通过**；图形界面 Chrome 桌面/移动端点击验收因本机未开启 Chrome 远程调试（缺少 `DevToolsActivePort`）**未执行**；云端生产部署与 24 小时自然到点触发**未执行**。

## 一、自动化单元与集成测试（17/17 PASS）

命令：`python -m unittest discover -s tests -v`  
结果：`Ran 17 tests in 3.352s | OK`（新增 `test_prune_stale_source_runs_preserves_items` 验证清理已下线连接器状态绝不删除历史条目）

覆盖范围：
- `tests/test_taxonomy.py`：严格锂电全固态/非全固态/半固态/准固态/凝胶/全固态锂硫/液态锂硫/非锂固态钠镁/模糊固态（`unverified`）、政策状态（征求意见稿≠已生效）、项目阶段（计划建设≠投产）、发改委文号提取（含 `发改办能源〔2026〕814号`）、储能容量提取（含 `GWh`/`MWh`/`2,000MWh`/`1GW / 5,000MWh`）、日期精度与未来年份拦截。
- `tests/test_storage_and_migration.py`：DOI/URL/公文字号分层去重与多出处聚合、正交筛选不清空政策、`LIKE ESCAPE '\\'` 转义、日期排序（已核验优先/未核实置底）、v1 旧基线 SQLite 无损迁移、在线备份与删除后回滚恢复演练。
- `tests/test_pipeline_resilience.py`：403/超时/空 HTML 故障注入（HTTP 200 零候选必报 `parse_failed`、历史政策不丢失、正常源继续入库）、持久化调度防重启重复触发、并发锁拦截。
- `tests/test_api_and_security.py`：公开 API、安全响应头（CSP/XFO/nosniff）、未授权 403 拦截、备份接口、SSRF 防护（含 `RADAR_ALLOW_BENCHMARK_NET=1` 下依然拦截 `127.0.0.1`、`169.254.169.254`、`10.0.0.1`、`192.168.1.1`）。

## 二、真实外网全量回填与质量核验

1. **回填数据总量**：去重总计 **478 条**（`研究论文` 112、`市场报告` 12、`政策文件` 37、`产业动态` 317）；`date_quality='verified'` **477 条**，`'unverified'` **1 条**。
2. **技术多标签分布**（跨标签可重复计数）：`general` 317、`long-duration` 32、`flow` 29、`li-other` 24、`li-all-solid` 21、`electrochemical` 20、`physical` 19、`solar-storage` 9、`other-solid` 8、`hydrogen` 6。
3. **锂电二级分类全量审计**：`li-all-solid` 共 **21 条**，正则与人工抽检**零半固态、准固态、凝胶、非锂固态误入**；模糊固态锂电 **14 条**准确标记 `solid_state_status='unverified'`（前端显示“全固态未确认”）。
4. **重复增量刷新幂等验证**：
   - `gov_cn_json`：`cand=1121 ins=0 dup=9`（`success_zero_new`）
   - `cnesa_projects`：`cand=6 ins=0 dup=6`（`success_zero_new`）
   - `irena_publications`：`cand=32 ins=0 dup=3`（`success_zero_new`）
   - `nature_energy_rss`：复抓触发 `Client Challenge` 后准确记为 `access_denied`，保留首抓入库的 2 条记录。
5. **实测中发现并修复的真实 Bug（7 项）**：
   1. `DOC_NUMBER_RE` 漏“改”字导致 `发改办能源〔2026〕814号` 截断 → 已修复并补单测。
   2. `connect()` 未自动 `close()` 导致 Windows `WinError 32` 句柄泄漏 → 已改为 `@contextlib.contextmanager`。
   3. 本地 TUN Fake-IP（`198.18.0.0/15`, `2001:2::/48`）被 SSRF 误拦截 → 新增仅开发期显式 opt-in 的 `RADAR_ALLOW_BENCHMARK_NET=1`，生产仍严格拦截。
   4. `ndrc_policies` 全子列表失败时静默吞错 → 已修复为全失败时抛出真实异常。
   5. IRENA 对 `Accept-Language: zh-CN` 返回 403 → 已改为 `en-US,en;q=0.9`，实测恢复 200（32 个报告卡片）。
   6. `CAPACITY_RE` 将 `GWh/MWh` 截为 `GW/MW` 且截断千分位逗号（如 `2,000MWh`→`000MWh`）→ 已修复并重算修复 114 条存量记录（97 条单位 + 17 条千分位）。
   7. `parse_any_date` 提前命中 `Dec 2026` 将 RFC 2822 日期截断为月精度 → 已调整 RFC 2822 优先，并修复存量欧盟记录为 `2026-12-22`。

## 三、实时 HTTP API 端到端检验与前端静态校验

- `node --check web/app.js`：`exit=0`（零语法错误）。
- 本地服务 `http://127.0.0.1:8080/` 实测：
  - `GET /api/health` → `200`（含 CSP 与 `X-Content-Type-Options: nosniff`）
  - `GET /api/categories` → 四类计数 `研究论文=112, 市场报告=12, 政策文件=37, 产业动态=317`
  - 正交回归：`GET /api/items?kind=政策文件&tech=li-all-solid` → `total=0, kind_total=37`；清除 `tech` 后 `GET /api/items?kind=政策文件` → `total=37`
  - 搜索与排序：`q=储能` → 16 条，`q=solid-state` → 39 条；`sort=published` 首条 `2026-12-22`，`sort=fetched` 首条 `2026-12-22T17:49:48+00:00`
  - 静态资源 `/`、`app.js`、`style.css` 均 `200`；`POST /api/backup` 鉴权通过并生成 `radar_20261223_015140.sqlite3`；错误 Token 触发 `403`。

## 五、数据源出错修复复验（v2.0.1，2026-12-23 08:23 CST）

- `nature_energy`（Crossref ISSN `2058-7546`）：`ok=true | success_with_new_items | cand=25 ins=3 dup=2 (9381ms)`
- `oecd_iea_reports`（Crossref Prefix `10.1787`）：`ok=true | success_with_new_items | cand=24 ins=4 dup=0 (15697ms)`
- 自动清理 2 条已替换旧连接器 `source_runs` 残留记录，未删除任何 `items`。
- 实时 `GET http://127.0.0.1:8080/api/status` 返回：**TOTAL=485 | VERIFIED_DATES=484 | 产业动态=317, 市场报告=16, 政策文件=37, 研究论文=115 | HEALTH=20/20 OK, 0 FAIL**。

## 四、未执行 / 因外部条件受阻的验收项

1. **真实 Chrome 桌面端（1280×800）与移动端（390×844）图形界面点击验收**：**因外部条件受阻（未执行）**。原因：本机 Chrome 未开启远程调试，`%LOCALAPPDATA%\Google\Chrome\User Data\DevToolsActivePort` 不存在。用户醒来后在 Chrome 打开 `chrome://inspect/#remote-debugging` 开启远程调试即可立即补测。
2. **云端生产部署与 HTTPS 外网可访问地址**：**未执行**（本地无 `vercel`/`gh` CLI 与部署凭证）。
3. **每日北京时间 08:00 无人值守自然到点跨日触发**：**已实现未端到端验证**（调度逻辑与持久化防重触发单测通过，但未做 24 小时挂机实测）。

## 六、云端浏览器 UI 验收与未确认条目复核（2026-12-25）

- **执行环境**：Linux 云端环境 / Python 3.12 / SQLite / 静态快照模式（`python3 server.py --export-static dist/pages`，722 条记录，722 条日期已核验，34/34 来源正常）
- **自动化回归测试**：`node --check web/js/render.js web/js/main.js` 通过；`python3 -m unittest discover -s tests -q` **`Ran 39 tests | OK`**（新增中文 `锂离子`、演练关键词及 `实施意见`/`的意见`/`复函`/`通报` 单测）。
- **分类规则与一手来源核验**：
  - `solid_state_status='unverified'`：`27 → 11`（规则修复 10 条：9 条工信部锂离子电池政策 + 1 条火灾实战演练；Europe PMC/OpenAlex 摘要核验 6 篇：`10.1021/jacs.6c09270`、`10.1016/j.jpowsour.2026.240991`、`10.1021/acsami.4c05609` 确认 `confirmed_all_solid` / `li-all-solid`，`10.1016/j.cej.2026.182430`、`10.1002/aenm.71996`、`10.1016/j.jpowsour.2026.240892` 确认 `confirmed_non_all_solid` / `li-other`）。最终分布：`confirmed_all_solid=38`、`confirmed_non_all_solid=40`、`not_applicable=633`、`unverified=11`。
  - `policy_status='unknown'`：`16 → 8`（规则修复 6 条 + 核验来源补充 2 条：`interpretation` 1 条、`published` 1 条）。最终分布：`published=53`、`interpretation=20`、`consultation=7`、`effective=7`、`repealed=2`、`unknown=8`。
  - 所有人工核验变更均已将来源与证据写入 `items.extra_json.manual_verification`。
- **桌面端（`1440×900`）与移动端（`390×844`）浏览器验收**：
  - **首轮发现并修复真实回归 bug**：选中 `全固态锂电`（38）后点击侧边栏/顶部分类条/移动端下拉框切换 `政策文件`、`市场报告`、`产业动态` 未按 `TAXONOMY.md` 不变量自动清除 `state.category`，导致展示 0 条空状态。已于 `web/js/render.js` 与 `web/js/main.js` 修复。
  - **复测全绿**：
    - 桌面侧栏：`全固态锂电 (38)` → `政策文件 (97)` / `市场报告 (25)` / `产业动态 (383)` 均自动清除技术筛选。
    - 桌面顶部分类条：`全固态锂电 (38)` → `政策 (97)` 自动清除技术筛选。
    - 交叉筛选保留：`科研进展 (217)` → `全固态锂电 (38)` 保留 `kind=研究论文`。
    - 移动端（`390×844`）：筛选抽屉 2 列排版均衡，无横向溢出（`html`/`body` 宽度 `375px`，含滚动条 `390px`）；`全固态锂电池 (38)` → `政策文件 (97)` 自动重置技术筛选。
    - 其他验证：`每日新增`（23 条）、`非全固态锂电`（57 条，其中 11 条展示“全固态未确认”橙标）、搜索 `硫化物`（1 条）、来源健康弹窗（34/34 正常）全部正常；零控制台报错，静态服务器请求日志全为 `200`/`304`（零 `404`、零 `/api/*` 请求）。
- **新增可复用技能**：`.agents/skills/radar-triage/SKILL.md`（零付费 API、零本地模型、零 Chrome 登录依赖的复核与验收流程）。

## 七、工程护栏、可选 Decision 2 二级复核与增量复核（2026-12-26）

- **执行环境**：Linux 云端环境 / Python 3.12 / Node.js v22 / SQLite WAL（`737` 条记录，`737` 条日期已核验，`33/34` 来源正常；`samr_standards` 上游返回 HTTP 200 空响应体 `LEN=0`，已记录于 [KNOWN_ISSUES.md](KNOWN_ISSUES.md)）。
- **新增工作流基础设施**：
  - `AGENTS.md`（50 行内精简路由表：目录地图、验证命令、模型/模式分工、6 条不可妥协红线）。
  - `.agents/hooks.json` + `.agents/hooks/guard_and_check.js`（跨平台 Node.js 生命周期钩子：`PreToolUse` fail-closed 拦截删库/清历史表并提醒直推 `main` 与引入第三方依赖；`PostToolUse` 增量执行 `node --check` / `py_compile` + 对应单测模块）。9 项契约自测全绿。
  - `radar/decision_triage.py` + `tests/test_decision_triage.py` + `server.py` CLI 参数（`--triage-decisions` / `--apply-decisions` / `--decision-backtest` / `--decision-threshold` / `--decision-limit`）：纯 Python stdlib 实现可选 Gemini Decisions API（`gemini-decision-2`）二级复核，支持完整 `[0, 1]` 概率区间、保守阈值门禁与审计日志；未设 `GEMINI_DECISION_API_KEY` 时自动跳过。
- **自动化测试与导出校验**：
  - `python3 -m unittest discover -s tests -v`：**`Ran 45 tests in 11.608s | OK`**（新增 6 项 `test_decision_triage` 与 1 项 `清单公示` 断言）。
  - `node --check web/js/*.js .agents/hooks/guard_and_check.js`：通过。
  - `python3 server.py --triage-decisions` & `--decision-backtest`（无 Key）：均返回 `ok=true, skipped=true`。
  - `python3 server.py --export-static dist/pages`：通过（`737` 条、`737` 已核验日期、`33/34` 来源正常）。
- **一手来源复核结果**：
  - `solid_state_status='unverified'`：`11 → 10`。Europe PMC 全文摘要确认 `10.1016/j.jcis.2026.140961`（`9c7596c9-afda-5ade-b773-f3da78ef610b`）含 `"assembled all-solid-state LiS battery"`，迁移为 `confirmed_all_solid` / `li-all-solid` 并写入 `extra_json.manual_verification`；其余 `10` 条保持 `unverified`。最终分布：`confirmed_all_solid=40`、`confirmed_non_all_solid=41`、`not_applicable=646`、`unverified=10`（标签 `li-all-solid=40`、`li-other=58`、`other-solid=15`）。
  - `policy_status='unknown'`：`9 → 8`。修复 `radar/taxonomy.py` `detect_policy_status` 识别 `清单公示|项目公示|拟纳入.{0,20}公示` → `consultation`，将 `30615125-3005-5ce6-b3f6-ca7e8f5ecc2f`（四川 2026 电网侧独立储能项目清单公示）更新为 `consultation` 并写入审计日志。最终分布：`published=53`、`interpretation=20`、`consultation=8`、`effective=7`、`repealed=2`、`unknown=8`。

## 八、移动端弱网首屏卡死检修与轻量化改造（2027-01-01）

- **问题排查**：后端采集与 GitHub Actions 连续 **15/15 次全绿**（库总量 `877` 条、`877` 条日期已核验、`34/34` 来源正常，此前异常的 `samr_standards` 已自动恢复）；桌面/云端浏览器直连线上站点无 JS 报错。但手机端 5G 弱网复现卡在 `正在汇总每日新增情报…`（计数全 `—`），根因为：
  1. `web/js/store.js` 旧版 `loadStaticStore()` 首屏强制等待全量 `data/items.json`（`1.73 MB` 原始 / `272 KB` gzip）下载完成，阻塞了仅 `5.5 KB` gzip 的计数与每日新增渲染。
  2. 所有 `fetch()` 缺少 `AbortController` 超时与重试逻辑，弱网丢包会永久挂起。
  3. `loadHeaderAndCounts()` 失败时仅更新手机端隐藏侧栏里的 `#last-success`，首屏无错误提示和“重新加载”按钮。
  4. 切换历史日期失败时 `day-accordion-head` 未恢复可用，`renderDailyView()` 回退读取上一日 `state.dailyItems` 导致跨日串数据；`dialogs.js` 手动刷新存在重复 `force` 拉取。
- **修复内容**：
  - `radar/exporter.py`：新增导出轻量快照 `data/daily_latest.json`（仅最新收录日条目，实测 `114 KB` 原始 / `21.3 KB` gzip，较 `items.json` 缩减 **>90%**），保留 `data/items.json` 完全兼容。
  - `web/js/store.js`：拆分为 `loadStaticCore()`（仅 `status/categories/daily/daily_latest`，合计 **`26.9 KB` gzip**）与按需懒加载 `loadStaticItems()`；新增 `fetchJsonWithTimeout()`（`15s/25s` `AbortController` 超时 + 1 次瞬断重试）；补充 `2027` 聚类停用词。
  - `web/js/main.js` / `daily.js` / `render.js` / `dialogs.js`：首屏失败可见错误与“重新加载”按钮；消除 `bootstrap(true)` / `reloadAllData()` 重复拉取；历史日期加载失败恢复按钮状态、清除跨日残留 `top_signals` 与旧条目回退。
  - `tests/test_static_export.py`：补充 `daily_latest.json` 导出契约断言。
- **验证结果**：
  - `python3 -m unittest discover -s tests -q`：**`Ran 45 tests in 12.666s | OK`**
  - `node --check web/js/*.js .agents/hooks/guard_and_check.js`：通过
  - 本地静态服务日志核验（`390×844` 首屏）：仅请求 `status.json`、`categories.json`、`daily.json`、`daily_latest.json`，**零 `/api/*`、零 `items.json` 阻塞**，总首屏 JSON 从 `277 KB` gzip 降至 **`26.9 KB` gzip（-90.3%）**。

