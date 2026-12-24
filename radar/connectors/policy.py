"""Policy connectors: Gov.cn JSON, NDRC, NEA, EU Energy RSS, US Federal Register."""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from typing import Any

from radar.connectors.base import ConnectorSpec, parse_any_date, parse_rss_items
from radar.http_client import fetch_url
from radar.storage import clean_text
from radar.taxonomy import (
    detect_policy_or_industry,
    detect_policy_status,
    extract_doc_number,
    is_storage_relevant,
)


def _extract_meta(html_text: str, name: str) -> str | None:
    m = re.search(rf'<meta[^>]+name=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']+)["\']', html_text, re.I)
    if not m:
        m = re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']{re.escape(name)}["\']', html_text, re.I)
    return clean_text(m.group(1)) if m else None


def fetch_gov_cn_json(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Official State Council latest policy JSON feed (replaces empty static HTML shell)."""
    url = "https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json"
    resp = fetch_url(url, timeout=18, retries=1)
    rows = json.loads(resp.text())
    if not isinstance(rows, list):
        raise RuntimeError("gov.cn JSON 结构异常")
    records: list[dict[str, Any]] = []
    for row in rows:
        title = clean_text(row.get("TITLE") or "")
        link = (row.get("URL") or "").strip()
        if not title or not link:
            continue
        if not is_storage_relevant(title, allow_policy_indirect=True):
            continue
        pub_date, prec = parse_any_date(row.get("DOCRELPUBTIME"))
        records.append(
            {
                "title": title,
                "url": urllib.parse.urljoin("https://www.gov.cn/zhengce/zuixin/", link),
                "source": "中国政府网 · 政策库",
                "publisher": "国务院 / 中国政府网",
                "kind": "政策文件",
                "sub_kind": "policy-official",
                "doc_number": extract_doc_number(title),
                "policy_status": detect_policy_status(title),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "gov.cn:DOCRELPUBTIME" if pub_date else None,
                "region": "CN",
                "language": "zh",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(rows)


def fetch_ndrc_policies(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """NDRC notices, planning docs, announcements, and official interpretations."""
    listings = [
        ("https://www.ndrc.gov.cn/xxgk/zcfb/tz/", "通知"),
        ("https://www.ndrc.gov.cn/xxgk/zcfb/ghxwj/", "规划文本"),
        ("https://www.ndrc.gov.cn/xwdt/tzgg/", "通知公告"),
        ("https://www.ndrc.gov.cn/xxgk/jd/jd/", "政策解读"),
    ]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_lists = 0
    last_err: Exception | None = None
    for list_url, sub_label in listings:
        try:
            resp = fetch_url(list_url, timeout=15, retries=1)
            ok_lists += 1
        except Exception as exc:
            last_err = exc
            continue
        html_text = resp.text()
        lis = re.findall(r"<li[^>]*>(.*?)</li>", html_text, re.S)
        for li in lis:
            am = re.search(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', li, re.S)
            if not am:
                continue
            candidates += 1
            href = am.group(1).strip()
            if href.startswith(("javascript:", "#")):
                continue
            title_attr = re.search(r'title=["\']([^"\']+)["\']', am.group(0), re.I)
            title = clean_text(title_attr.group(1) if title_attr else am.group(2))
            if not title or len(title) < 8:
                continue
            if not is_storage_relevant(title, allow_policy_indirect=True):
                continue
            full_url = urllib.parse.urljoin(list_url, href)
            if full_url in seen:
                continue
            seen.add(full_url)
            pub_date, prec = parse_any_date(li)
            ev = "ndrc:listing-date" if pub_date else None
            # Try URL path date fallback only if not found; prefer detail page meta
            if not pub_date:
                um = re.search(r"/t(20\d{2})(\d{2})(\d{2})_", full_url)
                if um:
                    pub_date, prec = f"{um.group(1)}-{um.group(2)}-{um.group(3)}", "day"
                    ev = "ndrc:url-date"
            if prec != "day":
                try:
                    detail = fetch_url(full_url, timeout=10, retries=0).text()
                    mdate = _extract_meta(detail, "PubDate")
                    if mdate:
                        dd, dp = parse_any_date(mdate)
                        if dd:
                            pub_date, prec, ev = dd, dp, "ndrc:meta-PubDate"
                except Exception:
                    pass
            records.append(
                {
                    "title": title,
                    "url": full_url,
                    "source": f"国家发改委 · {sub_label}",
                    "publisher": "国家发展改革委",
                    "kind": "政策文件",
                    "sub_kind": sub_label,
                    "doc_number": extract_doc_number(title),
                    "policy_status": "interpretation" if sub_label == "政策解读" else detect_policy_status(title),
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": ev,
                    "region": "CN",
                    "language": "zh",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_lists == 0 and last_err is not None:
        raise last_err
    return records, candidates


NEA_JSON_FEEDS = [
    ("https://www.nea.gov.cn/policy/ds_7290c82b05cc4d49be4971ade193edfc.json", "通知", "published"),
    ("https://www.nea.gov.cn/policy/ds_6db2ed2a0ae946d882bcc769494c99be.json", "公告", "published"),
    ("https://www.nea.gov.cn/policy/ds_694d98bc00ff4b8aa78ee2782c27acba.json", "政策解读", "interpretation"),
]


def fetch_nea_portal(target_kind: str, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Fetch NEA official JSON policy/notice/interpretation feeds plus homepage HTML fallback."""
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_sources = 0
    last_err: Exception | None = None

    for json_url, sub_label, default_status in NEA_JSON_FEEDS:
        try:
            resp = fetch_url(json_url, timeout=16, retries=1)
            rows = (json.loads(resp.text()).get("datasource") or [])[:80]
            ok_sources += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(rows)
        for row in rows:
            title = clean_text(row.get("showTitle") or row.get("title") or "")
            raw_link = (row.get("publishUrl") or "").strip()
            if not title or not raw_link or not (10 <= len(title) <= 200):
                continue
            if not is_storage_relevant(title, allow_policy_indirect=True):
                continue
            classified_kind = detect_policy_or_industry(title)
            if classified_kind != target_kind:
                continue
            full_url = urllib.parse.urljoin("https://www.nea.gov.cn/policy/", raw_link)
            if full_url.startswith("http://www.nea.gov.cn"):
                full_url = "https://" + full_url[len("http://"):]
            if full_url in seen:
                continue
            seen.add(full_url)
            pub_date, prec = parse_any_date(row.get("publishTime"))
            p_status = "interpretation" if sub_label == "政策解读" else detect_policy_status(title)
            if p_status == "unknown":
                p_status = default_status
            records.append(
                {
                    "title": title,
                    "url": full_url,
                    "source": f"国家能源局 · {'政策文件' if target_kind=='政策文件' else '产业公告'}",
                    "publisher": "国家能源局",
                    "kind": target_kind,
                    "sub_kind": f"nea-{sub_label}",
                    "doc_number": extract_doc_number(title) if target_kind == "政策文件" else None,
                    "policy_status": p_status if target_kind == "政策文件" else None,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "nea:json-publishTime" if pub_date else None,
                    "region": "CN",
                    "language": "zh",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )

    # Supplement with NEA homepage (captures freshest headline announcements before CMS JSON sync)
    try:
        url = "https://www.nea.gov.cn/"
        html_text = fetch_url(url, timeout=16, retries=1).text()
        ok_sources += 1
        items = re.findall(r"<li[^>]*>(.*?)</li>", html_text, re.S)
        for li in items:
            am = re.search(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', li, re.S)
            if not am:
                continue
            candidates += 1
            href = am.group(1).strip()
            if href.startswith(("javascript:", "#")):
                continue
            title = clean_text(am.group(2))
            if not (10 <= len(title) <= 200) or not is_storage_relevant(title, allow_policy_indirect=True):
                continue
            classified_kind = detect_policy_or_industry(title)
            if classified_kind != target_kind:
                continue
            full_url = urllib.parse.urljoin(url, href)
            if full_url.startswith("http://www.nea.gov.cn"):
                full_url = "https://" + full_url[len("http://"):]
            if full_url in seen:
                continue
            seen.add(full_url)
            pub_date, prec = parse_any_date(li)
            ev = "nea:listing-date" if pub_date else None
            if not pub_date:
                um = re.search(r"/(20\d{2})(\d{2})(\d{2})/", full_url)
                if um:
                    pub_date, prec = f"{um.group(1)}-{um.group(2)}-{um.group(3)}", "day"
                    ev = "nea:url-date"
            if prec != "day" and "nea.gov.cn" in urllib.parse.urlsplit(full_url).netloc.lower():
                try:
                    detail = fetch_url(full_url, timeout=10, retries=0).text()
                    mdate = _extract_meta(detail, "publishdate")
                    if mdate:
                        dd, dp = parse_any_date(mdate)
                        if dd:
                            pub_date, prec, ev = dd, dp, "nea:meta-publishdate"
                except Exception:
                    pass
            records.append(
                {
                    "title": title,
                    "url": full_url,
                    "source": f"国家能源局 · {'政策文件' if target_kind=='政策文件' else '产业公告'}",
                    "publisher": "国家能源局",
                    "kind": target_kind,
                    "sub_kind": "policy-nea" if target_kind == "政策文件" else "industry-nea",
                    "doc_number": extract_doc_number(title) if target_kind == "政策文件" else None,
                    "policy_status": detect_policy_status(title) if target_kind == "政策文件" else None,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": ev,
                    "region": "CN",
                    "language": "zh",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    except Exception as exc:
        last_err = exc

    if ok_sources == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_eu_energy_rss(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    url = "https://energy.ec.europa.eu/node/2/rss_en"
    resp = fetch_url(url, timeout=16, retries=1)
    entries = parse_rss_items(resp.text())
    records: list[dict[str, Any]] = []
    for e in entries:
        if not is_storage_relevant(e["title"], e["summary"], allow_policy_indirect=True):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
        records.append(
            {
                "title": e["title"],
                "url": e["url"],
                "source": "欧盟委员会能源总司 · RSS",
                "publisher": "European Commission DG Energy",
                "kind": "政策文件",
                "sub_kind": "eu-policy-news",
                "policy_status": detect_policy_status(e["title"]),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "eu-energy:rss-pubDate" if pub_date else None,
                "summary": e["summary"] or None,
                "region": "EU",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def fetch_federal_register(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """US DOE/FERC/IRS/Treasury/Commerce/USTR rules, proposed rules, Section 232/45X/48E notices."""
    query_sets = [
        [("conditions[term]", '"energy storage"'), ("per_page", "20"), ("order", "newest")],
        [("conditions[term]", '"battery storage"'), ("per_page", "15"), ("order", "newest")],
        [("conditions[term]", '"45X" OR "48E" OR "45Y"'), ("per_page", "15"), ("order", "newest")],
    ]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen_docs: set[str] = set()
    skip_re = re.compile(
        r"Combined Notice of Filings|Notice of Application|Sunshine Act|Passenger Equipment Safety|"
        r"Low-Speed Personal Transportation|Antidumping.*(?:Honey|Shrimp|Steel|Aluminum)|"
        r"Environmental Impact Statement.*(?:Forest|Highway|Rail)",
        re.I,
    )
    ok_calls = 0
    last_err: Exception | None = None
    for qparams in query_sets:
        try:
            resp = fetch_url(
                "https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode(qparams),
                timeout=16,
                retries=1,
            )
            results = json.loads(resp.text()).get("results", [])
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(results)
        for it in results:
            doc_num = (it.get("document_number") or "").strip()
            title = clean_text(it.get("title") or "")
            if not title or skip_re.search(title):
                continue
            if doc_num and doc_num in seen_docs:
                continue
            abstract = clean_text(it.get("abstract") or "")[:700]
            if "foreign-trade zone" in title.lower() and not re.search(r"battery|storage|lithium|sodium", f"{title} {abstract}", re.I):
                continue
            if not is_storage_relevant(title, abstract, allow_policy_indirect=True):
                continue
            if doc_num:
                seen_docs.add(doc_num)
            pub_date, prec = parse_any_date(it.get("publication_date"))
            doc_type = it.get("type") or ""
            agencies = ", ".join((a.get("name") or "") for a in (it.get("agencies") or [])[:2] if a.get("name"))
            records.append(
                {
                    "title": title,
                    "url": it.get("html_url") or "",
                    "source": "美国联邦公报 · DOE/FERC/财政/商务",
                    "publisher": agencies or "U.S. Federal Register",
                    "kind": "政策文件",
                    "sub_kind": doc_type or "federal-notice",
                    "doc_number": doc_num or None,
                    "policy_status": detect_policy_status(title, doc_type),
                    "effective_date": it.get("effective_on") or it.get("comments_close_on") or None,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "federalregister:publication_date" if pub_date else None,
                    "summary": abstract or None,
                    "attachment_url": it.get("pdf_url"),
                    "region": "US",
                    "language": "en",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_miit_policies(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """MIIT official policy & interpretation JSON search API (sorted newest first)."""
    base = "https://www.miit.gov.cn/search-front-server/api/search/info"
    queries = [
        ("58", "新型储能", "政策文件", "published"),
        ("58", "锂离子电池", "政策文件", "published"),
        ("58", "固态电池", "政策文件", "published"),
        ("57", "新型储能", "政策解读", "interpretation"),
    ]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for cateid, qterm, sub_label, default_status in queries:
        params = urllib.parse.urlencode(
            {
                "websiteid": "110000000000000",
                "scope": "basic",
                "q": qterm,
                "pg": "10",
                "cateid": cateid,
                "p": "1",
                "sort": "date",
            }
        )
        try:
            resp = fetch_url(f"{base}?{params}", timeout=15, retries=1, headers={"Referer": "https://www.miit.gov.cn/"})
            rows = (json.loads(resp.text()).get("data") or {}).get("searchResult", {}).get("dataResults") or []
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(rows)
        for row in rows:
            d = row.get("data") or {}
            title = clean_text(d.get("title_text") or d.get("title") or "")
            rel_url = (d.get("url") or "").strip()
            if not title or not rel_url:
                continue
            if not is_storage_relevant(title, allow_policy_indirect=True):
                continue
            full_url = urllib.parse.urljoin("https://www.miit.gov.cn", rel_url)
            if full_url in seen:
                continue
            seen.add(full_url)
            pub_date, prec = parse_any_date(d.get("jsearch_date"))
            if not pub_date and d.get("cdate"):
                try:
                    ts = int(d["cdate"]) / 1000.0
                    pub_date = dt.datetime.fromtimestamp(ts, tz=dt.timezone(dt.timedelta(hours=8))).date().isoformat()
                    prec = "day"
                except (ValueError, TypeError, OSError):
                    pass
            p_status = "interpretation" if cateid == "57" else detect_policy_status(title)
            if p_status == "unknown":
                p_status = default_status
            records.append(
                {
                    "title": title,
                    "url": full_url,
                    "source": f"工信部 · {sub_label}",
                    "publisher": "工业和信息化部",
                    "kind": "政策文件",
                    "sub_kind": sub_label,
                    "doc_number": extract_doc_number(title),
                    "policy_status": p_status,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "miit:jsearch_date" if pub_date else None,
                    "region": "CN",
                    "language": "zh",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_samr_standards(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """China National Standard Full-Text Open System (openstd.samr.gov.cn) for storage & solid-state GB/GB/T/GB/Z."""
    keywords = ["储能", "固态电池"]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for kw in keywords:
        url = (
            "https://openstd.samr.gov.cn/bzgk/std/std_list?"
            + urllib.parse.urlencode({"p.p1": "0", "p.p2": kw, "p.p90": "circulation_date", "p.p91": "desc"})
        )
        try:
            html_text = fetch_url(url, timeout=16, retries=1).text()
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        trs = re.findall(r"<tr[^>]*>\s*<td[^>]*>\s*\d+\s*</td>(.*?)</tr>", html_text, re.S)
        candidates += len(trs)
        for tr in trs:
            hcno_m = re.search(r"showInfo\(['\"]([A-F0-9]+)['\"]\)", tr)
            if not hcno_m:
                continue
            hcno = hcno_m.group(1)
            full_url = f"https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno={hcno}"
            if full_url in seen:
                continue
            tds = [clean_text(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            # Columns after index td: [0]=std_no, [1]=empty, [2]=empty, [3]=title, [4]=type, [5]=status, [6]=pub_date, [7]=eff_date
            if len(tds) < 7:
                continue
            std_no = tds[0]
            std_title = tds[3]
            if not std_no or not std_title:
                continue
            std_type = tds[4] if len(tds) > 4 else ""
            std_status = tds[5] if len(tds) > 5 else ""
            pub_raw = tds[6] if len(tds) > 6 else ""
            eff_raw = tds[7] if len(tds) > 7 else ""
            if not is_storage_relevant(std_title, allow_policy_indirect=False):
                continue
            seen.add(full_url)
            pub_date, prec = parse_any_date(pub_raw)
            eff_m = re.search(r"(20\d{2}-\d{2}-\d{2})", eff_raw)
            eff_date = eff_m.group(1) if eff_m else None
            p_status = "repealed" if "废止" in std_status else ("effective" if "现行" in std_status else "published")
            summary = f"{std_type} · 状态：{std_status}" + (f" · 实施日期：{eff_date}" if eff_date else "")
            records.append(
                {
                    "title": f"{std_no} 《{std_title}》",
                    "url": full_url,
                    "source": "国家标准委 · 国家标准",
                    "publisher": "全国标准信息公共服务平台 (SAMR)",
                    "kind": "政策文件",
                    "sub_kind": "national-standard",
                    "doc_number": std_no,
                    "policy_status": p_status,
                    "effective_date": eff_date,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "samr:circulation_date" if pub_date else None,
                    "summary": summary,
                    "region": "CN",
                    "language": "zh",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_uk_gov_energy(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """UK official GOV.UK Search API for DESNZ & Ofgem energy storage / LDES / grid rules."""
    queries = (
        "long duration electricity storage",
        "grid-scale battery storage",
    )
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for qterm in queries:
        params = urllib.parse.urlencode(
            [
                ("q", qterm),
                ("count", "15"),
                ("filter_organisations", "department-for-energy-security-and-net-zero"),
                ("filter_organisations", "office-of-gas-and-electricity-markets"),
            ]
        )
        try:
            resp = fetch_url("https://www.gov.uk/api/search.json?" + params, timeout=16, retries=1)
            results = json.loads(resp.text()).get("results", [])
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(results)
        for it in results:
            title = clean_text(it.get("title") or "")
            desc = clean_text(it.get("description") or "")[:600]
            rel_link = (it.get("link") or "").strip()
            if not title or not rel_link:
                continue
            full_url = urllib.parse.urljoin("https://www.gov.uk", rel_link)
            if full_url in seen:
                continue
            pub_date, prec = parse_any_date(it.get("public_timestamp"))
            if pub_date and pub_date < "2024-01-01":
                continue
            if not is_storage_relevant(title, desc, allow_policy_indirect=True):
                continue
            seen.add(full_url)
            fmt = str(it.get("content_store_document_type") or it.get("format") or "")
            records.append(
                {
                    "title": title,
                    "url": full_url,
                    "source": "英国能源部/Ofgem · GOV.UK",
                    "publisher": "UK DESNZ / Ofgem",
                    "kind": "政策文件",
                    "sub_kind": fmt or "uk-policy",
                    "policy_status": detect_policy_status(title, fmt),
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "gov.uk:public_timestamp" if pub_date else None,
                    "summary": desc or None,
                    "region": "UK",
                    "language": "en",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_au_arena_rss(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Australian Renewable Energy Agency (ARENA) official RSS for grid-forming / big battery / LDES policy & funding."""
    resp = fetch_url("https://arena.gov.au/feed/", timeout=16, retries=1)
    entries = parse_rss_items(resp.text())
    records: list[dict[str, Any]] = []
    for e in entries:
        if not is_storage_relevant(e["title"], e["summary"], allow_policy_indirect=True):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
        records.append(
            {
                "title": e["title"],
                "url": e["url"],
                "source": "澳大利亚 ARENA · 官方公告",
                "publisher": "Australian Renewable Energy Agency",
                "kind": "政策文件",
                "sub_kind": "au-agency-release",
                "policy_status": detect_policy_status(e["title"]),
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "arena:rss-pubDate" if pub_date else None,
                "summary": e["summary"] or None,
                "region": "AU",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def fetch_cnesa_policies(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """CNESA Policy Dynamics (column_id=3): covers China national/provincial storage rules & overseas regulatory updates."""
    from radar.intelligence import detect_region

    url = "https://www.cnesa.org/information/?column_id=3"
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
        title = clean_text(title_m.group(1) if title_m else inner)
        title = re.sub(r"\s*20\d{2}-\d{2}-\d{2}\s+\d{2}:\d{2}\s*$", "", title).strip()
        if len(title) < 8:
            continue
        seen.add(full_url)
        summary = clean_text(sum_m.group(1))[:600] if sum_m else None
        pub_date, prec = parse_any_date(date_m.group(1) if date_m else "")
        region = detect_region(title, summary or "", default="CN", force_override=True)
        records.append(
            {
                "title": title,
                "url": full_url,
                "source": "CNESA · 政策动态",
                "publisher": "中关村储能产业技术联盟",
                "kind": "政策文件",
                "sub_kind": "cnesa-policy",
                "doc_number": extract_doc_number(f"{title} {summary or ''}"),
                "policy_status": detect_policy_status(title),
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


def get_policy_connectors() -> list[ConnectorSpec]:
    return [
        ConnectorSpec("gov_cn_json", "中国政府网 · 政策库(JSON)", "政策文件", "https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json", "zh", "CN", "JSON API", "S0", fetch_gov_cn_json),
        ConnectorSpec("ndrc_policies", "国家发改委 · 政策与解读", "政策文件", "https://www.ndrc.gov.cn/xxgk/zcfb/tz/", "zh", "CN", "HTML列表+详情Meta", "S0", fetch_ndrc_policies),
        ConnectorSpec("nea_policies", "国家能源局 · 政策通知(JSON+首页)", "政策文件", "https://www.nea.gov.cn/policy/tz.htm", "zh", "CN", "官方JSON+首页", "S0", lambda w, b: fetch_nea_portal("政策文件", b)),
        ConnectorSpec("miit_policies", "工信部 · 政策文件与解读", "政策文件", "https://www.miit.gov.cn/search-front-server/api/search/info", "zh", "CN", "JSON检索API", "S0", fetch_miit_policies),
        ConnectorSpec("samr_standards", "国家标准委 · 储能与固态国标", "政策文件", "https://openstd.samr.gov.cn/bzgk/std/std_list", "zh", "CN", "HTML列表解析", "S0", fetch_samr_standards),
        ConnectorSpec("cnesa_policies", "CNESA · 国内外储能政策动态", "政策文件", "https://www.cnesa.org/information/?column_id=3", "zh", "CN", "HTML列表解析", "S1", fetch_cnesa_policies),
        ConnectorSpec("eu_energy_rss", "欧盟委员会能源总司 · RSS", "政策文件", "https://energy.ec.europa.eu/node/2/rss_en", "en", "EU", "RSS", "S0", fetch_eu_energy_rss),
        ConnectorSpec("uk_gov_energy", "英国能源部/Ofgem · GOV.UK API", "政策文件", "https://www.gov.uk/api/search.json", "en", "UK", "JSON API", "S0", fetch_uk_gov_energy),
        ConnectorSpec("au_arena_rss", "澳大利亚 ARENA · 官方公告RSS", "政策文件", "https://arena.gov.au/feed/", "en", "AU", "RSS", "S0", fetch_au_arena_rss),
        ConnectorSpec("federal_register", "美国联邦公报 · DOE/FERC/财政/商务", "政策文件", "https://www.federalregister.gov/api/v1/documents.json", "en", "US", "API", "S0", fetch_federal_register),
    ]
