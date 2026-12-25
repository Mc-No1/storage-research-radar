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
   - `solid_state_status='unverified'`（2026-12-25 复核后，库总量 `722`）：由 `27` 条降至 **`11` 条**（修复 `radar/taxonomy.py` 漏认中文 `锂离子` 及火灾演练关键词清除 10 条，并通过 Crossref/Europe PMC/OpenAlex 摘要核验 6 篇论文：`3` 篇确认 `confirmed_all_solid`、`3` 篇确认 `confirmed_non_all_solid`）。剩余 `11` 条在标题与公开摘要中确实缺少“全固态/非全固态”明确证据，保持 `unverified` 并显示橙色“全固态未确认”标签，不作猜测。
   - `policy_status='unknown'`（2026-12-25 复核后）：由 `16` 条降至 **`8` 条**（扩展 `detect_policy_status` 支持 `实施意见`/`的意见`/`复函`/`工作方案`/`工作指引`/`执法案例`/`通报` 清除 6 条，核验来源补充 2 条：`1` 条 `interpretation`、`1` 条 `published`）。剩余 `8` 条主要为英国 GOV.UK/澳洲 ARENA 的新闻通告、公开信、统计文章或场景分析，保持 `unknown` 待细分。

4. **验证项状态（2026-12-25 更新）**
   - **桌面端（`1440×900`）与移动端（`390×844`）真实浏览器点击验收**：**已完成并通过**（详见 [TEST_REPORT.md](TEST_REPORT.md) 第六节）。首轮验收捕获了 PR #3 模块化重构遗漏的“切换资讯板块未清除技术筛选”回归 bug，已在 `web/js/render.js` 与 `web/js/main.js` 修复并复测全绿。
   - **线上生产部署与定时触发**：GitHub Pages 与 `.github/workflows/daily.yml` 每日 `07:37 / 19:37 CST` 双次自动运行已在仓库启用（34/34 来源正常）。
   - **浏览器验收限制说明**：本次云端浏览器表面不支持 Playwright `networkRequests()` 与 `page.evaluate()`，网络层零 404 / 零 `/api/` 请求通过本地静态服务器日志核验，移动端无横向溢出通过 `boundingBox()`（`375px <= 390px`）与截图目检确认。
