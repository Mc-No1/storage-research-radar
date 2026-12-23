# 储能研究雷达 v2.0｜已知问题与限制说明（KNOWN_ISSUES.md）

1. **原站源码与历史数据差异**
   - 本项目基于 `储能研究雷达_可运行重建版_非原站源码_20261223.zip` 升级重构，未获得 ChatGPT Sites 原站（`https://storage-research-radar.hillyeasel2.chatgpt.site/`）的原始源码、数据库导出与部署配置，因此**无法确认线上原站历史政策/产业缺失的唯一原始根因**，也不能声称已还原原站历史数据。
   - 重建基线的政策/产业/报告缺失根因已在 [AUDIT_REPORT.md](AUDIT_REPORT.md) 中通过实网探测与代码审阅逐项证实并修复。

2. **受反爬/WAF 限制的来源（已切换合法官方 API 方案）**
   - **IEA 网页 (`www.iea.org/reports`)** 与 **Nature Energy RSS (`nature.com/nenergy.rss`)**：原网页/RSS 端点分别受 Cloudflare 403 与 Fastly `Client Challenge` 拦截。v2.0.1 已合法切换为 **OECD/IEA 官方 Crossref Prefix `10.1787` API**（`oecd_iea_reports`）与 **Nature Energy 官方 Crossref ISSN `2058-7546` API**（`nature_energy`），当前 `GET /api/status` 实测 **20/20 全部正常（0 FAIL）**。注：`10.1787` 为元数据接口，仅保存 DOI 与官方元数据（`access_status='metadata_only'`），不绕过原站下载付费正文。
   - **IRENA (`irena_publications`)**：使用 `Accept-Language: en-US` 可正常抓取（实测 32 个卡片、入库 2 条、幂等去重 3 条），但高频连续请求偶发 403。
   - **国内源补全**：目前中国政策与产业已覆盖中国政府网、国家发改委、国家能源局、CNESA；各省级发改委/能源局、工信部、巨潮资讯网/交易所公告暂未接入（列入后续演进）。

3. **单次抓取范围与数据分布**
   - 首轮历史回填中 `energy_storage_news` 返回了 300 条并入库（导致产业动态 317 条占总库 66%）；后续代码已限流为每次最多取最新 45 条，不影响历史记录。
   - `solid_state_status='unverified'` 当前有 14 条（如标题仅写 `solid-state lithium-ion battery` 无法确认是否全固态），已在前端显式标注“全固态未确认”，建议后续引入人工复核后台或摘要规则进一步核实。
   - `policy_status='unknown'` 有 14 条（多为“通报”“宣贯培训”等非典型通知类政策页面），后续可细化子类型标签。

4. **尚未完成的验证项**
   - **Chrome 桌面/移动端图形界面点击验收**：因本机未开启 Chrome 远程调试（缺少 `DevToolsActivePort`），尚未执行真实浏览器点击截图验收；已通过 `node --check web/app.js` 与完整 HTTP API 端到端检验替代验证。
   - **线上生产部署**：本地未安装云端部署 CLI 且无目标服务器/密钥权限，状态为“本地完成，线上未验证”。
   - **08:00 自然到点挂机验证**：调度代码与 SQLite 持久化单测已通过，跨日自然触发需在常驻服务器或启用 GitHub Actions 后观察首轮执行日志。
