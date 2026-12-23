"""Connector base metadata and shared date / RSS / HTML parsing utilities."""
from __future__ import annotations

import datetime as dt
import email.utils
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Callable

from radar.storage import clean_text


@dataclass(frozen=True)
class ConnectorSpec:
    source_id: str
    name: str
    kind: str
    url: str
    language: str
    region: str
    method: str
    credibility_tier: str
    fetch_fn: Callable[[int, str], tuple[list[dict[str, Any]], int]]


MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def parse_date_parts(parts: list[Any] | None) -> tuple[str | None, str]:
    """Parse Crossref date-parts preserving exact precision (never invent day 01)."""
    if not parts or not isinstance(parts, list):
        return None, "unknown"
    try:
        year = int(parts[0])
        if year < 1990 or year > dt.date.today().year + 1:
            return None, "unknown"
        if len(parts) >= 3 and parts[1] and parts[2]:
            d = dt.date(year, int(parts[1]), int(parts[2]))
            if d > dt.date.today() + dt.timedelta(days=7):
                return None, "unknown"
            return d.isoformat(), "day"
        if len(parts) >= 2 and parts[1]:
            m = int(parts[1])
            if 1 <= m <= 12:
                return f"{year:04d}-{m:02d}", "month"
        return f"{year:04d}", "year"
    except (ValueError, TypeError):
        return None, "unknown"


def parse_any_date(raw: str | None) -> tuple[str | None, str]:
    """Parse ISO, CN date, RFC2822, or 'Month YYYY' preserving precision."""
    if not raw:
        return None, "unknown"
    s = clean_text(raw).strip()
    m = re.search(r"(20\d{2})[-/年.](\d{1,2})[-/月.](\d{1,2})", s)
    if m:
        try:
            d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d <= dt.date.today() + dt.timedelta(days=7):
                return d.isoformat(), "day"
        except ValueError:
            pass
    # Try RFC 2822 full date (e.g. 'Tue, 22 Dec 2026 00:00:00 +0000') BEFORE Month-YYYY fallback
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        if parsed and 1990 <= parsed.year <= dt.date.today().year + 1:
            return parsed.date().isoformat(), "day"
    except Exception:
        pass
    m2 = re.search(r"\b([A-Za-z]{3,9})\s+(20\d{2})\b", s)
    if m2 and m2.group(1).lower() in MONTH_MAP:
        mo = MONTH_MAP[m2.group(1).lower()]
        yr = int(m2.group(2))
        if 1990 <= yr <= dt.date.today().year + 1:
            return f"{yr:04d}-{mo:02d}", "month"
    m3 = re.search(r"\b(20\d{2})[-/年](\d{1,2})\b", s)
    if m3:
        yr, mo = int(m3.group(1)), int(m3.group(2))
        if 1990 <= yr <= dt.date.today().year + 1 and 1 <= mo <= 12:
            return f"{yr:04d}-{mo:02d}", "month"
    return None, "unknown"


def parse_rss_items(xml_text: str) -> list[dict[str, Any]]:
    """Parse RSS 2.0, Atom, and RDF/RSS 1.0 feeds into normalized dicts."""
    stripped = (xml_text or "").lstrip("\ufeff \t\r\n")
    if stripped.lower().startswith("<!doctype html") or stripped.lower().startswith("<html"):
        if re.search(r"client challenge|captcha|access denied|just a moment", stripped, re.I):
            from radar.http_client import FetchError

            raise FetchError("access_denied", "源站返回反爬验证页而非 RSS XML")
        raise ValueError("源站返回 HTML 而非 RSS/Atom XML")
    root = ET.fromstring(stripped)
    ns = {
        "rss1": "http://purl.org/rss/1.0/",
        "dc": "http://purl.org/dc/elements/1.1/",
        "prism": "http://prismstandard.org/namespaces/basic/2.0/",
        "atom": "http://www.w3.org/2005/Atom",
        "content": "http://purl.org/rss/1.0/modules/content/",
    }
    out: list[dict[str, Any]] = []
    # RSS 2.0
    for item in root.findall(".//item"):
        title = clean_text(item.findtext("title", ""))
        link = (item.findtext("link", "") or "").strip()
        desc = clean_text(item.findtext("description", "") or item.findtext("content:encoded", "", ns))
        pub_raw = item.findtext("pubDate", "") or item.findtext("dc:date", "", ns)
        doi = (item.findtext("prism:doi", "", ns) or "").strip() or None
        if title and link:
            out.append({"title": title, "url": link, "summary": desc[:800], "pub_raw": pub_raw, "doi": doi})
    if out:
        return out
    # RDF / RSS 1.0 (Nature Energy, Joule)
    for item in root.findall(".//rss1:item", ns):
        title = clean_text(item.findtext("rss1:title", "", ns))
        link = (item.findtext("rss1:link", "", ns) or "").strip()
        desc = clean_text(item.findtext("rss1:description", "", ns))
        pub_raw = item.findtext("dc:date", "", ns) or item.findtext("prism:publicationDate", "", ns)
        doi = (item.findtext("prism:doi", "", ns) or "").strip() or None
        if title and link:
            out.append({"title": title, "url": link, "summary": desc[:800], "pub_raw": pub_raw, "doi": doi})
    if out:
        return out
    # Atom
    for entry in root.findall(".//atom:entry", ns):
        title = clean_text(entry.findtext("atom:title", "", ns))
        link_el = entry.find("atom:link", ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        desc = clean_text(entry.findtext("atom:summary", "", ns) or entry.findtext("atom:content", "", ns))
        pub_raw = entry.findtext("atom:published", "", ns) or entry.findtext("atom:updated", "", ns)
        if title and link:
            out.append({"title": title, "url": link, "summary": desc[:800], "pub_raw": pub_raw, "doi": None})
    return out


class AnchorCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors: list[tuple[str, str, str]] = []
        self._href: str | None = None
        self._title_attr = ""
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if tag == "a" and self._href is None:
            d = dict(attrs)
            self._href = d.get("href") or ""
            self._title_attr = d.get("title") or ""
            self._buf = []

    def handle_data(self, data: str):
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag: str):
        if tag == "a" and self._href is not None:
            text = clean_text(" ".join(self._buf))
            self.anchors.append((self._href, text, clean_text(self._title_attr)))
            self._href = None
            self._title_attr = ""
            self._buf = []
