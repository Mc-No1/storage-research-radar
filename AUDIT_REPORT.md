# 储能研究雷达｜基线审计及缺陷复现报告（AUDIT_REPORT）

- 审计对象：`储能研究雷达_可运行重建版_非原站源码_20261223.zip`（内部目录 `StorageResearchRadar_rebuild_20261223`）
- 声明：**该基线并非 ChatGPT Sites 原站源码导出**，原站地址 `https://storage-research-radar.hillyeasel2.chatgpt.site/` 的源码、历史数据库与部署配置未包含在本输入中。
- 审计环境：Windows / Python 3.13.12 / SQLite 3.50.4 / 本地时间 2026-12-23（CST, UTC+8）

## 一、已证实的问题（经本地执行与实网探测直接复现）

1. **Windows 环境启动即崩溃（严重）**
   - 位置：`server.py:28` — `TZ = ZoneInfo('Asia/Shanghai')`。
   - 复现：本机 Python 3.13 未安装 `tzdata`，执行 `import server` 直接抛出 `ZoneInfoNotFoundError: 'No time zone found with key Asia/Shanghai'`。
   - 修复：优先尝试 `ZoneInfo('Asia/Shanghai')`，失败回退 `datetime.timezone(datetime.timedelta(hours=8))`（Asia/Shanghai 全年无夏令时，固定 UTC+8）。

2. **Crossref 论文抓取失真/漏抓（严重）**
   - 位置：`server.py:172-197` — `fetch_crossref` 使用 `sort='published'`, `order='desc'` 且缺少 `until-pub-date`，并将 `created` 作为发布日期回退。
   - 实网证据：查询 `all-solid-state lithium battery` 时返回 `2106`、`2100`、`2031-02-19`、`2030-12-31` 等未来异常日期的无关论文（仅命中 `"state"`）；加 `until-pub-date:2026-12-23` 后 `sort=published` 仍覆盖相关性，返回俄语城市、乌克兰法律、慢性肾病论文，被 `RELEVANT` 全部丢弃。
   - 修复：改用 `sort='relevance'` + `from-pub-date,until-pub-date,type:journal-article`，严禁使用 `created` 冒充 `published_at`，并补充 OpenAlex、Europe PMC、Nature Energy RSS、Joule RSS。

3. **中国政府网最新政策抓取返回 0 条（严重）**
   - 位置：`server.py:56` — `https://www.gov.cn/zhengce/zuixin/`。
   - 实网证据：HTTP 200 但静态 HTML（21484 bytes）不含政策条目，仅 48 个导航/备案链接，实际数据通过前端请求 `./ZUIXINZHENGCE.json` 加载（实测 HTTP 200，269KB，含 1121 条带精确 `DOCRELPUBTIME` 的官方政策，其中 19 条能源/储能/电力/绿色相关）。

4. **IEA 报告源受反爬拦截**
   - 位置：`server.py:59` — `https://www.iea.org/reports`。
   - 实网证据：基线 UA、Chrome UA 及 `/rss/news.xml` 均返回 `HTTP Error 403: Forbidden`。须诚实标记 `access_denied`，不可伪造成功。

5. **国家能源局类型混淆且丢弃日期**
   - 位置：`server.py:57,229` — `https://www.nea.gov.cn/` 硬编码为 `产业动态`，且 `published_at=None`。
   - 实网证据：首页包含《国家能源局综合司关于向社会公开征求〈新型储能项目管理规范〉意见的公告》（2026-12-11）、《关于印发〈“十五五”新型储能实施方案〉的通知》（2026-11-13）等核心政策，且列表包含 `<span>(YYYY-MM-DD)</span>`、详情页含 `<meta name="publishdate">`。

6. **国家发改委覆盖狭窄且丢弃日期**
   - 位置：`server.py:58,229` — 仅抓 `xwdt/tzgg/`（实测仅 1 条储能相关），未抓 `xxgk/zcfb/tz/`（实测 42 条带文号与日期，含《虚拟电厂参与电力市场交易工作指引》`发改办能源〔2026〕814号`）、`ghxwj/`、`xxgk/jd/jd/`，且未读取详情页 `<meta name="PubDate">`。

7. **IRENA 出版物丢弃月度发布日期**
   - 位置：`server.py:60,229` — `https://www.irena.org/Publications` 含结构化 `<!-- Publication #START -->` 卡片及 `December 2026` / `November 2026` 等月度日期（含储能中英文报告），基线全部丢弃为 `None`。

## 二、根据代码推断的潜在问题

1. **前端跨维度筛选导致政策/产业/报告“看似被清空”**：`web/app.js:121` 点击 `#kind-nav`（如“政策文件”）时不清空 `state.category`（如先前选中的“全固态锂电池”），无对应标签的政策返回 0 条。
2. **单字段 `category` 耦合与元数据缺失**：无多技术标签表、无锂电 `solid_state_status`（无法标记“全固态未确认”）、无四时间字段（`published_at`/`event_at`/`updated_at`/`fetched_at`）及文号/政策状态/项目阶段/来源等级字段。
3. **去重、检索与前端分页缺陷**：`upsert_item` 按 URL 冲突会覆写 `kind`/`source`，缺 DOI 去重及政策文号聚合；`query_items` 的 `LIKE` 缺 `ESCAPE '\'`；`web/app.js:118` `dateText('2026-11')` 会输出 `Invalid Date`；`load()` 在加载更多时清空现有卡片列表；`LAST_DAILY_RUN` 仅存内存，重启会重复触发当日任务。
4. **分类遗漏**：固态镁/锌/钾等非钠非锂固态电池未归入 `other-solid`；钠离子/水系锌/超容未识别为 `electrochemical`；氢储能无独立分类。

## 三、尚未验证的问题

1. 线上原站 `storage-research-radar.hillyeasel2.chatgpt.site` 的真实源码、数据库内容与历史缺失原因（无源码导出与库备份权限）。
2. 外部云平台生产部署（本地未安装 `vercel`/`gh` CLI 且无部署凭证，交付后状态为“本地完成，线上未验证”）。
3. 北京时间 08:00 无人值守自然到点跨日触发（本轮将验证持久化调度逻辑单测、配置检查及完整手工真实采集）。
