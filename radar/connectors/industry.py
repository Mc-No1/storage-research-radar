"""Industry connectors: CNESA, NEA industry notices, Energy-Storage.news RSS, PV Magazine RSS, Utility Dive RSS."""
from __future__ import annotations

import re
import urllib.parse
from typing import Any

from radar.connectors.base import ConnectorSpec, parse_any_date, parse_rss_items
from radar.connectors.policy import fetch_nea_portal
from radar.http_client import fetch_url
from radar.storage import clean_text
from radar.taxonomy import detect_project_stage, extract_capacity, is_storage_relevant


def fetch_cnesa(column_id: int, label: str, batch: str) -> tuple[list[dict[str, Any]], int]:
    """CNESA official China Energy Storage Alliance project/company feeds."""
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
        # Strip trailing timestamp if leaked into outer wrapper
        title = re.sub(r"\s*20\d{2}-\d{2}-\d{2}\s+\d{2}:\d{2}\s*$", "", title).strip()
        if len(title) < 8:
            continue
        seen.add(full_url)
        summary = clean_text(sum_m.group(1))[:600] if sum_m else None
        pub_date, prec = parse_any_date(date_m.group(1) if date_m else "")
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
                "region": "CN",
                "language": "zh",
                "credibility_tier": "S1",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(blocks)


def _fetch_industry_rss(
    url: str, source_name: str, publisher: str, batch: str, *, strict_filter: bool = True, max_items: int = 45
) -> tuple[list[dict[str, Any]], int]:
    resp = fetch_url(url, timeout=16, retries=1)
    entries = parse_rss_items(resp.text())[:max_items]
    records: list[dict[str, Any]] = []
    for e in entries:
        if strict_filter and not is_storage_relevant(e["title"], e["summary"]):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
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
                "region": "INTL",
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
        ConnectorSpec("nea_industry", "国家能源局 · 产业与装机公告", "产业动态", "https://www.nea.gov.cn/", "zh", "CN", "HTML列表+详情Meta", "S0", lambda w, b: fetch_nea_portal("产业动态", b)),
        ConnectorSpec("energy_storage_news", "Energy-Storage.news · RSS", "产业动态", "https://www.energy-storage.news/feed/", "en", "INTL", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.energy-storage.news/feed/", "Energy-Storage.news", "Energy-Storage.news", b, strict_filter=False)),
        ConnectorSpec("pv_magazine_rss", "PV Magazine · 储能动态RSS", "产业动态", "https://www.pv-magazine.com/feed/", "en", "INTL", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.pv-magazine.com/feed/", "PV Magazine", "PV Magazine", b, strict_filter=True)),
        ConnectorSpec("utility_dive_rss", "Utility Dive · 电网储能RSS", "产业动态", "https://www.utilitydive.com/feeds/news/", "en", "US", "RSS", "S2", lambda w, b: _fetch_industry_rss("https://www.utilitydive.com/feeds/news/", "Utility Dive", "Utility Dive", b, strict_filter=True)),
    ]
