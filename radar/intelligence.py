"""Executive intelligence enrichment: region inference, unit pricing, entities, journal tiers, scoring, and event clustering."""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

# Unit energy/power price patterns (explicitly unit-anchored to avoid matching generic money amounts)
PRICE_UNIT_RE = re.compile(
    r"(?:"
    r"\d+(?:\.\d+)?(?:\s*[-~～至]\s*\d+(?:\.\d+)?)?\s*元\s*/\s*(?:Wh|kWh|MWh|W|kW)"
    r"|(?:US\$|\$|€|£|A\$)\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*[-~–]\s*(?:US\$|\$|€|£|A\$)?\d+(?:,\d{3})*(?:\.\d+)?)?\s*/\s*(?:kWh|MWh|kW(?:-?(?:yr|year|month))?|MW)"
    r")",
    re.I,
)

# Capacity magnitude extractor in MWh / MW equivalent for importance scoring
_CAP_MAG_RE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(GWh|MWh|GW|MW)\b", re.I)

# Region inference patterns (ordered by specificity; applied to title first, then summary)
_REGION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("US", re.compile(
        r"\b(?:u\.s\.|u\.s\.a\.|united\s+states|american|texas|california|ercot|caiso|pjm|miso|nyiso|iso-ne|"
        r"ferc|doe\b|irs\b|section\s+232|section\s+301|ira\b|45x|48e|nevada|arizona|virginia|florida|new\s+york|ohio|georgia)\b|"
        r"美国|德州|加州|北美",
        re.I,
    )),
    ("UK", re.compile(
        r"\b(?:u\.k\.|united\s+kingdom|britain|british|england|scotland|wales|ofgem|neso|desnz|national\s+grid\s+eso|great\s+britain)\b|"
        r"英国",
        re.I,
    )),
    ("EU", re.compile(
        r"\b(?:eu\b|european\s+union|european\s+commission|europe|germany|german|bundesnetzagentur|bnetza|"
        r"italy|italian|terna|macse|spain|spanish|france|french|poland|polish|netherlands|dutch|belgium|sweden|finland|greece|romania|bulgaria|ireland|portugal|austria|hungary|czech|entso-e|acer)\b|"
        r"欧盟|欧洲|德国|意大利|西班牙|法国|波兰|荷兰|瑞典|希腊",
        re.I,
    )),
    ("AU", re.compile(
        r"\b(?:australia|australian|aemo|arena\b|nem\b|queensland|new\s+south\s+wales|nsw\b|victoria|south\s+australia|western\s+australia|tasmania|cis\b.*australia)\b|"
        r"澳大利亚|澳洲",
        re.I,
    )),
    ("IN", re.compile(
        r"\b(?:india|indian|seci\b|mnre\b|ntpc\b|cea\b.*india|gujarat|rajasthan|maharashtra)\b|印度",
        re.I,
    )),
    ("CN", re.compile(
        r"\b(?:china|chinese|prc\b|beijing|shanghai|guangdong|shandong|jiangsu|zhejiang|sichuan|xinjiang|inner\s+mongolia|gansu|qinghai|shanxi|hebei|ningxia)\b|"
        r"中国|全国|国务院|国家发改委|国家能源局|工信部|国家标准委|山东|广东|内蒙古|新疆|江苏|浙江|四川|河北|甘肃|青海|山西|宁夏|云南|湖北|湖南|安徽|河南|辽宁|吉林|黑龙江|福建|广西|贵州|重庆|天津|北京|上海",
        re.I,
    )),
]

# Tier-1 industry entities, regulators, and grid operators (canonical label -> regex)
ENTITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("宁德时代", re.compile(r"宁德时代|\bCATL\b", re.I)),
    ("比亚迪", re.compile(r"比亚迪|\bBYD\b", re.I)),
    ("阳光电源", re.compile(r"阳光电源|\bSungrow\b", re.I)),
    ("海博思创", re.compile(r"海博思创|\bHyperStrong\b", re.I)),
    ("亿纬锂能", re.compile(r"亿纬锂能|\bEVE\s+Energy\b", re.I)),
    ("海辰储能", re.compile(r"海辰(?:储能)?|\bHithium\b", re.I)),
    ("国轩高科", re.compile(r"国轩高科|\bGotion\b", re.I)),
    ("中车株洲所", re.compile(r"中车株洲所|中国中车|\bCRRC\b", re.I)),
    ("远景能源", re.compile(r"远景(?:能源|动力)|\bEnvision\s+(?:Energy|AESC)\b", re.I)),
    ("华为数字能源", re.compile(r"华为(?:数字能源)?|\bHuawei\s+Digital\s+Power\b", re.I)),
    ("阿特斯", re.compile(r"阿特斯|\bCanadian\s+Solar\b|\be-STORAGE\b", re.I)),
    ("国电南瑞", re.compile(r"国电南瑞|南瑞继保|\bNARI\b", re.I)),
    ("派能科技", re.compile(r"派能科技|\bPylontech\b", re.I)),
    ("瑞浦兰钧", re.compile(r"瑞浦兰钧|\bREPT\s+BATTERO\b", re.I)),
    ("楚能新能源", re.compile(r"楚能(?:新能源)?|\bCORNEX\b", re.I)),
    ("赣锋锂业", re.compile(r"赣锋|\bGanfeng\b", re.I)),
    ("天合储能", re.compile(r"天合(?:光能|储能)|\bTrina\s+Storage\b", re.I)),
    ("晶科储能", re.compile(r"晶科|\bJinkoSolar\b", re.I)),
    ("南网储能", re.compile(r"南网储能|南方电网", re.I)),
    ("国家电网", re.compile(r"国家电网|国网", re.I)),
    ("华能", re.compile(r"华能", re.I)),
    ("国家能源集团", re.compile(r"国家能源集团|国能信控", re.I)),
    ("国电投", re.compile(r"国家电投|国电投", re.I)),
    ("三峡集团", re.compile(r"三峡(?:能源|集团)", re.I)),
    ("中能建/中电建", re.compile(r"中国能建|中能建|中国电建|中电建", re.I)),
    ("Tesla", re.compile(r"\bTesla\b|特斯拉|Megapack", re.I)),
    ("Fluence", re.compile(r"\bFluence\b", re.I)),
    ("LGES", re.compile(r"\bLG\s+Energy\s+Solution\b|\bLGES\b", re.I)),
    ("SK On", re.compile(r"\bSK\s+On\b", re.I)),
    ("Samsung SDI", re.compile(r"\bSamsung\s+SDI\b|三星SDI", re.I)),
    ("Enphase", re.compile(r"\bEnphase\b", re.I)),
    ("Eos Energy", re.compile(r"\bEos\s+Energy\b", re.I)),
    ("Form Energy", re.compile(r"\bForm\s+Energy\b", re.I)),
    ("QuantumScape", re.compile(r"\bQuantumScape\b", re.I)),
    ("Solid Power", re.compile(r"\bSolid\s+Power\b", re.I)),
    ("Wärtsilä", re.compile(r"Wärtsilä|Wartsila", re.I)),
    ("Powin", re.compile(r"\bPowin\b", re.I)),
    ("Toyota", re.compile(r"\bToyota\b|丰田", re.I)),
    ("国家发改委", re.compile(r"国家发改委|国家发展改革委", re.I)),
    ("国家能源局", re.compile(r"国家能源局", re.I)),
    ("工信部", re.compile(r"工信部|工业和信息化部", re.I)),
    ("国家标准委", re.compile(r"国家标准委|全国标准信息", re.I)),
    ("DOE", re.compile(r"\bDOE\b|Department\s+of\s+Energy|美国能源部", re.I)),
    ("FERC", re.compile(r"\bFERC\b", re.I)),
    ("IRS/美国财政部", re.compile(r"\bIRS\b|Internal\s+Revenue\s+Service|Treasury\s+Department|美国财政部", re.I)),
    ("美国商务部/USTR", re.compile(r"Section\s+232|Section\s+301|\bUSTR\b|International\s+Trade\s+Administration|Commerce\s+Department|国家安全调查", re.I)),
    ("ERCOT", re.compile(r"\bERCOT\b", re.I)),
    ("CAISO", re.compile(r"\bCAISO\b", re.I)),
    ("PJM", re.compile(r"\bPJM\b", re.I)),
    ("欧盟委员会", re.compile(r"欧盟委员会|European\s+Commission", re.I)),
    ("Ofgem/DESNZ", re.compile(r"\bOfgem\b|\bDESNZ\b|\bNESO\b", re.I)),
    ("德国联邦网络局", re.compile(r"Bundesnetzagentur|\bBNetzA\b|德国联邦网络局", re.I)),
    ("Terna", re.compile(r"\bTerna\b|\bMACSE\b", re.I)),
    ("AEMO/ARENA", re.compile(r"\bAEMO\b|\bARENA\b", re.I)),
    ("IRENA", re.compile(r"\bIRENA\b|国际可再生能源署", re.I)),
    ("Ember", re.compile(r"\bEmber\b", re.I)),
    ("U.S. EIA", re.compile(r"\bEIA\b|Energy\s+Information\s+Administration", re.I)),
]

# Top-tier academic journals for energy storage / electrochemistry / materials
TOP_JOURNAL_RE = re.compile(
    r"\b(?:"
    r"Nature(?:\s+(?:Energy|Materials|Nanotechnology|Sustainability|Communications|Chemistry|Reviews\s+Materials))?"
    r"|Science(?:\s+Advances)?"
    r"|Joule|Cell|Matter|Chem"
    r"|Energy\s*(?:&|and)\s*Environmental\s+Science"
    r"|Advanced\s+(?:Materials|Energy\s+Materials|Functional\s+Materials)"
    r"|ACS\s+(?:Energy\s+Letters|Nano|Central\s+Science)"
    r"|Journal\s+of\s+the\s+American\s+Chemical\s+Society"
    r"|Angewandte\s+Chemie"
    r"|Energy\s+Storage\s+Materials"
    r"|Nano\s+Energy"
    r"|National\s+Science\s+Review"
    r"|Small(?:\s+Methods)?"
    r")\b",
    re.I,
)

FLUFF_PENALTY_RE = re.compile(
    r"Year\s+in\s+Review|Best\s+of\s+ESN|Guest\s+Blog|Q&A\s+series|Podcast|Webinar|"
    r"喜报|瞪羚企业|圣诞树|年度回顾|盘点|答记者问|一图读懂",
    re.I,
)

SAFETY_RE = re.compile(
    r"起火|火灾|爆炸|事故|热失控|召回|安全警示|应急处置|安全规范|安全技术规范|"
    r"\bfire\b|thermal\s+runaway|explosion|\brecall\b|safety\s+incident|safety\s+standard|UL\s*9540",
    re.I,
)
BIDDING_PRICE_RE = re.compile(
    r"招标|中标|框采|集采|候选人|报价|开标|元/Wh|元/kWh|容量拍卖|"
    r"\btender\b|\bauction\b|procurement|\brfp\b|contract\s+award|capacity\s+market\s+auction|pricing",
    re.I,
)
ORDER_CONTRACT_RE = re.compile(
    r"签约|签署|大单|供货协议|供应协议|采购协议|战略合作|中标合同|"
    r"supply\s+agreement|signs\s+(?:\d|deal|agreement|contract)|offtake|\bppa\b|tolling\s+agreement|order\s+for",
    re.I,
)
CAPITAL_EARNINGS_RE = re.compile(
    r"融资|收购|并购|上市|IPO|REITs|投建|扩产|基地|财报|业绩|年报|季报|半年报|投资建设|定增|"
    r"funding|series\s+[a-d]|acquir|acquisition|merger|\bipo\b|earnings|q[1-4]\s+20\d{2}|gigafactory|manufacturing\s+plant|form\s+(?:8-k|10-k|10-q)",
    re.I,
)
MICRO_REOPT_RE = re.compile(r"REopt|Housing\s+Board|Neighborhood\s+of|Service\s+Center", re.I)


def detect_region(title: str, summary: str = "", default: str = "INTL", *, force_override: bool = False) -> str:
    """Infer target geography from title (priority) then summary. Preserves authoritative fixed regions unless generic."""
    fixed_regions = {"CN", "US", "EU", "UK", "AU", "IN"}
    if default in fixed_regions and not force_override:
        return default
    t = title or ""
    s = summary or ""
    for code, rx in _REGION_PATTERNS:
        if rx.search(t):
            return code
    for code, rx in _REGION_PATTERNS:
        if rx.search(s):
            return code
    return default or "INTL"


def extract_price_info(title: str, summary: str = "") -> str | None:
    text = f"{title or ''} {summary or ''}"
    matches = [m.group(0).strip() for m in PRICE_UNIT_RE.finditer(text)]
    if not matches:
        return None
    uniq = list(dict.fromkeys(re.sub(r"\s+", "", x) for x in matches[:2]))
    return " / ".join(uniq)


def extract_entities(title: str, summary: str = "", source: str = "") -> list[str]:
    text = f"{title or ''} {summary or ''} {source or ''}"
    found: list[str] = []
    for label, rx in ENTITY_PATTERNS:
        if rx.search(text):
            found.append(label)
        if len(found) >= 5:
            break
    return found


def classify_journal_tier(source: str, publisher: str = "", is_preprint: bool = False) -> str:
    if is_preprint:
        return "preprint"
    text = f"{source or ''} {publisher or ''}"
    if TOP_JOURNAL_RE.search(text):
        return "top"
    return "standard"


def max_capacity_mwh(text: str) -> float:
    """Return rough maximum capacity magnitude (in MWh / MW numeric equivalent) mentioned in text."""
    best = 0.0
    for num_str, unit in _CAP_MAG_RE.findall(text or ""):
        try:
            val = float(num_str.replace(",", ""))
        except ValueError:
            continue
        u = unit.lower()
        if u in ("gwh", "gw"):
            val *= 1000.0
        if val > best:
            best = val
    return best


def classify_event_type(
    kind: str,
    title: str,
    summary: str = "",
    *,
    policy_status: str | None = None,
    project_stage: str | None = None,
    price_info: str | None = None,
    journal_tier: str = "standard",
    sub_kind: str | None = None,
) -> str:
    text = f"{title or ''} {summary or ''}"
    if kind == "政策文件":
        if sub_kind == "national-standard" or re.search(r"\bGB(?:/[TZ])?\s*\d|国标|技术规范", title or ""):
            return "standard"
        if policy_status == "consultation":
            return "consultation"
        return "policy_rule"
    if kind == "研究论文":
        if SAFETY_RE.search(title or ""):
            return "safety_incident"
        if journal_tier == "top":
            return "tech_breakthrough"
        return "tech_breakthrough"
    if kind == "市场报告":
        return "market_report"
    # Industry dynamics
    if SAFETY_RE.search(title or ""):
        return "safety_incident"
    if price_info or BIDDING_PRICE_RE.search(title or "") or project_stage == "bidding":
        return "bidding_price"
    if ORDER_CONTRACT_RE.search(title or "") or project_stage == "signed":
        return "order_contract"
    if CAPITAL_EARNINGS_RE.search(title or ""):
        return "capital_earnings"
    if project_stage in ("commissioned", "under_construction", "planned"):
        return "project_milestone"
    return "industry_update"


def score_importance(item: dict[str, Any]) -> tuple[int, str, list[str]]:
    """Compute explainable executive importance score (0-99), level (P0/P1/P2), and concise reason badges."""
    kind = item.get("kind") or ""
    tier = item.get("credibility_tier") or "S1"
    title = item.get("title") or ""
    summary = item.get("summary") or ""
    text = f"{title} {summary}"
    event_type = item.get("event_type") or ""
    policy_status = item.get("policy_status") or ""
    price_info = item.get("price_info") or ""
    cap_info = item.get("capacity_info") or ""
    solid_status = item.get("solid_state_status") or ""
    journal_tier = item.get("journal_tier") or "standard"
    entities = item.get("entities") or []
    if isinstance(entities, str):
        try:
            entities = json.loads(entities)
        except Exception:
            entities = []

    score = {"S0": 34, "S1": 24, "S2": 15}.get(tier, 15)
    reasons: list[str] = []

    if kind == "政策文件":
        if policy_status == "consultation":
            score += 34
            reasons.append("公开征求意见")
        elif event_type == "standard":
            score += 28
            reasons.append("国家标准")
        elif policy_status in ("published", "effective") and tier == "S0":
            score += 32
            reasons.append("官方政策")
        elif policy_status == "interpretation":
            score += 14
            reasons.append("官方解读")
        if re.search(r"十五五|Section\s+232|Section\s+301|45X|48E|电池法|关税|国家安全调查|项目管理规范|并网运行管理|容量电价|现货", text, re.I):
            score += 14
            reasons.append("关键监管规则")
    elif kind == "产业动态":
        if event_type == "safety_incident":
            score += 34
            reasons.append("安全警示")
        if price_info:
            score += 26
            reasons.append("披露报价")
        elif event_type == "bidding_price":
            score += 18
            reasons.append("招中标/拍卖")
        if event_type == "order_contract":
            score += 18
            reasons.append("大单签约")
        if event_type == "capital_earnings":
            score += 16
            reasons.append("资本/财报/扩产")
        mag = max_capacity_mwh(f"{cap_info} {title}")
        if mag >= 1000.0:
            score += 26
            reasons.append("GW级规模")
        elif mag >= 200.0:
            score += 14
            reasons.append("百兆瓦级")
        if re.search(r"Section\s+232|国家安全调查|补贴|电价改革|tariff\s+reform|欧盟电池护照|装机.*GWh", text, re.I):
            score += 16
            if "关键监管规则" not in reasons:
                reasons.append("重大市场变化")
    elif kind == "市场报告":
        if tier in ("S0", "S1") and not MICRO_REOPT_RE.search(title):
            score += 22
            reasons.append("权威报告")
        elif MICRO_REOPT_RE.search(title):
            score -= 16
    elif kind == "研究论文":
        if journal_tier == "top":
            score += 26
            reasons.append("顶刊突破")
        elif journal_tier == "preprint":
            score -= 6
        if solid_status == "confirmed_all_solid":
            score += 16
            reasons.append("全固态确认")

    if entities and kind in ("产业动态", "政策文件"):
        score += 8
    if item.get("date_quality") == "verified":
        score += 4
    if FLUFF_PENALTY_RE.search(title):
        score -= 22

    score = max(5, min(99, score))
    level = "P0" if score >= 70 else ("P1" if score >= 48 else "P2")
    return score, level, reasons[:3]


def enrich_item_intelligence(record: dict[str, Any], *, force_region: bool = False) -> dict[str, Any]:
    """Compute all structured intelligence fields for a record (non-destructive dict update)."""
    title = record.get("title") or ""
    summary = record.get("summary") or ""
    source = record.get("source") or ""
    publisher = record.get("publisher") or ""
    kind = record.get("kind") or "产业动态"

    region = detect_region(title, summary, record.get("region") or "INTL", force_override=force_region)
    price_info = record.get("price_info") or extract_price_info(title, summary)
    entities = extract_entities(title, summary, publisher)
    journal_tier = classify_journal_tier(source, publisher, bool(record.get("is_preprint"))) if kind == "研究论文" else "not_applicable"
    event_type = classify_event_type(
        kind,
        title,
        summary,
        policy_status=record.get("policy_status"),
        project_stage=record.get("project_stage"),
        price_info=price_info,
        journal_tier=journal_tier,
        sub_kind=record.get("sub_kind"),
    )
    enriched = {
        **record,
        "region": region,
        "price_info": price_info,
        "entities": entities,
        "journal_tier": journal_tier,
        "event_type": event_type,
    }
    score, level, reasons = score_importance(enriched)
    enriched["importance_score"] = score
    enriched["importance_level"] = level
    enriched["importance_reasons"] = reasons
    return enriched


_QUOTE_DOC_RE = re.compile(r"《([^》]{4,40})》")
_STOP_TOKENS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "after", "under", "about",
    "energy", "storage", "battery", "batteries", "power", "grid", "system", "systems", "new", "2025", "2026",
    "储能", "新型储能", "电池", "电力", "项目", "通知", "公告", "关于", "发展", "系统",
}


def _cluster_tokens(title: str) -> set[str]:
    norm = re.sub(r"[^\w\u4e00-\u9fff]+", " ", (title or "").lower())
    toks = set()
    for w in norm.split():
        if len(w) >= 3 and w not in _STOP_TOKENS:
            toks.add(w)
    # Also extract 2-4 char Chinese topic bigrams for short Chinese titles
    for seg in re.findall(r"[\u4e00-\u9fff]{4,}", title or ""):
        for n in (4,):
            for i in range(0, len(seg) - n + 1, 2):
                piece = seg[i : i + n]
                if piece not in _STOP_TOKENS:
                    toks.add(piece)
    return toks


def _days_apart(d1: str | None, d2: str | None) -> int:
    if not d1 or not d2:
        return 0
    try:
        a = dt.date.fromisoformat(d1[:10])
        b = dt.date.fromisoformat(d2[:10])
        return abs((a - b).days)
    except ValueError:
        return 999


def cluster_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cluster closely related items (e.g. policy + interpretations, or multi-outlet reports on the same event).

    Returns primary items in their original order, with `related_items` attached to primaries that absorb siblings.
    """
    if len(items) < 2:
        return items

    tier_rank = {"S0": 3, "S1": 2, "S2": 1}
    # Sort indices so highest authority / importance becomes cluster lead
    ranked_idx = sorted(
        range(len(items)),
        key=lambda i: (
            tier_rank.get(items[i].get("credibility_tier") or "S1", 0),
            0 if items[i].get("policy_status") == "interpretation" else 1,
            items[i].get("importance_score") or 0,
            items[i].get("published_at") or "",
        ),
        reverse=True,
    )

    doc_quote_owner: dict[str, int] = {}
    doc_num_owner: dict[str, int] = {}
    leads: list[int] = []
    lead_tokens: dict[int, set[str]] = {}
    absorbed: dict[int, list[dict[str, Any]]] = {}
    child_set: set[int] = set()

    for idx in ranked_idx:
        it = items[idx]
        title = it.get("title") or ""
        doc_num = (it.get("doc_number") or "").strip()
        quotes = _QUOTE_DOC_RE.findall(title)
        toks = _cluster_tokens(title)
        matched_lead: int | None = None

        if doc_num and doc_num in doc_num_owner:
            matched_lead = doc_num_owner[doc_num]
        if matched_lead is None:
            for q in quotes:
                if q in doc_quote_owner and _days_apart(it.get("published_at"), items[doc_quote_owner[q]].get("published_at")) <= 21:
                    matched_lead = doc_quote_owner[q]
                    break
        if matched_lead is None and len(toks) >= 3:
            for li in leads:
                other = items[li]
                if other.get("kind") != it.get("kind"):
                    continue
                if _days_apart(it.get("published_at"), other.get("published_at")) > 5:
                    continue
                lt = lead_tokens[li]
                if len(lt) < 3:
                    continue
                inter = toks & lt
                union = toks | lt
                if len(inter) >= 3 and (len(inter) / max(1, len(union))) >= 0.42:
                    matched_lead = li
                    break

        if matched_lead is not None:
            child_set.add(idx)
            absorbed.setdefault(matched_lead, []).append(
                {
                    "id": it.get("id"),
                    "title": it.get("title"),
                    "source": it.get("source"),
                    "url": it.get("url"),
                    "published_at": it.get("published_at"),
                    "policy_status": it.get("policy_status"),
                }
            )
        else:
            leads.append(idx)
            lead_tokens[idx] = toks
            if doc_num:
                doc_num_owner[doc_num] = idx
            for q in quotes:
                doc_quote_owner.setdefault(q, idx)

    out: list[dict[str, Any]] = []
    for idx, it in enumerate(items):
        if idx in child_set:
            continue
        if idx in absorbed:
            copy = dict(it)
            copy["related_items"] = absorbed[idx]
            out.append(copy)
        else:
            out.append(it)
    return out
