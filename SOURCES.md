# 储能研究雷达 v3.2.0｜真实信息源清单与实测状态（SOURCES.md）

验证日期：2026-12-23（CST, UTC+8）｜入库去重总量：**494 条**（科研 113 · 市场报告 16 · 政策文件 48 · 产业动态 317）｜日期已核验：**494 / 494（100.0%）**｜产业动态日精度：**317 / 317（100.0%）**｜健康状态：**24 / 24 全部正常（0 失败）**

> 说明：`ok=1` 表示成功访问、解析候选 >0 且完成幂等入库（`success_with_new_items` 或 `success_zero_new`）。`10.1787` 为 OECD 前缀（非 IEA 直连 API）；`irena.org` 个别详情页偶发 WAF `403`；IEA Releases API、CNKI 与 BloombergNEF 等付费接口未接入。

## 一、科研进展（113 条，6 个来源全部正常）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `crossref` | Crossref · 科研论文 (`api.crossref.org/works`) | API | S0 | `sort=relevance` + `until-pub-date`，禁用 `created` 冒充发布日 |
| `openalex` | OpenAlex · 科研论文 (`api.openalex.org/works`) | API | S0 | 免费配额，支持 `OPENALEX_API_KEY`；已过滤勘误 |
| `europepmc` | Europe PMC · 论文与预印本 | API | S0/S1 | 预印本自动标 `is_preprint=1`；已过滤勘误 |
| `joule_rss` | Joule · 期刊 RSS (`cell.com/joule/current.rss`) | RSS/RDF | S0 | 实测正常 |
| `nature_energy` | Nature Energy · 期刊(Crossref ISSN `2058-7546`) | API | S0 | 已过滤纯钙钛矿太阳能电池与无储能语境电网频率扰动 |
| `arxiv_rss` | arXiv · 材料与电化学预印本 RSS (`rss.arxiv.org`) | RSS | S1 | `cond-mat.mtrl-sci` + `physics.chem-ph`，剔除超导/量化计算无关文献 |

## 二、市场报告（16 条，5 个来源全部正常）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `osti_reports` | DOE OSTI · 国家实验室技术报告 | API | S0 | 提供 PDF (`purl`) 链接与 DOI |
| `ember_insights` | Ember · 全球电力与储能报告 | HTML+JSON-LD | S1 | 已修复 `retries=1`，全量 4 篇均已核验 `datePublished` |
| `irena_publications` | IRENA · 国际可再生能源署报告 | HTML 卡片解析 | S0 | 列表需 `Accept-Language: en-US,en;q=0.9`；部分详情页偶发 WAF 403 |
| `oecd_iea_reports` | OECD · 官方能源报告(DOI API `10.1787`) | API | S0 | 诚实更名：`10.1787` 归属 OECD，不冒充 IEA 旗舰报告 |
| `eia_today_rss` | U.S. EIA · 官方能源简报 RSS (`todayinenergy.xml`) | RSS | S0 | 免 Key 官方源；排除纯天然气储气简报，仅收电力/电池储能 |

## 三、政策文件（48 条，7 个来源全部正常）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `gov_cn_json` | 中国政府网 · 政策库 (`ZUIXINZHENGCE.json`) | JSON API | S0 | 已拦截“快递包装”等非能源噪声 |
| `ndrc_policies` | 国家发改委 · 通知/规划/公告/解读 | HTML+Meta | S0 | 已实现剥离文号后缀 + ±20 天跨栏目/跨部委去重 |
| `nea_policies` | 国家能源局 · 政策通知 | HTML+Meta | S0 | 与产业公告分流；链接统一规范化为 `https://` |
| `miit_policies` | 工信部 · 政策文件与解读 (`search-front-server`) | JSON API | S0 | 覆盖《新型储能制造业高质量发展行动方案》及官方解读 |
| `samr_standards` | 国家标准委 · 储能与固态国标 (`openstd.samr.gov.cn`) | HTML 列表 | S0 | 收录 `GB/T 48093.1-2026`、`GB/Z 214-2026`、`GB/T 48213-2026` 等并保留未来实施日 |
| `eu_energy_rss` | 欧盟委员会能源总司 · RSS | RSS | S0 | 自动识别 `call for feedback` 征求意见稿 |
| `federal_register` | 美国联邦公报 · DOE/FERC | API | S0 | 过滤例行 `Combined Notice of Filings` |

## 四、产业动态（317 条，6 个来源全部正常，100% 日精度）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `cnesa_projects` | CNESA · 储能项目动态 (`column_id=69`) | HTML | S1 | 抽取阶段、容量与日精度日期 |
| `cnesa_companies` | CNESA · 储能企业动态 (`column_id=4`) | HTML | S1 | 实测正常 |
| `nea_industry` | 国家能源局 · 产业与装机公告 | HTML+Meta | S0 | 与政策通知精准分流 |
| `energy_storage_news` | Energy-Storage.news · RSS | RSS | S2 | 300 条历史数据已全部升级至日精度；日常限流最新 45 条 |
| `pv_magazine_rss` | PV Magazine · 储能动态 RSS | RSS | S2 | 3 条历史数据已升级至日精度 |
| `utility_dive_rss` | Utility Dive · 电网储能 RSS | RSS | S2 | 1 条历史数据已升级至日精度 |
