"""Market & technical report connectors: IRENA, OSTI (US DOE Labs), Ember, IEA (status monitor)."""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from typing import Any

from radar import config
from radar.connectors.base import ConnectorSpec, parse_any_date, parse_date_parts
from radar.http_client import fetch_url
from radar.storage import clean_text
from radar.taxonomy import is_storage_relevant


BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _fetch_irena_rss(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Primary IRENA connector using official Publications RSS 2.0 (day precision + abstracts)."""
    from radar.connectors.base import parse_rss_items

    url = "https://www.irena.org/iapi/rssfeed/Publications"
    resp = fetch_url(
        url,
        timeout=18,
        retries=1,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    entries = parse_rss_items(resp.text())
    records: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for e in entries:
        title = e["title"]
        summary = (e["summary"] or "").strip()
        if not title or not is_storage_relevant(title, summary, allow_policy_indirect=True):
            continue
        link = e["url"].split("?")[0]
        if link in seen_urls:
            continue
        seen_urls.add(link)
        pub_date, prec = parse_any_date(e["pub_raw"])
        is_zh = link.endswith("-ZH") or bool(re.search(r"[\u4e00-\u9fff]", title))
        records.append(
            {
                "title": title,
                "url": link,
                "source": "IRENA · 国际可再生能源署",
                "publisher": "IRENA",
                "kind": "市场报告",
                "sub_kind": "official-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "irena:rss-pubDate" if pub_date else None,
                "summary": summary[:700] or None,
                "region": "INTL",
                "language": "zh" if is_zh else "en",
                "credibility_tier": "S0",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def _fetch_irena_html(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Fallback IRENA HTML card parser retaining exact Month YYYY precision."""
    url = "https://www.irena.org/Publications"
    resp = fetch_url(
        url,
        timeout=18,
        retries=1,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    html_text = resp.text()
    blocks = html_text.split("<!-- Publication #START -->")[1:]
    records: list[dict[str, Any]] = []
    for raw_block in blocks:
        block = raw_block.split("<!-- Publication #END -->")[0]
        href_m = re.search(r'href=["\'](/Publications/[^"\']+)["\']', block)
        title_m = re.search(r"<h\d[^>]*>(.*?)</h\d>", block, re.S)
        date_m = re.search(r'class=["\'][^"\']*date[^"\']*["\'][^>]*>(.*?)<', block, re.S | re.I)
        if not href_m or not title_m:
            continue
        title = clean_text(title_m.group(1))
        if not title or not is_storage_relevant(title, allow_policy_indirect=True):
            continue
        pub_date, prec = parse_any_date(date_m.group(1) if date_m else "")
        full_url = urllib.parse.urljoin("https://www.irena.org", href_m.group(1))
        is_zh = full_url.endswith("-ZH") or bool(re.search(r"[\u4e00-\u9fff]", title))
        records.append(
            {
                "title": title,
                "url": full_url,
                "source": "IRENA · 国际可再生能源署",
                "publisher": "IRENA",
                "kind": "市场报告",
                "sub_kind": "official-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "irena:card-date" if pub_date else None,
                "region": "INTL",
                "language": "zh" if is_zh else "en",
                "credibility_tier": "S0",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(blocks)


def _fetch_irena_google_news(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Automated cloud-safe IRENA index via Google News public RSS scoped strictly to irena.org/Publications."""
    import xml.etree.ElementTree as ET

    queries = (
        "site:irena.org/Publications (storage OR battery) when:365d",
        "site:irena.org/Publications (storage OR battery OR power system) when:365d",
    )
    items: list[ET.Element] = []
    ok_calls = 0
    last_err: Exception | None = None
    for qstr in queries:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": qstr, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        )
        try:
            resp = fetch_url(
                url,
                timeout=18,
                retries=1,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            root = ET.fromstring(resp.text())
            items.extend(root.findall(".//item"))
            ok_calls += 1
        except Exception as exc:
            last_err = exc
    if ok_calls == 0 and last_err is not None:
        raise last_err
    records: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for it in items:
        src_el = it.find("source")
        src_url = (src_el.attrib.get("url", "") if src_el is not None else "").strip()
        src_host = (urllib.parse.urlsplit(src_url).hostname or "").lower()
        if src_host not in ("www.irena.org", "irena.org"):
            continue
        raw_title = clean_text(it.findtext("title", ""))
        title = re.sub(
            r"\s*[-–—]\s*(?:IRENA\s*[-–—]\s*)?(?:International Renewable Energy Agency(?:\s*\(IRENA\))?|IRENA)\s*$",
            "",
            raw_title,
            flags=re.I,
        ).strip()
        link = (it.findtext("link", "") or "").strip()
        if not title or not link:
            continue
        tkey = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())
        if tkey in seen_titles:
            continue
        # Scoped strictly to irena.org energy publications, so 'storage'/'battery' is unambiguous
        if not (is_storage_relevant(title, allow_policy_indirect=True) or re.search(r"\b(?:storage|batter\w*)\b", title, re.I)):
            continue
        seen_titles.add(tkey)
        pub_date, prec = parse_any_date(it.findtext("pubDate", ""))
        is_zh = bool(re.search(r"[\u4e00-\u9fff]", title))
        records.append(
            {
                "title": title,
                "url": link,
                "source": "IRENA · 国际可再生能源署(索引)",
                "publisher": "IRENA",
                "kind": "市场报告",
                "sub_kind": "official-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "google-news:irena-pubDate" if pub_date else None,
                "region": "INTL",
                "language": "zh" if is_zh else "en",
                "credibility_tier": "S0",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(items)


def fetch_irena_publications(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """IRENA publications: official RSS 2.0 -> HTML cards -> Google News public RSS index scoped to irena.org."""
    errors: list[Exception] = []
    for fn in (_fetch_irena_rss, _fetch_irena_html, _fetch_irena_google_news):
        try:
            records, candidates = fn(batch)
            if candidates > 0:
                return records, candidates
            errors.append(RuntimeError(f"{fn.__name__} returned 0 candidates"))
        except Exception as exc:
            errors.append(exc)
    raise errors[0] if errors else RuntimeError("IRENA all channels failed")


def fetch_osti_reports(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """US DOE OSTI Technical Reports (LBNL, NREL, PNNL, ANL, Sandia)."""
    params = urllib.parse.urlencode(
        {
            "q": "energy storage",
            "product_type": "Technical Report",
            "rows": 30,
            "sort": "publication_date desc",
        }
    )
    resp = fetch_url("https://www.osti.gov/api/v1/records?" + params, timeout=18, retries=1)
    text = resp.text().strip()
    if not text.startswith("["):
        raise RuntimeError("OSTI API 返回非 JSON 数组响应")
    rows = json.loads(text)
    records: list[dict[str, Any]] = []
    for it in rows:
        title = clean_text(it.get("title") or "")
        desc = clean_text(it.get("description") or "")[:700]
        if not title or not is_storage_relevant(title, desc):
            continue
        pub_date, prec = parse_any_date(it.get("publication_date"))
        links = it.get("links") or []
        landing = next((l.get("href") for l in links if l.get("rel") == "citation"), None)
        if not landing and links:
            landing = links[0].get("href")
        pdf_url = next((l.get("href") for l in links if "purl" in (l.get("href") or "")), None)
        if not landing:
            continue
        orgs = ", ".join((it.get("research_orgs") or [])[:2])
        records.append(
            {
                "title": title,
                "url": landing,
                "attachment_url": pdf_url,
                "doi": it.get("doi"),
                "source": f"DOE OSTI · {orgs[:36]}" if orgs else "DOE OSTI · 技术报告",
                "publisher": orgs or "U.S. DOE OSTI",
                "kind": "市场报告",
                "sub_kind": "technical-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "osti:publication_date" if pub_date else None,
                "summary": desc or None,
                "region": "US",
                "language": "en",
                "credibility_tier": "S0",
                "access_status": "open" if pdf_url else "metadata_only",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(rows)


def _fetch_ember_wp_api(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Primary Ember connector using official WordPress REST API (1 JSON request, day dates + excerpts)."""
    params = urllib.parse.urlencode(
        {
            "per_page": 25,
            "_fields": "id,date,modified,link,title,excerpt",
        }
    )
    url = "https://ember-energy.org/wp-json/wp/v2/insight_page?" + params
    resp = fetch_url(
        url,
        timeout=20,
        retries=2,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "application/json,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    rows = json.loads(resp.text())
    if not isinstance(rows, list):
        raise ValueError("Ember WP API 返回非 JSON 数组响应")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    rel_extra = re.compile(r"electricity\s+review|energy\s+transition\s+review|grid|battery|solar", re.I)
    for it in rows:
        href = str(it.get("link") or "").strip()
        title = clean_text((it.get("title") or {}).get("rendered") or "")
        summary = clean_text((it.get("excerpt") or {}).get("rendered") or "")[:600]
        if not href or not title:
            continue
        norm_href = href.rstrip("/")
        if norm_href in seen:
            continue
        if not (is_storage_relevant(title, summary, allow_policy_indirect=True) or rel_extra.search(title)):
            continue
        seen.add(norm_href)
        pub_date, prec = parse_any_date(it.get("date"))
        ev = "ember:wp-api-date" if pub_date else None
        records.append(
            {
                "title": title,
                "url": href,
                "source": "Ember · 能源智库报告",
                "publisher": "Ember",
                "kind": "市场报告",
                "sub_kind": "think-tank-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date and prec in ("day", "month") else "unverified",
                "date_evidence": ev,
                "summary": summary or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S1",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(rows)


def _fetch_ember_html(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Secondary Ember HTML listing parser (caps detail fetches to avoid triggering rate limits)."""
    url = "https://ember-energy.org/latest-insights/"
    resp = fetch_url(
        url,
        timeout=18,
        retries=1,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    html_text = resp.text()
    matches = re.findall(r'<a[^>]+href=["\'](https://ember-energy\.org/latest-insights/[^"\']+)["\'][^>]*>(.*?)</a>', html_text, re.S)
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    detail_fetches = 0
    for href, inner in matches:
        title = re.sub(r"^[\-\u2013\u2014•\s]+", "", clean_text(inner)).strip()
        norm_href = href.rstrip("/")
        if norm_href in seen or norm_href == url.rstrip("/"):
            continue
        if len(title) < 12 or not (
            is_storage_relevant(title, allow_policy_indirect=True)
            or re.search(r"electricity\s+review|energy\s+transition\s+review|grid|battery|solar", title, re.I)
        ):
            continue
        seen.add(norm_href)
        pub_date, prec = parse_any_date(title)
        ev = "ember:title-year" if prec == "year" else None
        summary = None
        if prec != "day" and detail_fetches < 3:
            detail_fetches += 1
            try:
                detail = fetch_url(href, timeout=14, retries=0, headers={"User-Agent": BROWSER_UA}).text()
                dm = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', detail, re.I)
                if dm:
                    summary = clean_text(dm.group(1))[:600]
                tm = re.search(r'"datePublished"\s*:\s*"([^"]+)"', detail)
                if tm:
                    dd, dp = parse_any_date(tm.group(1))
                    if dd:
                        pub_date, prec, ev = dd, dp, "ember:jsonld-datePublished"
            except Exception:
                pass
        records.append(
            {
                "title": title,
                "url": href,
                "source": "Ember · 能源智库报告",
                "publisher": "Ember",
                "kind": "市场报告",
                "sub_kind": "think-tank-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date and prec in ("day", "month") else "unverified",
                "date_evidence": ev,
                "summary": summary,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S1",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
        if len(records) >= 12:
            break
    return records, len(matches)


def _fetch_ember_google_news(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Cloud-safe automated Ember index via Google News RSS strictly scoped to ember-energy.org."""
    import xml.etree.ElementTree as ET

    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {
            "q": "site:ember-energy.org/latest-insights (battery OR storage OR electricity OR grid) when:365d",
            "hl": "en-US",
            "gl": "US",
            "ceid": "US:en",
        }
    )
    resp = fetch_url(
        url,
        timeout=18,
        retries=1,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    root = ET.fromstring(resp.text())
    items = root.findall(".//item")
    records: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    rel_extra = re.compile(r"electricity\s+review|energy\s+transition\s+review|grid|battery|storage|solar", re.I)
    for it in items:
        src_el = it.find("source")
        src_url = (src_el.attrib.get("url", "") if src_el is not None else "").strip()
        src_host = (urllib.parse.urlsplit(src_url).hostname or "").lower()
        if src_host not in ("ember-energy.org", "www.ember-energy.org"):
            continue
        raw_title = clean_text(it.findtext("title", ""))
        title = re.sub(r"\s*[-–—]\s*Ember(?:\s+Energy)?\s*$", "", raw_title, flags=re.I).strip()
        link = (it.findtext("link", "") or "").strip()
        if not title or not link:
            continue
        tkey = re.sub(r"[^a-z0-9]+", "", title.lower())
        if tkey in seen_titles:
            continue
        if not (is_storage_relevant(title, allow_policy_indirect=True) or rel_extra.search(title)):
            continue
        seen_titles.add(tkey)
        pub_date, prec = parse_any_date(it.findtext("pubDate", ""))
        records.append(
            {
                "title": title,
                "url": link,
                "source": "Ember · 能源智库报告(索引)",
                "publisher": "Ember",
                "kind": "市场报告",
                "sub_kind": "think-tank-report",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date and prec in ("day", "month") else "unverified",
                "date_evidence": "google-news:ember-pubDate" if pub_date else None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S1",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
        if len(records) >= 12:
            break
    return records, len(items)


def fetch_ember_insights(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Ember reports: official WP REST API -> capped HTML listing -> Google News public RSS index."""
    errors: list[Exception] = []
    for fn in (_fetch_ember_wp_api, _fetch_ember_html, _fetch_ember_google_news):
        try:
            records, candidates = fn(batch)
            if candidates > 0:
                return records, candidates
            errors.append(RuntimeError(f"{fn.__name__} returned 0 candidates"))
        except Exception as exc:
            errors.append(exc)
    raise errors[0] if errors else RuntimeError("Ember all channels failed")


def fetch_oecd_iea_reports(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """OECD official energy reports via Crossref Prefix 10.1787 API (note: prefix belongs to OECD; IEA direct API requires paid token)."""
    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 365))).isoformat()
    until = today.isoformat()
    queries = ["energy storage battery", "electricity grid renewable energy"]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen_dois: set[str] = set()
    extra_rel = re.compile(r"electricity|grid|renewable|hydrogen|battery|critical\s+minerals|clean\s+energy", re.I)
    for qterm in queries:
        params = urllib.parse.urlencode(
            {
                "query.title": qterm,
                "filter": f"from-pub-date:{start},until-pub-date:{until}",
                "sort": "relevance",
                "rows": 12,
                "select": "DOI,title,published,published-online,published-print,publisher,type,abstract",
            }
        )
        resp = fetch_url("https://api.crossref.org/prefixes/10.1787/works?" + params, timeout=24, retries=2)
        items = json.loads(resp.text()).get("message", {}).get("items", [])
        candidates += len(items)
        for it in items:
            doi = (it.get("DOI") or "").strip().lower()
            if not doi or doi in seen_dois:
                continue
            title = clean_text((it.get("title") or [""])[0])
            abstract = clean_text(it.get("abstract") or "")[:700]
            if not title or not (is_storage_relevant(title, abstract, allow_policy_indirect=True) or extra_rel.search(f"{title} {abstract}")):
                continue
            pub_obj = it.get("published-online") or it.get("published-print") or it.get("published") or {}
            parts = (pub_obj.get("date-parts") or [[]])[0]
            pub_date, prec = parse_date_parts(parts)
            ev = (
                "crossref-10.1787:published-online"
                if it.get("published-online")
                else ("crossref-10.1787:published-print" if it.get("published-print") else "crossref-10.1787:published")
            )
            publisher = clean_text(it.get("publisher") or "OECD / IEA")
            seen_dois.add(doi)
            records.append(
                {
                    "title": title,
                    "url": "https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                    "doi": doi,
                    "source": "OECD · 官方报告",
                    "publisher": publisher,
                    "kind": "市场报告",
                    "sub_kind": it.get("type") or "report",
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": ev if pub_date else None,
                    "summary": abstract or None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S0",
                    "access_status": "metadata_only",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    return records, candidates


def fetch_eia_today_rss(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """U.S. EIA Today in Energy RSS (keyless S0 feed); strictly filters to electricity/battery storage (excludes natural gas storage)."""
    from radar.connectors.base import parse_rss_items

    url = "https://www.eia.gov/rss/todayinenergy.xml"
    resp = fetch_url(url, timeout=16, retries=1)
    entries = parse_rss_items(resp.text())
    records: list[dict[str, Any]] = []
    for e in entries:
        title = e["title"]
        summary = e["summary"] or ""
        # Exclude gas-only briefs while keeping electric/battery/pumped-hydro/solar+storage briefs
        if re.search(r"natural\s+gas\s+storage", title, re.I) and not re.search(r"battery|bess|pumped|grid|electricity", title, re.I):
            continue
        if not is_storage_relevant(title, summary, allow_policy_indirect=False):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
        records.append(
            {
                "title": title,
                "url": e["url"],
                "source": "U.S. EIA · Today in Energy",
                "publisher": "U.S. Energy Information Administration",
                "kind": "市场报告",
                "sub_kind": "official-brief",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "eia:rss-pubDate" if pub_date else None,
                "summary": summary[:700] or None,
                "region": "US",
                "language": "en",
                "credibility_tier": "S0",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def get_report_connectors() -> list[ConnectorSpec]:
    return [
        ConnectorSpec("irena_publications", "IRENA · 国际可再生能源署报告", "市场报告", "https://www.irena.org/iapi/rssfeed/Publications", "en/zh", "INTL", "RSS(备HTML/索引)", "S0", fetch_irena_publications),
        ConnectorSpec("osti_reports", "DOE OSTI · 国家实验室报告", "市场报告", "https://www.osti.gov/api/v1/records", "en", "US", "API", "S0", fetch_osti_reports),
        ConnectorSpec("ember_insights", "Ember · 全球电力与储能报告", "市场报告", "https://ember-energy.org/wp-json/wp/v2/insight_page", "en", "INTL", "WP API(备HTML/索引)", "S1", fetch_ember_insights),
        ConnectorSpec("oecd_iea_reports", "OECD · 官方能源报告(DOI API 10.1787)", "市场报告", "https://api.crossref.org/prefixes/10.1787/works", "en", "INTL", "API", "S0", fetch_oecd_iea_reports),
        ConnectorSpec("eia_today_rss", "U.S. EIA · 官方能源简报RSS", "市场报告", "https://www.eia.gov/rss/todayinenergy.xml", "en", "US", "RSS", "S0", fetch_eia_today_rss),
    ]
