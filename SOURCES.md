# 储能研究雷达 v3.4｜真实信息源清单与实测状态（SOURCES.md）

最新实测日期：2026-12-24（北京时间）｜线上地址：https://mc-no1.github.io/storage-research-radar/ ｜RSS 订阅：`https://mc-no1.github.io/storage-research-radar/feed.xml`

入库去重总量：**699 条**（产业动态 `372` · 科研进展 `206` · 政策文件 `97` · 市场报告 `24`）｜日期已核验：**699 / 699（100.0%）**｜信息源健康：**34 / 34 全部正常（100% 免费、零付费 API）**

地域分布：`CN 137` · `EU 77` · `US 61` · `AU 54` · `IN 18` · `UK 14` · `INTL 338`｜顶刊论文：`64+` 篇

> **信源分级与核验说明**：
> - **S0（一手权威：国家部委/海外政府监管机构/交易所公告/顶刊与DOI库）**：`22` 个；**S0/S1 混合**：`1` 个（`europepmc`）；**S1（预印本/智库/行业协会）**：`6` 个；**S2（专业垂直行业媒体）**：`5` 个；**S3（非权威营销号/内容农场）**：**`0` 个**。
> - 严守**零付费原则**：全部 34 个采集源、免费中英术语翻译（仅翻译当日新增英文条目）与可选飞书/钉钉/企业微信/Telegram Webhook 简报推送均 100% 免费，不引入任何付费 API 或付费大模型。
> - `openalex`、`irena_publications`、`ember_insights`、`nature_energy`、`arxiv_rss` 均内置多通道容灾回退；全管道支持按主机并发限流 + 瞬态故障自动重试 1 次 + 源级故障隔离。

## 一、科研进展（179 条，7 个来源）

| source_id | 机构 / 名称 | 主备通道与方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `top_storage_journals` | 储能顶刊 · EES / AEM / ESM / ACS Energy Lett. | Crossref ISSN 精准拉取 | S0 | 新增：直采 4 大储能/电化学旗舰顶刊，自动标注 `顶刊` 信号 |
| `nature_energy` | Nature Energy (`ISSN 2058-7546`) | OpenAlex ISSN → Crossref ISSN → 官方 RDF/RSS | S0 | 自动回退，全固态锂电严格核验 |
| `joule_rss` | Joule (`cell.com/joule/current.rss`) | RSS/RDF | S0 | Cell Press 能源顶刊 |
| `crossref` | Crossref · 科研论文 (`api.crossref.org/works`) | API（单查询容错隔离） | S0 | 禁用 `created` 冒充发表日，已拦截垃圾期刊 |
| `openalex` | OpenAlex / OpenAIRE · 科研论文 | OpenAlex API → **OpenAIRE Graph v2（免 Key 免费容灾）** | S0 | 当共享 IP 触发 OpenAlex 429 额度限制时自动无缝切至欧盟 OpenAIRE 官方学术图谱，0 告警 |
| `europepmc` | Europe PMC · 论文与预印本 | API（单查询容错隔离） | S0/S1 | 预印本自动标 `is_preprint=1` |
| `arxiv_rss` | arXiv · 材料与电化学预印本 | `rss.arxiv.org` → OpenAlex ISSN → **arXiv 官方 Atom API** | S1 | 三通道容灾，空窗期且 OpenAlex 限流时自动走官方 Atom API |

## 二、政策文件（97 条，10 个来源）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `gov_cn_json` | 中国政府网 · 政策库 (`ZUIXINZHENGCE.json`) | JSON API | S0 | 拦截非能源噪声，抽取发文字号 |
| `ndrc_policies` | 国家发改委 · 通知/规划/公告/解读 | HTML+Meta | S0 | 跨栏目/跨部委同文去重与关联解读折叠 |
| `nea_policies` | 国家能源局 · 政策通知(官方 JSON+首页) | 3 路新华 CMS JSON + 首页 | S0 | 升级：直采通知/公告/解读 JSON，补齐《电力并网运行管理规定》《“十五五”新型储能实施方案》等 |
| `miit_policies` | 工信部 · 政策文件与解读 (`search-front-server`) | JSON 检索 API (`sort=date`) | S0 | 升级：覆盖新型储能/锂离子电池/固态电池，按最新日期排序 |
| `samr_standards` | 国家标准委 · 储能与固态国标 (`openstd.samr.gov.cn`) | HTML 列表 | S0 | 抽取标准号与未来实施日期 |
| `cnesa_policies` | CNESA · 国内外储能政策动态 (`column_id=3`) | HTML 列表 | S1 | 新增：补齐各省细则与海外监管动态 |
| `federal_register` | 美国联邦公报 · DOE/FERC/财政/商务 | JSON API（3 路精准检索） | S0 | 升级：覆盖 Section 232 国家安全调查、IRA 45X/48E/45Y 税收抵免与 FERC 规则，抽取截止/生效日期 |
| `eu_energy_rss` | 欧盟委员会能源总司 · RSS | RSS | S0 | 自动识别 `call for feedback` 征求意见稿 |
| `uk_gov_energy` | 英国能源部/Ofgem · GOV.UK Search API | JSON API | S0 | 新增：覆盖英国 LDES（长时电力储能）收益上下限机制与大储政策 |
| `au_arena_rss` | 澳大利亚 ARENA · 官方公告 RSS | RSS | S0 | 新增：覆盖澳洲构网型大储与可再生能源署政策资助 |

## 三、市场报告（24 条，5 个来源）

| source_id | 机构 / 名称 | 主备通道与方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `irena_publications` | IRENA · 国际可再生能源署报告 | Publications RSS → HTML → Google News 索引兜底 | S0 | 同月去重并升级日精度 |
| `osti_reports` | DOE OSTI · 美国国家实验室技术报告 | API | S0 | LBNL/NREL/PNNL/ANL/Sandia，附 PDF (`purl`) 与 DOI；单栋建筑微网降权 |
| `ember_insights` | Ember · 全球电力与储能报告 | 官方 WP REST API → HTML → Google News 索引 | S1 | 含日精度日期与摘要 |
| `oecd_iea_reports` | OECD · 官方能源报告 (`10.1787`) | Crossref Prefix API | S0 | 不使用付费 IEA API |
| `eia_today_rss` | U.S. EIA · Today in Energy RSS | RSS | S0 | 排除纯天然气储气简报，仅收电力/电池储能 |

## 四、产业动态（371 条，12 个来源）

| source_id | 机构 / 名称 | 方式 | 等级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `cninfo_disclosures` | 巨潮资讯网 · A 股储能龙头公告 | 交易所官方 JSON POST API | S0 | 新增：覆盖宁德时代、阳光电源、比亚迪、亿纬锂能、海博思创、国轩高科、阿特斯、国电南瑞、派能科技重大公告（过滤例行治理公告），直链正式 PDF |
| `sec_edgar_filings` | SEC EDGAR · 美股储能龙头披露 | SEC 官方 JSON API | S0 | 新增：覆盖 Fluence (FLNC)、Eos (EOSE)、QuantumScape (QS)、Solid Power (SLDP) 的 8-K/10-K/10-Q 官方披露 |
| `nea_industry` | 国家能源局 · 产业与装机公告 | 官方 JSON + 首页 | S0 | 精准分流月度新能源/储能建档立卡与统计数据 |
| `cnesa_projects` | CNESA · 储能项目动态 (`column_id=69`) | HTML 列表 | S1 | 抽取阶段、容量与中标单价 |
| `cnesa_companies` | CNESA · 储能企业动态 (`column_id=4`) | HTML 列表 | S1 | 过滤公关喜报/瞪羚企业软文 |
| `cnesa_market` | CNESA · 国内外市场动态 (`column_id=2`) | HTML 列表 | S1 | 新增：全球储能市场补贴、电价与并网变化 |
| `cnesa_insights` | CNESA · 产业观察与月度装机 (`column_id=58`) | HTML 列表 | S1 | 新增：月度中国装机数据与储能电站安全事故警示 |
| `energy_storage_news` | Energy-Storage.news · RSS | RSS | S2 | 自动识别目标地区（US/EU/UK/AU/IN）并拦截年度回顾/播客软文 |
| `pv_magazine_rss` | PV Magazine · 储能动态 RSS | RSS | S2 | 清理 WordPress 尾部模板并抽取核心实体 |
| `utility_dive_rss` | Utility Dive · 电网储能 RSS | RSS | S2 | 美国电力市场与 ISO/RTO 电网储能动态 |
| `canary_media_rss` | Canary Media · 美国电网与储能 RSS | RSS | S2 | 新增：美国能源政策与虚拟电厂/大储深度报道 |
| `reneweconomy_rss` | RenewEconomy · 澳洲大型储能 RSS | RSS | S2 | 新增：澳洲 NEM/AEMO 构网型大储与电池收益追踪 |

## 五、自动化调度、RSS 与免费推送

- **错峰双次自动更新**：`.github/workflows/daily.yml` 每日 `23:37 UTC`（**北京时间 `07:37` 早报**）与 `11:37 UTC`（**北京时间 `19:37` 晚报**）自动执行并发采集 → **仅当日新增英文条目免费术语翻译** → 可选 Webhook/Telegram 推送 → WAL checkpoint → 静态站点与 RSS 导出部署。
- **标准 RSS 2.0 订阅**：静态导出自动生成 `feed.xml`（动态服务同步提供 `/feed.xml`），任意免费 RSS 阅读器可直接订阅。
- **可选免费群推送**：在 GitHub Repository Secrets 配置 `RADAR_WEBHOOK_URL`（自动识别飞书 / 钉钉 / 企业微信 / 通用 Webhook）或 `RADAR_TG_BOT_TOKEN` + `RADAR_TG_CHAT_ID` 即可启用每日高管简报推送；未配置时自动静默跳过。
