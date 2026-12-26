"""Orthogonal taxonomy engine: tech multi-labels, solid-state verification, policy/project metadata."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Energy storage relevance patterns (used to filter broad feeds/portals)
STORAGE_CORE_RE = re.compile(
    r"储能|抽水蓄能|压缩空气|液态空气|重力储能|飞轮储能|熔盐|储热|"
    r"全固态|半固态|准固态|固态电池|液流电池|钠离子电池|锂离子电池|锂电池|锂硫|锂金属|"
    r"磷酸铁锂|三元电池|电芯|电池包|电池系统|电池回收|动力电池|储能电池|储能电站|独立储能|"
    r"光储|源网荷储|构网型|虚拟电厂|电力现货|辅助服务|容量电价|容量补偿|峰谷电价|调峰调频|"
    r"energy\s+storage|electricity\s+storage|grid\s+storage|battery\s+storage|\bbess\b|\bldes\b|long[- ]duration\s+(?:energy|electricity)?\s*storage|"
    r"solid[- ]state\s+(?:(?:lithium|li|sodium|na|metal|oxide|sulfide|halide|polymer|ceramic)\s+)?batter|all[- ]solid[- ]state|redox\s+flow|flow\s+batter|"
    r"lithium\s+batter|li[- ]?metal\s+batter|solid\s+electrolyte|"
    r"pumped[- ]?(?:hydro|storage)|compressed[- ]air\s+(?:energy\s+)?storage|liquid[- ]air\s+storage|"
    r"gravity\s+storage|flywheel|thermal\s+(?:energy\s+)?storage|molten\s+salt|"
    r"lithium[- ]ion|lithium[- ]metal|lithium[- ]sulfur|li[- ]ion|li[- ]metal|li[- ]s\b|"
    r"sodium[- ]ion|na[- ]ion|zinc[- ]ion|supercapacitor|metal[- ]air|"
    r"photovoltaic.*storage|solar\s*\+\s*storage|solar[- ]storage|grid[- ]forming|"
    r"virtual\s+power\s+plant|hydrogen\s+storage|power[- ]to[- ](?:gas|hydrogen)",
    re.I,
)
POLICY_INDIRECT_RE = re.compile(
    r"新型电力系统|统一电力市场|电力市场|电力并网|需求侧响应|碳达峰|碳中和|绿色转型|"
    r"能源转型|可再生能源消纳|电力交易|氢能产业|新能源发电|电力安全事故.*条例|"
    r"grid\s+interconnection|power\s+market|capacity\s+market|clean\s+energy\s+transition|"
    r"electrification.*grid|hydrogen\s+delegated|ancillary\s+services|section\s+232|45x|48e|45y|battery\s+regulation",
    re.I,
)

# Technology patterns (Axis A)
ALL_SOLID_RE = re.compile(
    r"all[ -]?solid[ -]?state|fully[ -]?solid[ -]?state|全固态|纯固态|\basslb\b|\bassb\b",
    re.I,
)
PARTIAL_SOLID_RE = re.compile(
    r"半固态|准固态|凝胶|液态电解质|含液|固液混合|"
    r"semi[ -]?solid|quasi[ -]?solid|gel[ -]?(?:polymer|electrolyte)|"
    r"hybrid[ -]?solid[ -]?liquid|liquid[ -]?electrolyte|solvate[ -]?ionic",
    re.I,
)
AMBIGUOUS_SOLID_RE = re.compile(r"solid[ -]?state|固态", re.I)
LITHIUM_RE = re.compile(
    r"锂|lithium|li[ -]?ion|li[ -]?metal|li[ -]?sulfur|li[ -]?s\b|li[ -]?air|"
    r"lifepo4|\blfp\b|\bncm\b|\bnca\b|\basslb\b",
    re.I,
)
NON_LI_METAL_RE = re.compile(
    r"钠|镁|锌|钾|铝|钙|sodium|na[ -]?ion|magnesium|mg[ -]?ion|"
    r"zinc|zn[ -]?ion|potassium|k[ -]?ion|calcium|aluminum",
    re.I,
)
NON_LI_SOLID_RE = re.compile(
    r"(?:solid[ -]?state|all[ -]?solid|固态).{0,24}(?:sodium|na[ -]?ion|magnesium|zinc|potassium|钠|镁|锌|钾)|"
    r"(?:sodium|na[ -]?ion|magnesium|zinc|potassium|钠|镁|锌|钾).{0,24}(?:solid[ -]?state|all[ -]?solid|固态)",
    re.I,
)
FLOW_RE = re.compile(r"液流|全钒|铁铬|铁硫|锌溴|redox[ -]?flow|flow[ -]?batter|vanadium.*flow", re.I)
PHYSICAL_RE = re.compile(
    r"抽水蓄能|压缩空气|液态空气|重力储能|飞轮储能|飞轮|储热|熔盐|相变储能|"
    r"pumped[ -]?(?:hydro|storage)|compressed[ -]?air|liquid[ -]?air|"
    r"gravity[ -]?storage|flywheel|thermal[ -]?(?:energy[ -]?)?storage|molten[ -]?salt",
    re.I,
)
SOLAR_RE = re.compile(
    r"光储|光伏.*储能|储能.*光伏|photovoltaic.*storage|solar\s*\+\s*storage|solar[- ]storage|solar[- ]and[- ]storage",
    re.I,
)
HYDROGEN_RE = re.compile(r"氢储能|绿氢|电解水制氢|储氢|氢能|hydrogen\s+storage|power[- ]to[- ]hydrogen|electrolyz", re.I)
ELECTROCHEM_RE = re.compile(
    r"钠离子|钠电|水系锌|锌离子|超级电容|金属空气|铅炭|"
    r"sodium[ -]?ion|na[ -]?ion|aqueous\s+zinc|zinc[ -]?ion|supercapacitor|metal[ -]?air|lead[ -]?carbon",
    re.I,
)
LONG_DURATION_RE = re.compile(
    r"长时储能|构网型|独立储能|电网侧储能|电源侧储能|电力现货|辅助服务|虚拟电厂|"
    r"long[ -]?duration|grid[ -]?forming|grid[ -]?scale|utility[ -]?scale|virtual\s+power\s+plant",
    re.I,
)

# Material/chemistry sub-tags (informational only; never equate material alone to full solid-state)
SUBTAG_PATTERNS = [
    ("硫化物电解质", re.compile(r"硫化物|sulfide|argyrodite|lgps|li6ps5", re.I)),
    ("氧化物电解质", re.compile(r"氧化物|oxide|llzo|latp|lagp|garnet", re.I)),
    ("卤化物电解质", re.compile(r"卤化物|halide", re.I)),
    ("聚合物电解质", re.compile(r"聚合物|polymer\s+electrolyte|\bspe\b|\bpeo\b", re.I)),
    ("锂金属负极", re.compile(r"锂金属|li[ -]?metal\s+anode|lithium[ -]?metal", re.I)),
    ("锂硫", re.compile(r"锂硫|lithium[ -]?sulfur|li[ -]?s\b", re.I)),
    ("磷酸铁锂", re.compile(r"磷酸铁锂|lifepo4|\blfp\b", re.I)),
    ("全钒液流", re.compile(r"全钒|vanadium", re.I)),
    ("铁铬液流", re.compile(r"铁铬|iron[ -]?chromium", re.I)),
    ("构网型", re.compile(r"构网型|grid[ -]?forming", re.I)),
]


# Policy status, doc number, and project stage extraction
DOC_NUMBER_RE = re.compile(
    r"([\u4e00-\u9fff]{2,10}[〔\[（(]\s*20\d{2}\s*[〕\]）)]\s*\d{1,5}\s*号)"
)
CAPACITY_RE = re.compile(
    r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:GWh|MWh|kWh|GW|MW)"
    r"(?:\s*/\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:GWh|MWh|kWh))?)",
    re.I,
)


@dataclass
class ClassificationResult:
    primary_category: str
    tech_tags: list[str]
    solid_state_status: str = "not_applicable"  # confirmed_all_solid | confirmed_non_all_solid | unverified | not_applicable
    sub_tags: list[str] = field(default_factory=list)
    needs_review: bool = False


DASH_TRANS = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-"})

NOISE_RE = re.compile(
    r"快递包装|"
    r"^\s*(?:correction|corrigendum|erratum|retraction|addendum)\s*(?:to|:|\b)|"
    r"^\s*喜报[｜|：:！!]|(?:获评|荣获).{0,10}瞪羚企业|圣诞树亮了|"
    r"^\s*Best\s+of\s+ESN\b|exclusive\s+Guest\s+Blogs|^\s*Sponsored\s*:|Podcast\s+episode|"
    r"深学细悟|学习贯彻.{0,20}全会|宣贯培训|党建引领|主题教育|慰问活动|工资总额|标识设计方案",
    re.I,
)
JUNK_VENUE_RE = re.compile(
    r"Journal\s+of\s+Chemical\s+Education|Applied\s+and\s+Computational\s+Engineering|"
    r"International\s+Journal\s+of\s+Creative\s+and\s+Open\s+Research|Zenodo",
    re.I,
)
PEROVSKITE_SOLAR_RE = re.compile(r"perovskite\s+solar\s+cell", re.I)
STORAGE_OVERRIDE_RE = re.compile(r"\bbatter|energy\s+storage|\bbess\b|supercapacitor|储能|蓄电池", re.I)
CYBER_FREQ_RE = re.compile(r"frequency\s+disturbances.*cyber-physical\s+power", re.I)
SUMMARY_LITHIUM_RE = re.compile(r"磷酸铁锂|\blfp\b|lifepo4|lithium[- ]ion|li[- ]ion|三元锂|锂离子电池", re.I)
SUMMARY_GRID_BESS_RE = re.compile(
    r"\bbess\b|battery\s+energy\s+storage|utility[- ]scale\s+(?:battery|storage)|"
    r"grid[- ]scale\s+(?:battery|storage)|capacity\s+market\s+auction|电网侧储能|独立储能|构网型储能|长时储能|\bldes\b",
    re.I,
)


def normalize_dashes(text: str) -> str:
    return (text or "").translate(DASH_TRANS)


def is_noise_item(title: str, summary: str = "", kind: str = "", source: str = "") -> bool:
    """Reject confirmed off-topic, PR fluff, non-policy propaganda, or junk-venue records."""
    t = normalize_dashes(title or "").strip()
    if not t:
        return True
    if NOISE_RE.search(t):
        return True
    if kind == "研究论文" and source and JUNK_VENUE_RE.search(source):
        return True
    if PEROVSKITE_SOLAR_RE.search(t) and not STORAGE_OVERRIDE_RE.search(t):
        return True
    if CYBER_FREQ_RE.search(t) and not STORAGE_OVERRIDE_RE.search(t):
        return True
    return False


def is_storage_relevant(title: str, summary: str = "", *, allow_policy_indirect: bool = False) -> bool:
    """Gate out unrelated general news/papers."""
    if is_noise_item(title, summary):
        return False
    text = normalize_dashes(f"{title or ''} {summary or ''}")
    if STORAGE_CORE_RE.search(text):
        return True
    if allow_policy_indirect and POLICY_INDIRECT_RE.search(normalize_dashes(title or "")):
        return True
    return False


def classify_tech(title: str, summary: str = "", suggested: str = "general") -> ClassificationResult:
    """Classify technology axis independently from content kind.

    Strict lithium solid-state rules:
    - All-solid-state lithium (including all-solid-state Li-S) ONLY when explicitly confirmed
      AND without semi-/quasi-/gel/liquid cues.
    - Non-lithium solid-state (Na/Mg/Zn/K/etc.) NEVER enters li-all-solid.
    - Ambiguous 'solid-state lithium' goes to li-other with solid_state_status='unverified'.
    """
    t = normalize_dashes((title or "").strip())
    s = normalize_dashes((summary or "").strip())
    text = f"{t} {s}" if s else t
    tags: list[str] = []
    sub_tags = [name for name, rx in SUBTAG_PATTERNS if rx.search(text)]
    solid_status = "not_applicable"
    needs_review = False

    t_li_check = re.sub(r"non[- ]?lithium|非锂", " ", t, flags=re.I)
    has_li = bool(LITHIUM_RE.search(t_li_check))
    has_non_li_solid = bool(NON_LI_SOLID_RE.search(t))
    # Title cues take priority over abstract so unrelated mentions in abstracts don't misclassify
    has_all_solid = bool(ALL_SOLID_RE.search(t))
    has_partial_solid = bool(PARTIAL_SOLID_RE.search(t))
    has_ambig_solid = bool(AMBIGUOUS_SOLID_RE.search(t))

    if has_non_li_solid and not (has_li and has_all_solid):
        tags.append("other-solid")
        solid_status = "not_applicable"

    if has_li:
        # Handle lithium-sulfur and lithium-metal strictly by battery configuration
        if has_partial_solid:
            tags.append("li-other")
            solid_status = "confirmed_non_all_solid"
        elif has_all_solid:
            tags.append("li-all-solid")
            solid_status = "confirmed_all_solid"
        elif has_ambig_solid:
            # Ambiguous title: check abstract only for explicit disambiguation
            abs_partial = bool(PARTIAL_SOLID_RE.search(s))
            abs_all = bool(ALL_SOLID_RE.search(s))
            if abs_partial:
                tags.append("li-other")
                solid_status = "confirmed_non_all_solid"
            elif abs_all and not abs_partial:
                tags.append("li-all-solid")
                solid_status = "confirmed_all_solid"
            else:
                tags.append("li-other")
                solid_status = "unverified"
                needs_review = True
        else:
            tags.append("li-other")
            if re.search(r"liquid|液态|li[ -]?ion|lithium[ -]?ion|锂离子|lfp|磷酸铁锂|ncm|三元|li[ -]?s\b|lithium[ -]?sulfur|锂硫", t_li_check, re.I):
                solid_status = "confirmed_non_all_solid"
            elif re.search(r"电池护照|battery\s+passport|results|earnings|财报|营收|业绩|q[1-4]\s+|stock|share|market|supply\s+chain|回收|recycling|演练|消防|火灾", t_li_check, re.I):
                solid_status = "not_applicable"
            elif re.search(r"batter|cell|electrolyte|cathode|anode|电池|电解质|正极|负极", t_li_check, re.I):
                solid_status = "unverified"
                needs_review = True
            else:
                solid_status = "not_applicable"
    elif has_all_solid and not has_non_li_solid:
        # Explicit all-solid-state without mentioning lithium or another metal in title
        if NON_LI_METAL_RE.search(t):
            tags.append("other-solid")
        elif re.search(r"电池|batter", t, re.I):
            tags.append("li-other")
            solid_status = "unverified"
            needs_review = True

    if FLOW_RE.search(t):
        tags.append("flow")
    if PHYSICAL_RE.search(t):
        tags.append("physical")
    if SOLAR_RE.search(t):
        tags.append("solar-storage")
    if HYDROGEN_RE.search(t):
        tags.append("hydrogen")
    if ELECTROCHEM_RE.search(t) and "other-solid" not in tags:
        tags.append("electrochemical")
    if LONG_DURATION_RE.search(t):
        tags.append("long-duration")

    # Summary fallback for non-solid-state industry/policy/report items to reduce over-broad 'general' bucket
    if not tags and s:
        if FLOW_RE.search(s):
            tags.append("flow")
        if PHYSICAL_RE.search(s):
            tags.append("physical")
        if SOLAR_RE.search(s):
            tags.append("solar-storage")
        if HYDROGEN_RE.search(s):
            tags.append("hydrogen")
        if ELECTROCHEM_RE.search(s):
            tags.append("electrochemical")
        if SUMMARY_LITHIUM_RE.search(s) and not AMBIGUOUS_SOLID_RE.search(s):
            tags.append("li-other")
            solid_status = "confirmed_non_all_solid"
        if LONG_DURATION_RE.search(s) or SUMMARY_GRID_BESS_RE.search(s):
            tags.append("long-duration")
    elif not tags and SUMMARY_GRID_BESS_RE.search(t):
        tags.append("long-duration")

    # Deduplicate while preserving priority order
    seen: set[str] = set()
    uniq_tags = [x for x in tags if not (x in seen or seen.add(x))]
    if not uniq_tags:
        if suggested and suggested != "li-all-solid":
            uniq_tags = [suggested]
        else:
            uniq_tags = ["general"]
            if suggested == "li-all-solid":
                needs_review = True
    return ClassificationResult(
        primary_category=uniq_tags[0],
        tech_tags=uniq_tags,
        solid_state_status=solid_status,
        sub_tags=sub_tags,
        needs_review=needs_review,
    )


def detect_policy_status(title: str, doc_type: str = "") -> str:
    text = f"{title or ''} {doc_type or ''}"
    if re.search(r"废止|失效|repeal", text, re.I):
        return "repealed"
    if re.search(r"征求意见|公开征求|意见稿|清单公示|项目公示|拟纳入.{0,20}公示|proposed\s+rule|call\s+for\s+feedback|draft\s+regulation|request\s+for\s+public\s+comments|consultation", text, re.I):
        return "consultation"
    if re.search(r"解读|答记者问|图解|一图读懂", text, re.I):
        return "interpretation"
    if re.search(r"草案|draft\b", text, re.I):
        return "draft"
    if re.search(r"已生效|现行有效|施行|effective\s+date", text, re.I):
        return "effective"
    if re.search(r"印发|发布|通知|批复|复函|办法|条例|规定|指导意见|实施意见|的意见|实施方案|行动方案|工作方案|监管规则|工作指引|执法案例|通报|final\s+rule|rule\b|notice|order", text, re.I):
        return "published"
    return "unknown"


def detect_project_stage(title: str, summary: str = "") -> str:
    text = f"{title or ''} {summary or ''}"
    if re.search(r"投产|投运|并网|竣工|commercial\s+operation|\bcod\b|commissioned|goes\s+online", text, re.I):
        return "commissioned"
    if re.search(r"开工|开建|封顶|吊装|在建|under\s+construction|breaks\s+ground|groundbreaking", text, re.I):
        return "under_construction"
    if re.search(r"招标|中标|采购|框采|集采|候选人|开标|拍卖|tender|auction|procurement|\brfp\b|contract\s+award", text, re.I):
        return "bidding"
    if re.search(r"签约|签署|达成合作|战略合作|协议|大单|ppa\b|offtake|signs\s+deal|agreement|supply\s+agreement", text, re.I):
        return "signed"
    if re.search(r"规划|拟建|备案|核准|环评|公示|计划建设|planned|proposes|approval|announces\s+plan", text, re.I):
        return "planned"
    return "unknown"


def extract_doc_number(text: str) -> str | None:
    m = DOC_NUMBER_RE.search(text or "")
    return re.sub(r"\s+", "", m.group(1)) if m else None


def extract_capacity(text: str) -> str | None:
    matches = CAPACITY_RE.findall(text or "")
    return " / ".join(dict.fromkeys(m.strip() for m in matches[:2])) if matches else None


def detect_language(text: str) -> str:
    if re.search(r"[\u4e00-\u9fff]", text or ""):
        return "zh"
    return "en"


def detect_policy_or_industry(title: str) -> str:
    """Split NEA/portal items accurately into policy vs report vs industry announcements."""
    t = title or ""
    if re.search(r"发展报告|白皮书|蓝皮书", t) and not re.search(r"解读|印发|通知", t):
        return "市场报告"
    if re.search(
        r"征求意见|印发|通知|办法|规范|规划|实施方案|行动方案|工作指引|条例|规定|批复|意见|答记者问|解读",
        t,
    ):
        return "政策文件"
    if re.search(r"项目|装机|并网|投产|招标|中标|签约|扩产|建档立卡|统计|同比|电量|情况的公告", t):
        return "产业动态"
    return "政策文件"
