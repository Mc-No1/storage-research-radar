"""Industry connectors: CNESA (projects/companies/market/insights), CNINFO A-share disclosures, SEC EDGAR, NEA, ESN, PV Magazine, Utility Dive, RenewEconomy, Canary Media."""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from typing import Any

from radar import config
from radar.connectors.base import ConnectorSpec, parse_any_date, parse_rss_items
from radar.connectors.policy import fetch_nea_portal
from radar.http_client import fetch_url
from radar.intelligence import detect_region
from radar.storage import clean_text
from radar.taxonomy import detect_project_stage, extract_capacity, is_noise_item, is_storage_relevant

# Curated China A-share energy storage leaders for official CNINFO exchange disclosures (100% free S0 public API)
CNINFO_LEADERS = [
    ("300750", "GD165627", "宁德时代"),
    ("300274", "9900021300", "阳光电源"),
    ("002594", "gshk0001211", "比亚迪"),
    ("300014", "9900008311", "亿纬锂能"),
    ("688411", "9900059116", "海博思创"),
    ("002074", "9900001001", "国轩高科"),
    ("688472", "9900032673", "阿特斯"),
    ("600406", "gssh0600406", "国电南瑞"),
    ("688063", "fzqy1027385", "派能科技"),
]
_CNINFO_SKIP_RE = re.compile(
    r"股东大会|股东会|法律意见书|独立董事|股票期权|股权激励|限制性股票|关联交易|董监高|监事会|董事会.*决议|"
    r"担保|质押|减持|公司章程|核查意见|保荐|辞职|聘任|职工代表|分红|派息|募集资金.*存放|募投项目延期|"
    r"理财|闲置资金|续聘会计师|证券事务代表|可转债.*转股|回购.*进展|回购.*通知债权人|回购.*前十大",
)
_CNINFO_KEEP_RE = re.compile(
    r"中标|合同|订单|项目|投资|扩产|基地|产能|收购|并购|业绩|年度报告|半年度报告|季度报告|固态|储能|战略合作|合资|出海|工厂",
)

# Curated US-listed pure-play storage & solid-state battery leaders for official SEC EDGAR filings (S0 free API)
SEC_LEADERS = [
    ("0001868941", "Fluence Energy (FLNC)"),
    ("0001805077", "Eos Energy (EOSE)"),
    ("0001811414", "QuantumScape (QS)"),
    ("0001844862", "Solid Power (SLDP)"),
]


def fetch_cnesa(column_id: int, label: str, batch: str, *, global_region: bool = False) -> tuple[list[dict[str, Any]], int]:
    """CNESA official China Energy Storage Alliance columns."""
    url = f"https://www.cnesa.org/information/?column_id={column_id}"
    resp = fetch_url(url, timeout=16, retries=1)
    html_text = resp.text()
    blocks = re.findall(r'<a[^>]+href=["\'](/information/detail/\?[^"\']+)["\'][^>]*>(.*?)</a>', html_text, re.S)
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for href, inner in blocks:
        full_url = urllib.parse.urljoin("https://www.cnesa.org", href)
        if full_url in seen:
            continue
        title_m = re.search(r'<div[^>]*class=["\'][^"\']*text-bar1[^"\']*["\'][^>]*>(.*?)</div>', inner, re.S)
        date_m = re.search(r"(20\d{2}-\d{2}-\d{2})", inner)
        sum_m = re.search(r'<div[^>]*class=["\'][^"\']*text-bar3[^"\']*["\'][^>]*>(.*?)</div>', inner, re.S)
        raw_title = title_m.group(1) if title_m else inner
        title = clean_text(raw_title)
        title = re.sub(r"\s*20\d{2}-\d{2}-\d{2}\s+\d{2}:\d{2}\s*$", "", title).strip()
        if len(title) < 8 or is_noise_item(title, "", "产业动态"):
            continue
        seen.add(full_url)
        summary = clean_text(sum_m.group(1))[:600] if sum_m else None
        pub_date, prec = parse_any_date(date_m.group(1) if date_m else "")
        region = detect_region(title, summary or "", default="CN", force_override=global_region)
        records.append(
            {
                "title": title,
                "url": full_url,
                "source": f"CNESA · {label}",
                "publisher": "中关村储能产业技术联盟",
                "kind": "产业动态",
                "sub_kind": label,
                "project_stage": detect_project_stage(title, summary or ""),
                "capacity_info": extract_capacity(f"{title} {summary or ''}"),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "cnesa:listing-date" if pub_date else None,
                "summary": summary,
                "region": region,
                "language": "zh",
                "credibility_tier": "S1",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(blocks)


def fetch_cninfo_disclosures(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """CNINFO (巨潮资讯网) official A-share material disclosures for top China energy storage leaders."""
    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 45))).isoformat()
    se_date = f"{start}~{today.isoformat()}"
    stock_param = ";".join(f"{code},{oid}" for code, oid, _ in CNINFO_LEADERS)
    body = urllib.parse.urlencode(
        {
            "pageNum": 1,
            "pageSize": 50,
            "column": "szse",
            "tabName": "fulltext",
            "stock": stock_param,
            "searchkey": "",
            "seDate": se_date,
            "isHLtitle": "false",
        }
    ).encode("utf-8")
    resp = fetch_url(
        "https://www.cninfo.com.cn/new/hisAnnouncement/query",
        timeout=16,
        retries=1,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": "https://www.cninfo.com.cn/"},
        data=body,
        method="POST",
    )
    anns = json.loads(resp.text()).get("announcements") or []
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for a in anns:
        sec_name = clean_text(a.get("secName") or "")
        raw_title = clean_text(a.get("announcementTitle") or "")
        if not raw_title or _CNINFO_SKIP_RE.search(raw_title) or not _CNINFO_KEEP_RE.search(raw_title):
            continue
        adj_url = (a.get("adjunctUrl") or "").strip()
        ann_id = str(a.get("announcementId") or "").strip()
        sec_code = str(a.get("secCode") or "").strip()
        if not adj_url:
            continue
        pdf_url = urllib.parse.urljoin("https://static.cninfo.com.cn/", adj_url)
        page_url = (
            f"https://www.cninfo.com.cn/new/disclosure/detail?stockCode={sec_code}&announcementId={ann_id}"
            if sec_code and ann_id
            else pdf_url
        )
        if page_url in seen:
            continue
        seen.add(page_url)
        pub_date, prec = None, "unknown"
        ts_ms = a.get("announcementTime")
        if ts_ms:
            try:
                pub_date = dt.datetime.fromtimestamp(int(ts_ms) / 1000.0, tz=config.TZ).date().isoformat()
                prec = "day"
            except (ValueError, TypeError, OSError):
                pass
        full_title = f"【{sec_name}】{raw_title}" if sec_name and sec_name not in raw_title else raw_title
        records.append(
            {
                "title": full_title,
                "url": page_url,
                "attachment_url": pdf_url,
                "source": "巨潮资讯网 · 龙头公告",
                "publisher": f"交易所披露 · {sec_name}" if sec_name else "巨潮资讯网",
                "kind": "产业动态",
                "sub_kind": "exchange-disclosure",
                "project_stage": detect_project_stage(full_title),
                "capacity_info": extract_capacity(full_title),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "cninfo:announcementTime" if pub_date else None,
                "summary": f"A股上市公司（{sec_code} {sec_name}）交易所官方披露公告，点击附件可查阅正式 PDF 原文。",
                "region": "CN",
                "language": "zh",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(anns)


def fetch_sec_edgar_filings(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """U.S. SEC EDGAR official 8-K/10-K/10-Q filings for pure-play public energy storage & solid-state leaders."""
    cutoff = (config.shanghai_now().date() - dt.timedelta(days=max(window_days, 60))).isoformat()
    sec_ua = "StorageResearchRadar/3.0 (public-energy-storage-research)"
    records: list[dict[str, Any]] = []
    candidates = 0
    ok_calls = 0
    last_err: Exception | None = None
    for cik, company_label in SEC_LEADERS:
        url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        try:
            resp = fetch_url(url, timeout=16, retries=1, headers={"User-Agent": sec_ua, "Accept": "application/json"})
            recent = (json.loads(resp.text()).get("filings") or {}).get("recent") or {}
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        forms = recent.get("form") or []
        dates = recent.get("filingDate") or []
        accs = recent.get("accessionNumber") or []
        docs = recent.get("primaryDocument") or []
        descs = recent.get("primaryDocDescription") or []
        candidates += min(len(forms), 20)
        cik_int = str(int(cik))
        picked = 0
        for form, fdate, acc, pdoc, desc in zip(forms, dates, accs, docs, descs):
            if form not in ("8-K", "10-K", "10-Q"):
                continue
            if not fdate or fdate < cutoff:
                continue
            acc_clean = acc.replace("-", "")
            filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{pdoc}" if pdoc else f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/"
            form_zh = {"8-K": "重大事项 (8-K)", "10-K": "年度报告 (10-K)", "10-Q": "季度报告 (10-Q)"}.get(form, form)
            desc_clean = clean_text(desc or "")
            redundant = desc_clean.upper() in ("", form, f"FORM {form}", "8-K", "10-K", "10-Q", "FORM 8-K", "FORM 10-K", "FORM 10-Q")
            title = f"{company_label} files SEC Form {form}" + ("" if redundant else f": {desc_clean}")
            zh_summary = f"{company_label} 向美国证监会（SEC）提交官方 {form_zh} 披露文件（提交日期 {fdate}）。"
            records.append(
                {
                    "title": title,
                    "url": filing_url,
                    "source": "SEC EDGAR · 美股储能龙头披露",
                    "publisher": company_label,
                    "kind": "产业动态",
                    "sub_kind": f"sec-{form.lower()}",
                    "published_at": fdate,
                    "published_precision": "day",
                    "date_quality": "verified",
                    "date_evidence": "sec-edgar:filingDate",
                    "summary": zh_summary,
                    "summary_zh": zh_summary,
                    "region": "US",
                    "language": "en",
                    "credibility_tier": "S0",
                    "verification_status": "verified",
                    "ingest_batch": batch,
                }
            )
            picked += 1
            if picked >= 3:
                break
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def _fetch_industry_rss(
    url: str,
    source_name: str,
    publisher: str,
    batch: str,
    *,
    default_region: str = "INTL",
    strict_filter: bool = True,
    max_items: int = 45,
) -> tuple[list[dict[str, Any]], int]:
    resp = fetch_url(url, timeout=16, retries=1)
    entries = parse_rss_items(resp.text())[:max_items]
    records: list[dict[str, Any]] = []
    for e in entries:
        if is_noise_item(e["title"], e["summary"], "产业动态", source_name):
            continue
        if strict_filter and not is_storage_relevant(e["title"], e["summary"]):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
        region = detect_region(e["title"], e["summary"], default=default_region)
        records.append(
            {
                "title": e["title"],
                "url": e["url"],
                "source": source_name,
                "publisher": publisher,
                "kind": "产业动态",
                "sub_kind": "industry-news",
                "project_stage": detect_project_stage(e["title"], e["summary"]),
                "capacity_info": extract_capacity(f"{e['title']} {e['summary']}"),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": f"{publisher}:rss-pubDate" if pub_date else None,
                "summary": e["summary"] or None,
                "region": region,
                "language": "en",
                "credibility_tier": "S2",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def get_industry_connectors() -> list[ConnectorSpec]:
    return [
        ConnectorSpec("cnesa_projects", "CNESA · 储能项目动态", "产业动态", "https://www.cnesa.org/information/?column_id=69", "zh", "CN", "HTML列表解析", "S1", lambda w, b: fetch_cnesa(69, "项目动态", b)),
        ConnectorSpec("cnesa_companies", "CNESA · 储能企业动态", "产业动态", "https://www.cnesa.org/information/?column_id=4", "zh", "CN", "HTML列表解析", "S1", lambda w, b: fetch_cnesa(4, "企业动态", b)),
        ConnectorSpec("cnesa_market", "CNESA · 国内外市场动态", "产业动态", "https://www.cnesa.org/information/?column_id=2", "zh", "INTL", "HTML列表解析", "S1", lambda w, b: fetch_cnesa(2, "市场动态", b, global_region=True)),
        ConnectorSpec("cnesa_insights", "CNESA · 产业观察与月度装机", "产业动态", "https://www.cnesa.org/information/?column_id=58", "zh", "CN", "HTML列表解析", "S1", lambda w, b: fetch_cnesa(58, "产业观察", b, global_region=True)),
        ConnectorSpec("cninfo_disclosures", "巨潮资讯网 · A股储能龙头公告", "产业动态", "https://www.cninfo.com.cn/new/hisAnnouncement/query", "zh", "CN", "交易所JSON API", "S0", fetch_cninfo_disclosures),
        ConnectorSpec("sec_edgar_filings", "SEC EDGAR · 美股储能龙头披露", "产业动态", "https://data.sec.gov/submissions/", "en", "US", "SEC官方JSON API", "S0", fetch_sec_edgar_filings),
        ConnectorSpec("nea_industry", "国家能源局 · 产业与装机公告", "产业动态", "https://www.nea.gov.cn/policy/gg.htm", "zh", "CN", "官方JSON+首页", "S0", lambda w, b: fetch_nea_portal("产业动态", b)),
        ConnectorSpec("energy_storage_news", "Energy-Storage.news · RSS", "产业动态", "https://www.energy-storage.news/feed/", "en", "INTL", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.energy-storage.news/feed/", "Energy-Storage.news", "Energy-Storage.news", b, default_region="INTL", strict_filter=False)),
        ConnectorSpec("pv_magazine_rss", "PV Magazine · 储能动态RSS", "产业动态", "https://www.pv-magazine.com/feed/", "en", "INTL", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.pv-magazine.com/feed/", "PV Magazine", "PV Magazine", b, default_region="INTL", strict_filter=True)),
        ConnectorSpec("utility_dive_rss", "Utility Dive · 电网储能RSS", "产业动态", "https://www.utilitydive.com/feeds/news/", "en", "US", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.utilitydive.com/feeds/news/", "Utility Dive", "Utility Dive", b, default_region="US", strict_filter=True)),
        ConnectorSpec("canary_media_rss", "Canary Media · 美国电网与储能RSS", "产业动态", "https://www.canarymedia.com/rss.rss", "en", "US", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.canarymedia.com/rss.rss", "Canary Media", "Canary Media", b, default_region="US", strict_filter=True)),
        ConnectorSpec("reneweconomy_rss", "RenewEconomy · 澳洲大型储能RSS", "产业动态", "https://reneweconomy.com.au/feed/", "en", "AU", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://reneweconomy.com.au/feed/", "RenewEconomy", "RenewEconomy", b, default_region="AU", strict_filter=True)),
    ]
