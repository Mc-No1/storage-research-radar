"""Static snapshot exporter for GitHub Pages and serverless hosting."""
from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from radar import VERSION, config
from radar.digest import build_daily_digest, to_shanghai_date
from radar.notifier import build_executive_brief
from radar.storage import build_categories_payload, export_all_items, get_status

WEB_DIR = config.ROOT / "web"
STATIC_ASSETS = ("tokens.css", "style.css")
STATIC_META_TAG = '<meta name="radar-mode" content="static">'
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
_JS_IMPORT_RE = re.compile(r"""(from\s+["']\./)([a-z0-9_-]+\.js)(["'])""")


def _write_json(path: Path, payload: Any) -> int:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(data)
    return len(data)


def _format_rfc2822(date_or_iso: str | None) -> str:
    raw = (date_or_iso or "").strip()
    parsed: dt.datetime | None = None
    if raw:
        try:
            if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
                parsed = dt.datetime.combine(dt.date.fromisoformat(raw), dt.time(8, 0), tzinfo=config.TZ)
            else:
                parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=dt.timezone.utc)
        except Exception:
            parsed = None
    if parsed is None:
        parsed = dt.datetime.now(dt.timezone.utc)
    return email.utils.format_datetime(parsed.astimezone(dt.timezone.utc))


def build_rss_feed_xml(
    items: list[dict[str, Any]],
    *,
    site_url: str = "",
    limit: int = 60,
) -> str:
    """Generate a valid RSS 2.0 XML feed for free consumption in any RSS reader."""
    base_url = (site_url or os.environ.get("RADAR_SITE_URL") or "").strip()
    if not base_url:
        repo = (os.environ.get("RADAR_GITHUB_REPO") or os.environ.get("GITHUB_REPOSITORY") or "").strip()
        if _REPO_RE.match(repo):
            owner, name = repo.split("/", 1)
            base_url = f"https://{owner.lower()}.github.io/{name}/"
        else:
            base_url = "https://mc-no1.github.io/storage-research-radar/"
    now_rfc = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
    sorted_items = sorted(
        items,
        key=lambda x: (
            str(x.get("fetched_at") or ""),
            int(x.get("importance_score") or 0),
            str(x.get("published_at") or ""),
        ),
        reverse=True,
    )[: max(1, min(200, int(limit or 60)))]

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        "    <title>储能研究雷达 · Storage Research Radar</title>",
        f"    <link>{xml_escape(base_url)}</link>",
        f'    <atom:link href="{xml_escape(base_url.rstrip("/") + "/feed.xml")}" rel="self" type="application/rss+xml" />',
        "    <description>全球储能科研顶刊、权威政策、市场报告与龙头产业情报（免费开源订阅源）</description>",
        "    <language>zh-CN</language>",
        f"    <lastBuildDate>{now_rfc}</lastBuildDate>",
    ]
    for it in sorted_items:
        lvl = it.get("importance_level") or "P2"
        prefix = "【重磅】" if lvl == "P0" else ("【重点】" if lvl == "P1" else "")
        title = f"{prefix}{it.get('title') or ''}".strip()
        link = str(it.get("url") or base_url).strip()
        guid = str(it.get("id") or link)
        pub_rfc = _format_rfc2822(it.get("published_at") or it.get("fetched_at"))
        meta_bits = [
            it.get("kind") or "",
            it.get("region") or "",
            it.get("source") or "",
            it.get("price_info") or "",
            it.get("capacity_info") or "",
        ]
        meta_line = " · ".join(str(x) for x in meta_bits if x)
        sum_text = str(it.get("summary_zh") or it.get("summary") or "").strip()
        desc = f"{meta_line}\n{sum_text}" if (meta_line and sum_text) else (sum_text or meta_line)
        lines.append("    <item>")
        lines.append(f"      <title>{xml_escape(title)}</title>")
        lines.append(f"      <link>{xml_escape(link)}</link>")
        lines.append(f'      <guid isPermaLink="false">{xml_escape(guid)}</guid>')
        lines.append(f"      <pubDate>{pub_rfc}</pubDate>")
        if desc:
            lines.append(f"      <description>{xml_escape(desc)}</description>")
        cats = [it.get("kind")] + list(it.get("tech_tags") or [])[:3] + list(it.get("entities") or [])[:2]
        for c in dict.fromkeys(str(x) for x in cats if x and x != "general"):
            lines.append(f"      <category>{xml_escape(c)}</category>")
        lines.append("    </item>")
    lines.append("  </channel>")
    lines.append("</rss>")
    return "\n".join(lines) + "\n"


def _github_dispatch_meta() -> dict[str, str]:
    repo = (os.environ.get("RADAR_GITHUB_REPO") or os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if not _REPO_RE.match(repo):
        repo = ""
    ref = (os.environ.get("RADAR_GITHUB_REF") or os.environ.get("GITHUB_REF_NAME") or "main").strip()
    if not _SAFE_SEGMENT_RE.match(ref):
        ref = "main"
    workflow_file = (os.environ.get("RADAR_WORKFLOW_FILE") or "daily.yml").strip()
    if not re.match(r"^[A-Za-z0-9_.-]+\.ya?ml$", workflow_file):
        workflow_file = "daily.yml"
    workflow_url = f"https://github.com/{repo}/actions/workflows/{workflow_file}" if repo else ""
    return {
        "github_repo": repo,
        "github_ref": ref,
        "workflow_file": workflow_file,
        "actions_workflow_url": workflow_url,
    }


def _export_js_modules(src_web: Path, dest: Path) -> dict[str, str]:
    """Copy web/js/*.js ES modules and rewrite relative imports with a transitive bundle hash."""
    js_src_dir = src_web / "js"
    if not js_src_dir.is_dir():
        return {}
    js_dest_dir = dest / "js"
    js_dest_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(js_src_dir.glob("*.js"))
    digest = hashlib.sha256()
    raw_texts: dict[str, str] = {}
    for f in files:
        data = f.read_bytes()
        digest.update(f.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
        raw_texts[f.name] = data.decode("utf-8")
    bundle_ver = digest.hexdigest()[:8]
    names = set(raw_texts.keys())
    final_hashes: dict[str, str] = {}
    for name, txt in raw_texts.items():
        rewritten = _JS_IMPORT_RE.sub(
            lambda m: f"{m.group(1)}{m.group(2)}?v={bundle_ver}{m.group(3)}"
            if m.group(2) in names
            else m.group(0),
            txt,
        )
        (js_dest_dir / name).write_text(rewritten, encoding="utf-8")
        final_hashes[f"js/{name}"] = bundle_ver
    return final_hashes


def export_static_site(
    out_dir: Path,
    *,
    db_path: Path | None = None,
    web_dir: Path | None = None,
) -> dict[str, Any]:
    """Export frontend assets plus precomputed JSON snapshots, RSS feed, and daily brief."""
    src_web = web_dir or WEB_DIR
    dest = Path(out_dir)
    data_dir = dest / "data"
    if dest.exists():
        shutil.rmtree(dest)
    data_dir.mkdir(parents=True, exist_ok=True)

    asset_versions: dict[str, str] = {}
    for name in STATIC_ASSETS:
        src_file = src_web / name
        shutil.copy2(src_file, dest / name)
        asset_versions[name] = hashlib.sha256(src_file.read_bytes()).hexdigest()[:8]
    asset_versions.update(_export_js_modules(src_web, dest))

    html = (src_web / "index.html").read_text(encoding="utf-8")
    for rel_path, ver in asset_versions.items():
        html = html.replace(f'"./{rel_path}"', f'"./{rel_path}?v={ver}"')
    marker = '<meta name="theme-color" content="#f8f8f6">'
    if STATIC_META_TAG not in html:
        if marker in html:
            html = html.replace(marker, f"{marker}\n  {STATIC_META_TAG}", 1)
        elif "</head>" in html:
            html = html.replace("</head>", f"  {STATIC_META_TAG}\n</head>", 1)
    (dest / "index.html").write_text(html, encoding="utf-8")
    (dest / ".nojekyll").write_text("", encoding="utf-8")

    exported_at = config.utcnow_iso()
    categories = build_categories_payload(db_path=db_path)
    status = get_status(refresh_running=False, db_path=db_path)
    status["static_mode"] = True
    status["exported_at"] = exported_at
    status["version"] = VERSION
    status.update(_github_dispatch_meta())
    daily = build_daily_digest(days_limit=90, include_items=False, db_path=db_path)
    brief = build_executive_brief(date=daily.get("latest_date"), db_path=db_path)
    items = export_all_items(db_path=db_path)
    latest_date = daily.get("latest_date") or (daily.get("days")[0]["date"] if daily.get("days") else "")
    latest_items = (
        [it for it in items if to_shanghai_date(it.get("fetched_at")) == latest_date]
        if latest_date
        else []
    )
    daily_latest = {
        "date": latest_date,
        "exported_at": exported_at,
        "total": len(latest_items),
        "items": latest_items,
    }

    rss_xml = build_rss_feed_xml(items)
    (dest / "feed.xml").write_text(rss_xml, encoding="utf-8")

    total_bytes = len(rss_xml.encode("utf-8"))
    total_bytes += _write_json(data_dir / "categories.json", categories)
    total_bytes += _write_json(data_dir / "status.json", status)
    total_bytes += _write_json(data_dir / "daily.json", daily)
    daily_latest_bytes = _write_json(data_dir / "daily_latest.json", daily_latest)
    total_bytes += daily_latest_bytes
    total_bytes += _write_json(data_dir / "brief.json", brief)
    total_bytes += _write_json(
        data_dir / "items.json",
        {"exported_at": exported_at, "total": len(items), "items": items},
    )
    return {
        "ok": True,
        "out_dir": str(dest),
        "total": len(items),
        "verified_dates": status.get("verified_dates", 0),
        "sources_total": len(status.get("sources") or []),
        "sources_ok": sum(1 for s in (status.get("sources") or []) if s.get("ok")),
        "daily_days": len(daily.get("days") or []),
        "today_count": daily.get("today_count", 0),
        "p0_count": brief.get("p0_count", 0),
        "p1_count": brief.get("p1_count", 0),
        "feed_path": str(dest / "feed.xml"),
        "js_modules": sorted(k for k in asset_versions if k.startswith("js/")),
        "daily_latest_bytes": daily_latest_bytes,
        "data_bytes": total_bytes,
        "exported_at": exported_at,
    }
