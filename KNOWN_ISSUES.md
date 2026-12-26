# 储能研究雷达 v2.0｜已知问题与限制说明（KNOWN_ISSUES.md）

1. **原站源码与历史数据差异**
   - 本项目基于 `储能研究雷达_可运行重建版_非原站源码_20261223.zip` 升级重构，未获得 ChatGPT Sites 原站（`https://storage-research-radar.hillyeasel2.chatgpt.site/`）的原始源码、数据库导出与部署配置，因此**无法确认线上原站历史政策/产业缺失的唯一原始根因**，也不能声称已还原原站历史数据。
   - 重建基线的政策/产业/报告缺失根因已在 [AUDIT_REPORT.md](AUDIT_REPORT.md) 中通过实网探测与代码审阅逐项证实并修复。

2. **受反爬/WAF 限制的来源（已切换合法官方 API 方案）**
   - **IEA 网页 (`www.iea.org/reports`)** 与 **Nature Energy RSS (`nature.com/nenergy.rss`)**：原网页/RSS 端点分别受 Cloudflare 403 与 Fastly `Client Challenge` 拦截。v2.0.1 已合法切换为 **OECD/IEA 官方 Crossref Prefix `10.1787` API**（`oecd_iea_reports`）与 **Nature Energy 官方 Crossref ISSN `2058-7546` API**（`nature_energy`），当前 `GET /api/status` 实测 **20/20 全部正常（0 FAIL）**。注：`10.1787` 为元数据接口，仅保存 DOI 与官方元数据（`access_status='metadata_only'`），不绕过原站下载付费正文。
   - **IRENA (`irena_publications`)**：使用 `Accept-Language: en-US` 可正常抓取（实测 32 个卡片、入库 2 条、幂等去重 3 条），但高频连续请求偶发 403。
   - **国内源补全**：目前中国政策与产业已覆盖中国政府网、国家发改委、国家能源局、CNESA；各省级发改委/能源局、工信部、巨潮资讯网/交易所公告暂未接入（列入后续演进）。

3. **单次抓取范围与数据分布**
   - 首轮历史回填中 `energy_storage_news` 返回了 300 条并入库；后续代码已限流为每次最多取最新 45 条，不影响历史记录。
   - `solid_state_status='unverified'`（2026-12-26 复核后，库总量 `737`）：2026-12-25 由 `27` 降至 `11`；2026-12-26 复核 Europe PMC 完整摘要确认 `10.1016/j.jcis.2026.140961`（`all-solid-state LiS battery`）为 `confirmed_all_solid` / `li-all-solid`，当前降至 **`10` 条**。剩余 `10` 条在标题与公开摘要中确实缺少“全固态+明确锂电”或“液/半/准固态”明确证据（含 2 篇仅写 ASSB 未注明锂/非锂体系），继续保持 `unverified` 并显示橙色“全固态未确认”标签，不作猜测。
   - `policy_status='unknown'`（2026-12-26 复核后）：2026-12-25 由 `16` 降至 `8`；每日新增 1 条四川发改委项目清单公示导致升至 `9`，现已在 `detect_policy_status` 补充 `清单公示|项目公示|拟纳入.{0,20}公示` 归入 `consultation`（不误标为已发布/已生效），当前重回 **`8` 条**（英国 GOV.UK/澳洲 ARENA 新闻通告、公开信、统计文章或场景分析，保持 `unknown` 待细分）。
   - **`samr_standards`（`openstd.samr.gov.cn`）**：2026-12-26 运行记录为 `parse_failed`（`HTTP 200` 但上游返回空响应体 `LEN=0`），当前来源健康度 **`33/34` 正常**，不绕过反爬，持续观察后续定时任务是否恢复。

4. **验证项状态与工程护栏（2026-12-26 更新）**
   - **桌面端（`1440×900`）与移动端（`390×844`）真实浏览器点击验收**：已于 2026-12-25 完成并通过（详见 [TEST_REPORT.md](TEST_REPORT.md) 第六节）。
   - **工程护栏与可选二级语义复核**：新增根目录精简版 `AGENTS.md`、跨平台 `.agents/hooks.json` + `.agents/hooks/guard_and_check.js`（fail-closed `PreToolUse` 护栏 + 增量 `PostToolUse` 校验），以及严格 opt-in、零第三方依赖的 `radar/decision_triage.py`（`gemini-decision-2`，未设置 `GEMINI_DECISION_API_KEY` 时自动跳过；默认 dry-run）。
   - **线上生产部署与定时触发**：GitHub Pages 与 `.github/workflows/daily.yml` 每日 `07:37 / 19:37 CST` 双次自动运行已在仓库启用（当前 `33/34` 来源正常）。
   - **浏览器验收限制说明**：云端浏览器表面不支持 Playwright `networkRequests()` 与 `page.evaluate()`，网络层零 404 / 零 `/api/` 请求通过本地静态服务器日志核验，移动端无横向溢出通过 `boundingBox()` 与截图目检确认。
