# 储能研究雷达 v3.3｜真实信息源清单与实测状态（SOURCES.md）

最新云端验证日期：2026-12-23（`exported_at: 2026-12-23T05:05:54+00:00`，北京时间 `13:05`，GitHub Actions `run #51252562877`）｜线上地址：https://mc-no1.github.io/storage-research-radar/

入库去重总量：**553 条**（科研 `163` · 市场报告 `22` · 政策文件 `48` · 产业动态 `320`）｜日期已核验：**553 / 553（100.0%）**｜云端健康状态：**24 / 24 全部正常（0 失败）**

> **信源分级与核验说明**（依据 `empirical-web-research`）：
> - **S0（一手权威）**：`16` 个；**S0/S1 混合**：`1` 个（`europepmc`）；**S1（官方预印本/智库/行业协会）**：`4` 个；**S2（行业专业媒体动态，仅作产业资讯、不作政策或学术权威证据）**：`3` 个；**S3（非权威中文网络/百科/内容农场）**：**`0` 个**。
> - `ok=1` 表示成功访问、解析候选 `>0` 且完成幂等入库（`success_with_new_items` 或 `success_zero_new`）。
> - `irena_publications` 与 `ember_insights` 的第 3 通道为 Google News 公开 RSS **索引跳转层**（仅在前两直连通道遇 WAF `403`/超时时触发），严格校验 `<source url>` 主机名归属原官方域名，且入库时保留既有官方直链不被覆盖。
> - 核验边界：核验层级为**源头机构信源分级 + 自动日期/相关性/噪声规则 + 少量 URL 抽检**，并非对 `553` 条历史记录逐篇人工核对正文。
> - `10.1787` 为 OECD 前缀（非 IEA 直连 API）；按需求不接入付费或需授权令牌的源（如 IEA Releases API、CNKI、BloombergNEF 等），当前 `24` 个数据源全部免费运行。

## 一、科研进展（163 条，6 个来源全部正常）

| source_id | 机构 / 名称 | 主备通道与方式 | 等级 | 云端实测（`#51252562877`）与说明 |
| :--- | :--- | :--- | :--- | :--- |
| `crossref` | Crossref · 科研论文 (`api.crossref.org/works`) | API (`timeout=24s`, `retries=2`) | S0 | `OK`（`37012ms`, `cand=64`）；禁用 `created` 冒充发布日 |
| `openalex` | OpenAlex · 科研论文 (`api.openalex.org/works`) | API（支持可选 `OPENALEX_API_KEY`） | S0 | `OK`（`1943ms`, `cand=35`）；已过滤勘误 |
| `europepmc` | Europe PMC · 论文与预印本 | API | S0/S1 | `OK`（`2882ms`, `cand=30`）；预印本自动标 `is_preprint=1` |
| `joule_rss` | Joule · 期刊 RSS (`cell.com/joule/current.rss`) | RSS/RDF | S0 | `OK`（`453ms`, `cand=23`） |
| `nature_energy` | Nature Energy · 期刊 (`ISSN 2058-7546`) | OpenAlex ISSN（主）→ Crossref ISSN → 官方 RDF/RSS (`nature.com/nenergy.rss`) | S0 | `OK`（`489ms`, `cand=25`）；修复 `solid-state lithium battery` / `lithium battery` / `solid electrolyte` 相关性规则 |
| `arxiv_rss` | arXiv · 材料与电化学预印本 | `rss.arxiv.org`（`cond-mat.mtrl-sci` + `physics.chem-ph`）→ OpenAlex arXiv ISSN `2331-8422`（空发刊窗口/异常兜底） | S1 | `OK`（`1683ms`, `cand=15`, `+2`）；剔除 `quantum battery`/超导/量化计算无关文献 |

## 二、市场报告（22 条，5 个来源全部正常）

| source_id | 机构 / 名称 | 主备通道与方式 | 等级 | 云端实测（`#51252562877`）与说明 |
| :--- | :--- | :--- | :--- | :--- |
| `osti_reports` | DOE OSTI · 国家实验室技术报告 | API | S0 | `OK`（`405ms`, `cand=30`）；提供 PDF (`purl`) 与 DOI |
| `ember_insights` | Ember · 全球电力与储能报告 | 官方 WP REST API (`wp-json/wp/v2/insight_page`，主) → 限额 HTML 列表（最多 3 详情页）→ Google News RSS 索引（限 `ember-energy.org`） | S1 | `OK`（`460ms`, `cand=31`；上轮自动入库 `+6` 篇 2026 报告，含日精度与摘要） |
| `irena_publications` | IRENA · 国际可再生能源署报告 | 官方 Publications RSS (`iapi/rssfeed/Publications`，主) → HTML 卡片解析 → Google News RSS 索引（限 `irena.org`） | S0 | `OK`（`1279ms`, `cand=12`）；云端遇 `irena.org` Azure WAF `403` 时自动走索引兜底，同月报告去重并保留官方直链与升级日精度 |
| `oecd_iea_reports` | OECD · 官方能源报告(DOI API `10.1787`) | API (`timeout=24s`, `retries=2`) | S0 | `OK`（`12744ms`, `cand=24`）；`10.1787` 归属 OECD，不冒充 IEA 旗舰报告 |
| `eia_today_rss` | U.S. EIA · 官方能源简报 RSS (`todayinenergy.xml`) | RSS | S0 | `OK`（`169ms`, `cand=21`）；排除纯天然气储气简报，仅收电力/电池储能 |

## 三、政策文件（48 条，7 个来源全部正常）

| source_id | 机构 / 名称 | 方式 | 等级 | 云端实测（`#51252562877`）与说明 |
| :--- | :--- | :--- | :--- | :--- |
| `gov_cn_json` | 中国政府网 · 政策库 (`ZUIXINZHENGCE.json`) | JSON API | S0 | `OK`（`714ms`, `cand=1121`）；已拦截非能源噪声 |
| `ndrc_policies` | 国家发改委 · 通知/规划/公告/解读 | HTML+Meta（已有日精度时跳过详情页请求） | S0 | `OK`（`1736ms`, `cand=195`）；剥离文号后缀 + ±20 天跨栏目/跨部委去重 |
| `nea_policies` | 国家能源局 · 政策通知 | HTML+Meta（已有日精度时跳过详情页请求） | S0 | `OK`（`1317ms`, `cand=134`）；链接规范化为 `https://` |
| `miit_policies` | 工信部 · 政策文件与解读 (`search-front-server`) | JSON API | S0 | `OK`（`5371ms`, `cand=22`）；覆盖《新型储能制造业高质量发展行动方案》及官方解读 |
| `samr_standards` | 国家标准委 · 储能与固态国标 (`openstd.samr.gov.cn`) | HTML 列表 | S0 | `OK`（`31873ms`, `cand=12`）；保留未来实施日 |
| `eu_energy_rss` | 欧盟委员会能源总司 · RSS | RSS | S0 | `OK`（`488ms`, `cand=30`）；自动识别 `call for feedback` 征求意见稿 |
| `federal_register` | 美国联邦公报 · DOE/FERC | API | S0 | `OK`（`435ms`, `cand=30`）；过滤例行 `Combined Notice of Filings` |

## 四、产业动态（320 条，6 个来源全部正常）

| source_id | 机构 / 名称 | 方式 | 等级 | 云端实测（`#51252562877`）与说明 |
| :--- | :--- | :--- | :--- | :--- |
| `cnesa_projects` | CNESA · 储能项目动态 (`column_id=69`) | HTML | S1 | `OK`（`3082ms`, `cand=6`）；抽取阶段、容量与日精度日期 |
| `cnesa_companies` | CNESA · 储能企业动态 (`column_id=4`) | HTML | S1 | `OK`（`2773ms`, `cand=6`） |
| `nea_industry` | 国家能源局 · 产业与装机公告 | HTML+Meta | S0 | `OK`（`1115ms`, `cand=134`）；与政策通知精准分流 |
| `energy_storage_news` | Energy-Storage.news · RSS | RSS | S2 | `OK`（`242ms`, `cand=45`）；日常限流最新 45 条 |
| `pv_magazine_rss` | PV Magazine · 储能动态 RSS | RSS | S2 | `OK`（`221ms`, `cand=10`） |
| `utility_dive_rss` | Utility Dive · 电网储能 RSS | RSS | S2 | `OK`（`82ms`, `cand=10`） |

## 五、变更与自动化调度

- 每日 `00:00 UTC`（**北京时间 `08:00`**）由 `.github/workflows/daily.yml` 自动执行增量采集、WAL checkpoint、回写 `data/radar.sqlite3`（`[skip ci]`）并导出部署 GitHub Pages。
- 如个别外部站点未来发生临时宕机、限流或结构变更， pipeline 自动按源隔离并保留历史记录，不阻塞其余来源与页面发布。
