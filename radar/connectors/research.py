"""Research connectors: Crossref (fixed), OpenAlex, Europe PMC, Nature Energy RSS, Joule RSS."""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from typing import Any

from radar import config
from radar.connectors.base import ConnectorSpec, parse_any_date, parse_date_parts, parse_rss_items
from radar.http_client import fetch_url
from radar.storage import clean_text
from radar.taxonomy import is_storage_relevant

CROSSREF_QUERIES = [
    ("li-all-solid", "all-solid-state lithium battery"),
    ("li-other", "lithium-ion battery cathode electrolyte"),
    ("other-solid", "all-solid-state sodium battery"),
    ("flow", "redox flow battery electrolyte"),
    ("solar-storage", "photovoltaic battery energy storage"),
    ("physical", "pumped hydro compressed air energy storage"),
    ("electrochemical", "sodium-ion battery energy storage"),
    ("hydrogen", "hydrogen energy storage electrolyzer"),
]

OPENALEX_QUERIES = [
    ("li-all-solid", "all-solid-state lithium battery"),
    ("li-other", "lithium-ion battery quasi-solid gel"),
    ("other-solid", "solid-state sodium battery"),
    ("flow", "redox flow battery"),
    ("physical", "compressed air pumped hydro energy storage"),
    ("electrochemical", "sodium-ion battery"),
]


def _rebuild_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_index.items():
        for p in positions:
            if isinstance(p, int) and p < 200:
                pos_map[p] = word
    return " ".join(pos_map[k] for k in sorted(pos_map))[:700]


def fetch_crossref(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Fixed Crossref connector: relevance sort, bounded date window, never uses 'created' as pub date."""
    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 45))).isoformat()
    until = today.isoformat()
    records: list[dict[str, Any]] = []
    candidates = 0
    seen_dois: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for suggested, term in CROSSREF_QUERIES:
        params = urllib.parse.urlencode(
            {
                "query.title": term,
                "rows": 8,
                "filter": f"from-pub-date:{start},until-pub-date:{until},type:journal-article",
                "sort": "relevance",
                "select": "DOI,title,published,published-online,published-print,abstract,container-title,author,type",
            }
        )
        try:
            resp = fetch_url("https://api.crossref.org/works?" + params, timeout=24, retries=2)
            items = json.loads(resp.text()).get("message", {}).get("items", [])
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(items)
        for it in items:
            doi = (it.get("DOI") or "").strip().lower()
            if not doi or doi in seen_dois:
                continue
            title = clean_text((it.get("title") or [""])[0])
            abstract = clean_text(it.get("abstract") or "")[:700]
            if not title or not is_storage_relevant(title, abstract):
                continue
            # Strictly exclude 'created' timestamp from impersonating publication date
            pub_obj = it.get("published-online") or it.get("published-print") or it.get("published") or {}
            parts = (pub_obj.get("date-parts") or [[]])[0]
            pub_date, prec = parse_date_parts(parts)
            ev = "crossref:published-online" if it.get("published-online") else ("crossref:published-print" if it.get("published-print") else "crossref:published")
            journal = clean_text((it.get("container-title") or [""])[0])
            seen_dois.add(doi)
            records.append(
                {
                    "title": title,
                    "url": "https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                    "doi": doi,
                    "source": "Crossref" + (f" · {journal}" if journal else ""),
                    "publisher": journal or "Crossref",
                    "kind": "研究论文",
                    "sub_kind": "journal-article",
                    "category": suggested,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": ev if pub_date else None,
                    "summary": abstract or None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def _fetch_openalex_primary(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Primary scholarly search via OpenAlex Works API (breaks immediately on shared-IP 429)."""
    from radar.http_client import FetchError

    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 45))).isoformat()
    until = today.isoformat()
    records: list[dict[str, Any]] = []
    candidates = 0
    seen_dois: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for suggested, term in OPENALEX_QUERIES:
        q = {
            "filter": f"title.search:{term},from_publication_date:{start},to_publication_date:{until}",
            "sort": "publication_date:desc",
            "per-page": 8,
        }
        if config.OPENALEX_API_KEY:
            q["api_key"] = config.OPENALEX_API_KEY
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode(q)
        try:
            resp = fetch_url(url, timeout=16, retries=1)
            results = json.loads(resp.text()).get("results", [])
            ok_calls += 1
        except FetchError as exc:
            last_err = exc
            if exc.code == "rate_limited":
                break
            continue
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(results)
        for it in results:
            title = clean_text(it.get("title") or "")
            abstract = _rebuild_openalex_abstract(it.get("abstract_inverted_index"))
            if not title or not is_storage_relevant(title, abstract):
                continue
            doi_url = it.get("doi") or ""
            doi = re.sub(r"^https?://doi\.org/", "", doi_url, flags=re.I).strip().lower() or None
            if doi and doi in seen_dois:
                continue
            link = doi_url or it.get("id") or ""
            if not link:
                continue
            if doi:
                seen_dois.add(doi)
            pub_date, prec = parse_any_date(it.get("publication_date"))
            src_info = (it.get("primary_location") or {}).get("source") or {}
            journal = clean_text(src_info.get("display_name") or "")
            is_preprint = (it.get("type") or "") == "preprint"
            records.append(
                {
                    "title": title,
                    "url": link,
                    "doi": doi,
                    "source": f"OpenAlex · {journal}" if journal else "OpenAlex",
                    "publisher": journal or "OpenAlex",
                    "kind": "研究论文",
                    "sub_kind": "preprint" if is_preprint else (it.get("type") or "article"),
                    "is_preprint": is_preprint,
                    "category": suggested,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "openalex:publication_date" if pub_date else None,
                    "summary": abstract or None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S1" if is_preprint else "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def _fetch_openaire_fallback(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Free keyless EU OpenAIRE Graph v2 fallback when OpenAlex hits shared-IP HTTP 429."""
    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 60))).isoformat()
    until = today.isoformat()
    queries = (
        ("li-all-solid", "all-solid-state lithium battery"),
        ("flow", "redox flow battery"),
        ("electrochemical", "sodium-ion battery"),
        ("physical", "compressed air energy storage"),
    )
    records: list[dict[str, Any]] = []
    candidates = 0
    seen_keys: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for suggested, term in queries:
        params = urllib.parse.urlencode(
            {
                "search": term,
                "type": "publication",
                "fromPublicationDate": start,
                "toPublicationDate": until,
                "sortBy": "publicationDate DESC",
                "pageSize": 8,
            }
        )
        try:
            resp = fetch_url("https://api.openaire.eu/graph/v2/researchProducts?" + params, timeout=16, retries=1)
            results = json.loads(resp.text()).get("results") or []
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(results)
        for it in results:
            title = clean_text(it.get("mainTitle") or "")
            descs = it.get("descriptions") or []
            abstract = clean_text(str(descs[0]) if descs else "")[:700]
            if not title or not is_storage_relevant(title, abstract):
                continue
            pids = it.get("pids") or []
            doi = next(
                (str(p.get("value") or "").strip().lower() for p in pids if str(p.get("scheme") or "").lower() == "doi" and p.get("value")),
                None,
            )
            if doi and "zenodo" in doi:
                continue
            link = f"https://doi.org/{urllib.parse.quote(doi, safe='/')}" if doi else ""
            if not link:
                for inst in it.get("instances") or []:
                    urls = inst.get("urls") or []
                    if urls:
                        link = str(urls[0]).strip()
                        break
            if not link:
                continue
            dedupe_key = doi or link
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            pub_date, prec = parse_any_date(it.get("publicationDate"))
            container = it.get("container") or {}
            journal = clean_text(container.get("name") or it.get("publisher") or "")
            sub_type = str(it.get("subType") or "").lower()
            is_preprint = "preprint" in sub_type or "arxiv" in journal.lower()
            records.append(
                {
                    "title": title,
                    "url": link,
                    "doi": doi,
                    "source": f"OpenAIRE · {journal}" if journal else "OpenAIRE · 科研论文",
                    "publisher": journal or "OpenAIRE",
                    "kind": "研究论文",
                    "sub_kind": "preprint" if is_preprint else "journal-article",
                    "is_preprint": is_preprint,
                    "category": suggested,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "openaire:publicationDate" if pub_date else None,
                    "summary": abstract or None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S1" if is_preprint else "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def fetch_openalex(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """OpenAlex scholarly index with automatic keyless OpenAIRE Graph v2 fallback on HTTP 429."""
    errors: list[Exception] = []
    for fn in (_fetch_openalex_primary, _fetch_openaire_fallback):
        try:
            records, candidates = fn(window_days, batch)
            if candidates > 0:
                return records, candidates
            errors.append(RuntimeError(f"{fn.__name__} returned 0 candidates"))
        except Exception as exc:
            errors.append(exc)
    raise errors[0] if errors else RuntimeError("OpenAlex/OpenAIRE all channels failed")


def fetch_europepmc(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    queries = [
        ("li-all-solid", 'TITLE:"all-solid-state lithium battery"'),
        ("li-other", 'TITLE:"solid-state lithium battery"'),
        ("flow", 'TITLE:"redox flow battery"'),
    ]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for suggested, qstr in queries:
        url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(
            {"query": qstr, "format": "json", "pageSize": 10, "sort": "P_PDATE_D desc"}
        )
        try:
            resp = fetch_url(url, timeout=16, retries=1)
            results = json.loads(resp.text()).get("resultList", {}).get("result", [])
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(results)
        for it in results:
            title = clean_text(it.get("title") or "")
            if not title or not is_storage_relevant(title):
                continue
            doi = (it.get("doi") or "").strip().lower() or None
            key = doi or title.lower()
            if key in seen:
                continue
            seen.add(key)
            pub_date, prec = parse_any_date(it.get("firstPublicationDate"))
            is_preprint = (it.get("source") or "") == "PPR"
            link = f"https://doi.org/{urllib.parse.quote(doi, safe='/')}" if doi else f"https://europepmc.org/article/{it.get('source','')}/{it.get('id','')}"
            journal = clean_text(it.get("journalTitle") or it.get("bookOrReportDetails", {}).get("publisher") or "Europe PMC")
            records.append(
                {
                    "title": title,
                    "url": link,
                    "doi": doi,
                    "source": f"Europe PMC · {journal}",
                    "publisher": journal,
                    "kind": "研究论文",
                    "sub_kind": "preprint" if is_preprint else "journal-article",
                    "is_preprint": is_preprint,
                    "category": suggested,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "europepmc:firstPublicationDate" if pub_date else None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S1" if is_preprint else "S0",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


def _fetch_journal_rss(url: str, name: str, batch: str) -> tuple[list[dict[str, Any]], int]:
    resp = fetch_url(url, timeout=16, retries=1)
    entries = parse_rss_items(resp.text())
    records: list[dict[str, Any]] = []
    for e in entries:
        if not is_storage_relevant(e["title"], e["summary"]):
            continue
        pub_date, prec = parse_any_date(e["pub_raw"])
        doi = e["doi"]
        link = f"https://doi.org/{urllib.parse.quote(doi, safe='/')}" if doi else e["url"]
        records.append(
            {
                "title": e["title"],
                "url": link,
                "doi": doi,
                "source": name,
                "publisher": name,
                "kind": "研究论文",
                "sub_kind": "journal-rss",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": f"{name}:rss-date" if pub_date else None,
                "summary": e["summary"] or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def _fetch_nature_energy_openalex(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Primary fast channel for Nature Energy via OpenAlex ISSN 2058-7546."""
    q: dict[str, Any] = {
        "filter": "primary_location.source.issn:2058-7546",
        "sort": "publication_date:desc",
        "per-page": 25,
    }
    if config.OPENALEX_API_KEY:
        q["api_key"] = config.OPENALEX_API_KEY
    resp = fetch_url("https://api.openalex.org/works?" + urllib.parse.urlencode(q), timeout=16, retries=1)
    entries = json.loads(resp.text()).get("results", [])
    records: list[dict[str, Any]] = []
    seen_dois: set[str] = set()
    for it in entries:
        if (it.get("type") or "").lower() in ("erratum", "paratext"):
            continue
        title = clean_text(it.get("title") or "")
        abstract = _rebuild_openalex_abstract(it.get("abstract_inverted_index"))
        if not title or not is_storage_relevant(title, abstract):
            continue
        doi_url = it.get("doi") or ""
        doi = re.sub(r"^https?://doi\.org/", "", doi_url, flags=re.I).strip().lower() or None
        if doi and doi in seen_dois:
            continue
        link = doi_url or it.get("id") or ""
        if not link:
            continue
        if doi:
            seen_dois.add(doi)
        pub_date, prec = parse_any_date(it.get("publication_date"))
        records.append(
            {
                "title": title,
                "url": link,
                "doi": doi,
                "source": "Nature Energy",
                "publisher": "Nature Energy",
                "kind": "研究论文",
                "sub_kind": it.get("type") or "journal-article",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "openalex-issn:publication_date" if pub_date else None,
                "summary": abstract or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def _fetch_nature_energy_crossref(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Secondary Nature Energy channel via Crossref Journal ISSN API (2058-7546)."""
    params = urllib.parse.urlencode(
        {
            "sort": "published",
            "order": "desc",
            "rows": 25,
            "select": "DOI,title,published,published-online,published-print,abstract,type",
        }
    )
    resp = fetch_url("https://api.crossref.org/journals/2058-7546/works?" + params, timeout=25, retries=1)
    entries = json.loads(resp.text()).get("message", {}).get("items", [])
    records: list[dict[str, Any]] = []
    seen_dois: set[str] = set()
    for it in entries:
        doi = (it.get("DOI") or "").strip().lower()
        if not doi or doi in seen_dois:
            continue
        title = clean_text((it.get("title") or [""])[0])
        abstract = clean_text(it.get("abstract") or "")[:700]
        if not title or not is_storage_relevant(title, abstract):
            continue
        # Strictly exclude 'created' timestamp from impersonating publication date
        pub_obj = it.get("published-online") or it.get("published-print") or it.get("published") or {}
        parts = (pub_obj.get("date-parts") or [[]])[0]
        pub_date, prec = parse_date_parts(parts)
        ev = (
            "crossref-issn:published-online"
            if it.get("published-online")
            else ("crossref-issn:published-print" if it.get("published-print") else "crossref-issn:published")
        )
        seen_dois.add(doi)
        records.append(
            {
                "title": title,
                "url": "https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                "doi": doi,
                "source": "Nature Energy",
                "publisher": "Nature Energy",
                "kind": "研究论文",
                "sub_kind": it.get("type") or "journal-article",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": ev if pub_date else None,
                "summary": abstract or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def fetch_nature_energy(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Nature Energy via OpenAlex ISSN API (fast primary), Crossref ISSN API, and official RDF/RSS fallback."""
    channels = (
        _fetch_nature_energy_openalex,
        _fetch_nature_energy_crossref,
        lambda b: _fetch_journal_rss("https://www.nature.com/nenergy.rss", "Nature Energy", b),
    )
    errors: list[Exception] = []
    for fn in channels:
        try:
            records, candidates = fn(batch)
            if candidates > 0:
                return records, candidates
            errors.append(RuntimeError(f"{getattr(fn, '__name__', 'rss')} returned 0 candidates"))
        except Exception as exc:
            errors.append(exc)
    raise errors[0] if errors else RuntimeError("Nature Energy all channels failed")


def _fetch_arxiv_openalex_fallback(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Fallback for arXiv RSS empty-window (00:00 EST / holidays) via OpenAlex ISSN 2331-8422."""
    q: dict[str, Any] = {
        "filter": "primary_location.source.issn:2331-8422,title.search:battery",
        "sort": "publication_date:desc",
        "per-page": 15,
    }
    if config.OPENALEX_API_KEY:
        q["api_key"] = config.OPENALEX_API_KEY
    resp = fetch_url("https://api.openalex.org/works?" + urllib.parse.urlencode(q), timeout=18, retries=1)
    results = json.loads(resp.text()).get("results", [])
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in results:
        title = clean_text(it.get("title") or "")
        summary = _rebuild_openalex_abstract(it.get("abstract_inverted_index"))
        if re.search(r"quantum\s+batter|superconduct|electride|eom-cc|coupled[- ]cluster", f"{title} {summary}", re.I):
            continue
        if not is_storage_relevant(title, summary) or not re.search(
            r"energy[- ]storage|solid[- ]state.*(?:electrolyte|battery|cathode|anode)|li[- ]ion|li[- ]metal|na[- ]ion|redox[- ]flow|lithium.*batter|battery\s+(?:energy\s+storage|cell|pack|electrolyte|cathode|anode)",
            title,
            re.I,
        ):
            continue
        doi_url = it.get("doi") or ""
        doi = re.sub(r"^https?://doi\.org/", "", doi_url, flags=re.I).strip().lower() or None
        link = doi_url or it.get("id") or ""
        if not link or link in seen:
            continue
        seen.add(link)
        pub_date, prec = parse_any_date(it.get("publication_date"))
        records.append(
            {
                "title": title,
                "url": link,
                "doi": doi,
                "source": "arXiv · 预印本(OpenAlex索引)",
                "publisher": "arXiv",
                "kind": "研究论文",
                "sub_kind": "preprint",
                "is_preprint": True,
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "openalex-arxiv:publication_date" if pub_date else None,
                "summary": summary[:700] or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S1",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(results)


def _fetch_arxiv_atom_api_fallback(batch: str) -> tuple[list[dict[str, Any]], int]:
    """Keyless official arXiv Export Atom API fallback if RSS is empty and OpenAlex is rate-limited."""
    import xml.etree.ElementTree as ET

    url = (
        "https://export.arxiv.org/api/query?"
        + urllib.parse.urlencode(
            {
                "search_query": "ti:battery AND (cat:cond-mat.mtrl-sci OR cat:physics.chem-ph)",
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": 20,
            }
        )
    )
    resp = fetch_url(url, timeout=18, retries=1)
    root = ET.fromstring(resp.text())
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns)
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ent in entries:
        title = clean_text(ent.findtext("atom:title", "", ns))
        summary = clean_text(ent.findtext("atom:summary", "", ns))[:700]
        link = (ent.findtext("atom:id", "", ns) or "").strip()
        pub_raw = (ent.findtext("atom:published", "", ns) or "").strip()
        if not title or not link or link in seen:
            continue
        if re.search(r"quantum\s+batter|superconduct|electride|eom-cc|coupled[- ]cluster", f"{title} {summary}", re.I):
            continue
        if not is_storage_relevant(title, summary) or not re.search(
            r"batter|energy[- ]storage|supercapacitor|redox[- ]flow|solid[- ]state.*(?:electrolyte|battery|cathode|anode)|li[- ]ion|li[- ]metal|na[- ]ion",
            title,
            re.I,
        ):
            continue
        seen.add(link)
        pub_date, prec = parse_any_date(pub_raw)
        records.append(
            {
                "title": title,
                "url": link,
                "source": "arXiv · 官方API预印本",
                "publisher": "arXiv",
                "kind": "研究论文",
                "sub_kind": "preprint",
                "is_preprint": True,
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": "arxiv-api:published" if pub_date else None,
                "summary": summary or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S1",
                "access_status": "open",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(entries)


def fetch_arxiv_rss(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """arXiv official daily RSS feeds with OpenAlex and official arXiv Atom API fallbacks during empty windows."""
    feeds = [
        ("cond-mat.mtrl-sci", "https://rss.arxiv.org/rss/cond-mat.mtrl-sci"),
        ("physics.chem-ph", "https://rss.arxiv.org/rss/physics.chem-ph"),
    ]
    records: list[dict[str, Any]] = []
    candidates = 0
    seen: set[str] = set()
    ok_calls = 0
    last_err: Exception | None = None
    for cat, feed_url in feeds:
        try:
            resp = fetch_url(feed_url, timeout=18, retries=1)
            entries = parse_rss_items(resp.text())
            ok_calls += 1
        except Exception as exc:
            last_err = exc
            continue
        candidates += len(entries)
        for e in entries:
            title = e["title"]
            summary = re.sub(r"^arXiv:[^\s]+\s+Announce Type:[^\n]*Abstract:\s*", "", e["summary"] or "", flags=re.I).strip()
            if re.search(r"superconduct|electride|eom-cc|coupled[- ]cluster", f"{title} {summary}", re.I):
                continue
            if not is_storage_relevant(title, summary) or not re.search(r"batter|energy[- ]storage|supercapacitor|redox[- ]flow|solid[- ]state.*(?:electrolyte|battery|cathode|anode)|li[- ]ion|li[- ]metal|na[- ]ion", title, re.I):
                continue
            link = e["url"].split("?")[0]
            if link in seen:
                continue
            seen.add(link)
            pub_date, prec = parse_any_date(e["pub_raw"])
            records.append(
                {
                    "title": title,
                    "url": link,
                    "doi": e["doi"],
                    "source": f"arXiv · {cat}",
                    "publisher": "arXiv",
                    "kind": "研究论文",
                    "sub_kind": "preprint",
                    "is_preprint": True,
                    "published_at": pub_date,
                    "published_precision": prec,
                    "date_quality": "verified" if pub_date else "unverified",
                    "date_evidence": "arxiv:rss-pubDate" if pub_date else None,
                    "summary": summary[:700] or None,
                    "region": "INTL",
                    "language": "en",
                    "credibility_tier": "S1",
                    "access_status": "open",
                    "verification_status": "verified" if pub_date else "metadata_only",
                    "ingest_batch": batch,
                }
            )
    if candidates > 0:
        return records, candidates
    # Legal empty-channel window (e.g. 00:00 EST rollover / weekends / holidays) or RSS error -> OpenAlex -> arXiv Atom API
    for fb_fn in (_fetch_arxiv_openalex_fallback, _fetch_arxiv_atom_api_fallback):
        try:
            fb_records, fb_candidates = fb_fn(batch)
            if fb_candidates > 0:
                return fb_records, fb_candidates
        except Exception as fb_exc:
            last_err = fb_exc
    if ok_calls == 0 and last_err is not None:
        raise last_err
    return records, candidates


TOP_STORAGE_ISSNS = [
    ("1754-5692", "Energy & Environmental Science"),
    ("1614-6832", "Advanced Energy Materials"),
    ("2405-8297", "Energy Storage Materials"),
    ("2380-8195", "ACS Energy Letters"),
]


def fetch_top_storage_journals(window_days: int, batch: str) -> tuple[list[dict[str, Any]], int]:
    """Dedicated Crossref ISSN query across premier energy storage journals (EES, AEM, ESM, ACS Energy Lett.)."""
    today = config.shanghai_now().date()
    start = (today - dt.timedelta(days=max(window_days, 60))).isoformat()
    until = today.isoformat()
    issn_filter = ",".join(f"issn:{issn}" for issn, _ in TOP_STORAGE_ISSNS)
    params = urllib.parse.urlencode(
        {
            "filter": f"{issn_filter},from-pub-date:{start},until-pub-date:{until},type:journal-article",
            "sort": "published",
            "order": "desc",
            "rows": 30,
            "select": "DOI,title,published,published-online,published-print,abstract,container-title,type",
        }
    )
    resp = fetch_url("https://api.crossref.org/works?" + params, timeout=24, retries=2)
    items = json.loads(resp.text()).get("message", {}).get("items", [])
    records: list[dict[str, Any]] = []
    seen_dois: set[str] = set()
    for it in items:
        doi = (it.get("DOI") or "").strip().lower()
        if not doi or doi in seen_dois:
            continue
        title = clean_text((it.get("title") or [""])[0])
        abstract = clean_text(it.get("abstract") or "")[:700]
        if not title or not is_storage_relevant(title, abstract):
            continue
        pub_obj = it.get("published-online") or it.get("published-print") or it.get("published") or {}
        parts = (pub_obj.get("date-parts") or [[]])[0]
        pub_date, prec = parse_date_parts(parts)
        ev = "crossref-top:published-online" if it.get("published-online") else ("crossref-top:published-print" if it.get("published-print") else "crossref-top:published")
        journal = clean_text((it.get("container-title") or [""])[0]) or "Top Storage Journal"
        seen_dois.add(doi)
        records.append(
            {
                "title": title,
                "url": "https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                "doi": doi,
                "source": f"顶刊 · {journal}",
                "publisher": journal,
                "kind": "研究论文",
                "sub_kind": "top-journal-article",
                "published_at": pub_date,
                "published_precision": prec,
                "date_quality": "verified" if pub_date else "unverified",
                "date_evidence": ev if pub_date else None,
                "summary": abstract or None,
                "region": "INTL",
                "language": "en",
                "credibility_tier": "S0",
                "verification_status": "verified" if pub_date else "metadata_only",
                "ingest_batch": batch,
            }
        )
    return records, len(items)


def get_research_connectors() -> list[ConnectorSpec]:
    return [
        ConnectorSpec("top_storage_journals", "顶刊直通 · EES/AEM/ESM/ACS Energy Lett.", "研究论文", "https://api.crossref.org/works", "en", "INTL", "Crossref ISSN API", "S0", fetch_top_storage_journals),
        ConnectorSpec("crossref", "Crossref · 科研论文", "研究论文", "https://api.crossref.org/works", "en", "INTL", "API", "S0", fetch_crossref),
        ConnectorSpec("openalex", "OpenAlex / OpenAIRE · 科研论文", "研究论文", "https://api.openalex.org/works", "en", "INTL", "API(备OpenAIRE)", "S0", fetch_openalex),
        ConnectorSpec("europepmc", "Europe PMC · 论文与预印本", "研究论文", "https://www.ebi.ac.uk/europepmc/webservices/rest/search", "en", "INTL", "API", "S0", fetch_europepmc),
        ConnectorSpec("nature_energy", "Nature Energy · 期刊(OpenAlex/Crossref/RSS)", "研究论文", "https://api.openalex.org/works?filter=primary_location.source.issn:2058-7546", "en", "INTL", "API(备Crossref/RSS)", "S0", fetch_nature_energy),
        ConnectorSpec("joule_rss", "Joule · 期刊RSS", "研究论文", "https://www.cell.com/joule/current.rss", "en", "INTL", "RSS", "S0", lambda w, b: _fetch_journal_rss("https://www.cell.com/joule/current.rss", "Joule", b)),
        ConnectorSpec("arxiv_rss", "arXiv · 材料与电化学预印本RSS", "研究论文", "https://rss.arxiv.org/rss/cond-mat.mtrl-sci", "en", "INTL", "RSS(备OpenAlex/API)", "S1", fetch_arxiv_rss),
    ]
