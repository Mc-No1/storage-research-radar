"""SQLite WAL storage, versioned migrations, layered deduplication, backup & restore."""
from __future__ import annotations

import contextlib
import json
import re
import shutil
import sqlite3
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from radar import SCRAPER_VERSION, SCHEMA_VERSION
from radar import config
from radar.config import utcnow_iso
from radar.taxonomy import (
    classify_tech,
    detect_language,
    detect_policy_status,
    detect_project_stage,
    extract_capacity,
    extract_doc_number,
    is_noise_item,
)

PREC_RANK = {"unknown": 0, "year": 1, "month": 2, "day": 3}

TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "spm", "from"}


def get_db_path() -> Path:
    return Path(config.DB_PATH)


@contextlib.contextmanager
def connect(db_path: Path | None = None):
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cn = sqlite3.connect(str(path), timeout=25)
    cn.row_factory = sqlite3.Row
    cn.execute("PRAGMA journal_mode=WAL")
    cn.execute("PRAGMA foreign_keys=ON")
    try:
        yield cn
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    finally:
        cn.close()


def clean_text(s: Any) -> str:
    import html as _html

    raw = re.sub(r"<[^>]+>", " ", str(s or ""))
    return " ".join(_html.unescape(raw).split())


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    p = urllib.parse.urlsplit(raw)
    query = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    path = p.path.rstrip("/") or "/"
    scheme = p.scheme.lower()
    netloc = p.netloc.lower()
    if netloc == "www.nea.gov.cn" and scheme == "http":
        scheme = "https"
    return urllib.parse.urlunsplit((scheme, netloc, path, urllib.parse.urlencode(sorted(query)), ""))


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    d = doi.strip().lower()
    d = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi:\s*", "", d)
    return d if re.match(r"^10\.\d{4,9}/\S+$", d) else None


def strip_doc_suffix(title: str) -> str:
    """Strip trailing official doc-number suffix so cross-column copies match."""
    return re.sub(r"[\(（]\s*[\u4e00-\u9fff]{2,10}[〔\[（(]\s*20\d{2}\s*[〕\]）)]\s*\d{1,5}\s*号\s*[\)）]\s*$", "", clean_text(title)).strip()


def title_fingerprint(title: str) -> str:
    t = strip_doc_suffix(title).lower()
    t = re.sub(r"[\s\-‐‑–—―−·•:：,，.。;；!！?？()（）《》〈〉\"'“”‘’/]+", "", t)
    return t[:140]


def _table_columns(cn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in cn.execute(f"PRAGMA table_info({table})").fetchall()}


NEW_ITEM_COLUMNS = [
    ("title_zh", "TEXT"),
    ("summary_zh", "TEXT"),
    ("raw_url", "TEXT"),
    ("publisher", "TEXT"),
    ("sub_kind", "TEXT"),
    ("primary_category", "TEXT NOT NULL DEFAULT 'general'"),
    ("solid_state_status", "TEXT NOT NULL DEFAULT 'not_applicable'"),
    ("sub_tags_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("region", "TEXT NOT NULL DEFAULT 'INTL'"),
    ("language", "TEXT NOT NULL DEFAULT 'en'"),
    ("published_precision", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("event_at", "TEXT"),
    ("updated_at", "TEXT"),
    ("last_verified_at", "TEXT"),
    ("date_evidence", "TEXT"),
    ("verification_status", "TEXT NOT NULL DEFAULT 'metadata_only'"),
    ("credibility_tier", "TEXT NOT NULL DEFAULT 'S1'"),
    ("attachment_url", "TEXT"),
    ("doc_number", "TEXT"),
    ("policy_status", "TEXT"),
    ("effective_date", "TEXT"),
    ("project_stage", "TEXT"),
    ("capacity_info", "TEXT"),
    ("is_preprint", "INTEGER NOT NULL DEFAULT 0"),
    ("access_status", "TEXT NOT NULL DEFAULT 'open'"),
    ("ingest_batch", "TEXT NOT NULL DEFAULT 'daily'"),
    ("scraper_version", "TEXT NOT NULL DEFAULT '2.0.0'"),
    ("needs_review", "INTEGER NOT NULL DEFAULT 0"),
    ("price_info", "TEXT"),
    ("entities_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("event_type", "TEXT NOT NULL DEFAULT 'industry_update'"),
    ("journal_tier", "TEXT NOT NULL DEFAULT 'not_applicable'"),
    ("importance_score", "INTEGER NOT NULL DEFAULT 30"),
    ("importance_level", "TEXT NOT NULL DEFAULT 'P2'"),
    ("importance_reasons_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("extra_json", "TEXT NOT NULL DEFAULT '{}'"),
]


def setup(db_path: Path | None = None) -> None:
    """Create schema or safely migrate legacy v1 baseline SQLite database without data loss."""
    with connect(db_path) as cn:
        cn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL,
                note TEXT
            );
            CREATE TABLE IF NOT EXISTS items (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                published_at TEXT,
                fetched_at TEXT NOT NULL,
                doi TEXT,
                summary TEXT,
                date_quality TEXT NOT NULL DEFAULT 'unverified'
            );
            CREATE TABLE IF NOT EXISTS source_runs (
                name TEXT PRIMARY KEY,
                source_id TEXT,
                kind TEXT,
                ok INTEGER NOT NULL,
                status_code TEXT NOT NULL DEFAULT 'not_run',
                count INTEGER NOT NULL DEFAULT 0,
                candidates INTEGER NOT NULL DEFAULT 0,
                inserted INTEGER NOT NULL DEFAULT 0,
                updated INTEGER NOT NULL DEFAULT 0,
                deduped INTEGER NOT NULL DEFAULT 0,
                rejected INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                checked_at TEXT NOT NULL,
                last_success_at TEXT
            );
            CREATE TABLE IF NOT EXISTS refresh_log (
                run_id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                trigger_type TEXT DEFAULT 'manual',
                attempted INTEGER DEFAULT 0,
                succeeded INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                inserted_total INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS scheduler_state (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT NOT NULL
            );
            """
        )
        # Migrate legacy items table by adding missing columns non-destructively
        cols = _table_columns(cn, "items")
        for col_name, col_def in NEW_ITEM_COLUMNS:
            if col_name not in cols:
                cn.execute(f"ALTER TABLE items ADD COLUMN {col_name} {col_def}")
        # Migrate legacy source_runs table columns if upgrading from v1
        sr_cols = _table_columns(cn, "source_runs")
        for col_name, col_def in [
            ("source_id", "TEXT"),
            ("kind", "TEXT"),
            ("status_code", "TEXT NOT NULL DEFAULT 'not_run'"),
            ("candidates", "INTEGER NOT NULL DEFAULT 0"),
            ("inserted", "INTEGER NOT NULL DEFAULT 0"),
            ("updated", "INTEGER NOT NULL DEFAULT 0"),
            ("deduped", "INTEGER NOT NULL DEFAULT 0"),
            ("rejected", "INTEGER NOT NULL DEFAULT 0"),
            ("duration_ms", "INTEGER NOT NULL DEFAULT 0"),
            ("last_success_at", "TEXT"),
        ]:
            if col_name not in sr_cols:
                cn.execute(f"ALTER TABLE source_runs ADD COLUMN {col_name} {col_def}")
        rl_cols = _table_columns(cn, "refresh_log")
        for col_name, col_def in [
            ("trigger_type", "TEXT DEFAULT 'manual'"),
            ("failed", "INTEGER DEFAULT 0"),
            ("inserted_total", "INTEGER DEFAULT 0"),
        ]:
            if col_name not in rl_cols:
                cn.execute(f"ALTER TABLE refresh_log ADD COLUMN {col_name} {col_def}")
        cn.executescript(
            """
            CREATE TABLE IF NOT EXISTS item_tech_tags (
                item_id TEXT NOT NULL,
                tag TEXT NOT NULL,
                PRIMARY KEY (item_id, tag),
                FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS item_sources (
                item_id TEXT NOT NULL,
                source_name TEXT NOT NULL,
                source_url TEXT NOT NULL,
                credibility_tier TEXT NOT NULL DEFAULT 'S1',
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (item_id, source_url),
                FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_items_recent ON items(published_at DESC, fetched_at DESC);
            CREATE INDEX IF NOT EXISTS idx_items_fetched ON items(fetched_at DESC);
            CREATE INDEX IF NOT EXISTS idx_items_kind_cat ON items(kind, primary_category);
            CREATE INDEX IF NOT EXISTS idx_items_doi ON items(doi);
            CREATE INDEX IF NOT EXISTS idx_items_doc_num ON items(doc_number);
            CREATE INDEX IF NOT EXISTS idx_tech_tags_tag ON item_tech_tags(tag);
            """
        )
        # Backfill primary_category & item_tech_tags for any migrated v1 rows
        legacy_rows = cn.execute(
            "SELECT id, title, category, summary, published_at, url FROM items "
            "WHERE id NOT IN (SELECT DISTINCT item_id FROM item_tech_tags)"
        ).fetchall()
        for row in legacy_rows:
            cls = classify_tech(row["title"], row["summary"] or "", row["category"] or "general")
            prec = _infer_precision(row["published_at"])
            cn.execute(
                "UPDATE items SET primary_category=?, solid_state_status=?, sub_tags_json=?, "
                "raw_url=COALESCE(raw_url, url), published_precision=CASE WHEN published_precision='unknown' "
                "THEN ? ELSE published_precision END, needs_review=? WHERE id=?",
                (
                    cls.primary_category,
                    cls.solid_state_status,
                    json.dumps(cls.sub_tags, ensure_ascii=False),
                    prec,
                    int(cls.needs_review),
                    row["id"],
                ),
            )
            for tg in cls.tech_tags:
                cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, ?)", (row["id"], tg))
            cn.execute(
                "INSERT OR IGNORE INTO item_sources(item_id, source_name, source_url, credibility_tier, fetched_at) "
                "SELECT id, source, url, credibility_tier, fetched_at FROM items WHERE id=?",
                (row["id"],),
            )
        cn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, applied_at, note) VALUES(?, ?, ?)",
            (SCHEMA_VERSION, utcnow_iso(), "Orthogonal taxonomy, multi-tags, item_sources, scheduler_state"),
        )


def _infer_precision(date_str: str | None) -> str:
    if not date_str:
        return "unknown"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_str):
        return "day"
    if re.fullmatch(r"\d{4}-\d{2}", date_str):
        return "month"
    if re.fullmatch(r"\d{4}", date_str):
        return "year"
    return "unknown"


def _dates_close(d1: str | None, d2: str | None, max_days: int = 20) -> bool:
    import datetime as _dt
    if not d1 or not d2:
        return False
    if d1 == d2:
        return True
    # Match month-precision date (YYYY-MM) against a day-precision date in the same month
    if (len(d1) == 7 and len(d2) >= 10 and d2[:7] == d1) or (len(d2) == 7 and len(d1) >= 10 and d1[:7] == d2):
        return True
    try:
        if len(d1) >= 10 and len(d2) >= 10:
            a = _dt.date.fromisoformat(d1[:10])
            b = _dt.date.fromisoformat(d2[:10])
            return abs((a - b).days) <= max_days
    except ValueError:
        return False
    return False


def _find_existing_item(cn: sqlite3.Connection, url: str, doi: str | None, doc_number: str | None, title: str, published_at: str | None, kind: str = ""):
    if doi:
        row = cn.execute("SELECT * FROM items WHERE doi=? LIMIT 1", (doi,)).fetchone()
        if row:
            return row, "doi"
    row = cn.execute("SELECT * FROM items WHERE url=? LIMIT 1", (url,)).fetchone()
    if row:
        return row, "url"
    if doc_number:
        row = cn.execute("SELECT * FROM items WHERE doc_number=? LIMIT 1", (doc_number,)).fetchone()
        if row:
            return row, "doc_number"
    fp = title_fingerprint(title)
    if len(fp) >= 14 and published_at:
        if kind in ("政策文件", "市场报告"):
            rows = cn.execute("SELECT * FROM items WHERE kind=?", (kind,)).fetchall()
            for r in rows:
                if title_fingerprint(r["title"]) == fp and _dates_close(r["published_at"], published_at, 20):
                    return r, "policy_title_date" if kind == "政策文件" else "report_title_date"
        else:
            rows = cn.execute("SELECT * FROM items WHERE published_at=?", (published_at,)).fetchall()
            for r in rows:
                if title_fingerprint(r["title"]) == fp:
                    return r, "title_date"
    return None, None


def upsert_item(record: dict[str, Any], *, db_path: Path | None = None) -> str:
    """Insert or merge an item using layered dedupe (DOI > URL > doc_number > title+date).

    Returns one of: 'inserted', 'updated', 'deduped', 'rejected'.
    """
    raw_url = str(record.get("raw_url") or record.get("url") or "").strip()
    url = normalize_url(raw_url)
    if not url.startswith(("http://", "https://")):
        return "rejected"
    title = clean_text(record.get("title") or "")[:500]
    if len(title) < 6:
        return "rejected"

    doi = normalize_doi(record.get("doi"))
    summary = clean_text(record.get("summary") or "")[:1000] or None
    doc_number = record.get("doc_number") or extract_doc_number(f"{title} {summary or ''}")
    capacity_info = record.get("capacity_info") or extract_capacity(f"{title} {summary or ''}")
    published_at = record.get("published_at")
    published_precision = record.get("published_precision") or _infer_precision(published_at)
    date_quality = record.get("date_quality") or ("verified" if published_at else "unverified")
    if not published_at:
        date_quality = "unverified"
        published_precision = "unknown"

    kind = record.get("kind") or "产业动态"
    source_name = str(record.get("source") or "unknown")
    if is_noise_item(title, summary or "", kind, source_name):
        return "rejected"
    suggested = record.get("category") or record.get("primary_category") or "general"
    cls = classify_tech(title, summary or "", suggested)
    tech_tags = list(dict.fromkeys(record.get("tech_tags") or cls.tech_tags))
    primary_cat = tech_tags[0] if tech_tags else cls.primary_category
    solid_status = record.get("solid_state_status") or cls.solid_state_status
    policy_status = record.get("policy_status")
    if kind == "政策文件" and not policy_status:
        policy_status = detect_policy_status(title, record.get("sub_kind") or "")
    project_stage = record.get("project_stage")
    if kind == "产业动态" and not project_stage:
        project_stage = detect_project_stage(title, summary or "")

    now = utcnow_iso()
    cred_tier = str(record.get("credibility_tier") or "S1")
    lang = str(record.get("language") or detect_language(title))
    raw_region = str(record.get("region") or ("CN" if lang == "zh" else "INTL"))
    ver_status = record.get("verification_status") or ("verified" if date_quality == "verified" else "metadata_only")

    from radar.intelligence import enrich_item_intelligence

    intel = enrich_item_intelligence(
        {
            "title": title,
            "summary": summary,
            "source": source_name,
            "publisher": record.get("publisher") or source_name,
            "kind": kind,
            "sub_kind": record.get("sub_kind"),
            "region": raw_region,
            "credibility_tier": cred_tier,
            "policy_status": policy_status,
            "project_stage": project_stage,
            "capacity_info": capacity_info,
            "price_info": record.get("price_info"),
            "solid_state_status": solid_status,
            "is_preprint": bool(record.get("is_preprint")),
            "date_quality": date_quality,
        }
    )
    region = intel["region"]
    price_info = intel["price_info"]
    entities_json = json.dumps(intel["entities"], ensure_ascii=False)
    event_type = intel["event_type"]
    journal_tier = intel["journal_tier"]
    importance_score = int(intel["importance_score"])
    importance_level = intel["importance_level"]
    importance_reasons_json = json.dumps(intel["importance_reasons"], ensure_ascii=False)

    with connect(db_path) as cn:
        existing, _reason = _find_existing_item(cn, url, doi, doc_number, title, published_at, kind)
        if existing:
            item_id = existing["id"]
            # Always record additional source attribution without overwriting authoritative record
            cn.execute(
                "INSERT OR IGNORE INTO item_sources(item_id, source_name, source_url, credibility_tier, fetched_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (item_id, source_name, url, cred_tier, now),
            )
            changed = False
            new_pub = existing["published_at"]
            new_dq = existing["date_quality"]
            new_prec = existing["published_precision"] if "published_precision" in existing.keys() else _infer_precision(new_pub)
            new_ev = existing["date_evidence"] if "date_evidence" in existing.keys() else None
            # Upgrade unverified OR coarser-precision date (e.g. month -> day) when incoming date is verified & sharper
            if date_quality == "verified" and (
                not existing["published_at"]
                or existing["date_quality"] != "verified"
                or PREC_RANK.get(published_precision, 0) > PREC_RANK.get(new_prec, 0)
            ):
                new_pub = published_at
                new_dq = "verified"
                new_prec = published_precision
                new_ev = record.get("date_evidence")
                changed = True
            new_sum = existing["summary"]
            if summary and (not new_sum or len(summary) > len(new_sum) + 40):
                new_sum = summary
                changed = True
            if doc_number and not (existing["doc_number"] if "doc_number" in existing.keys() else None):
                changed = True
            for tg in tech_tags:
                cur = cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, ?)", (item_id, tg))
                if cur.rowcount:
                    changed = True
            if changed:
                cn.execute(
                    "UPDATE items SET published_at=?, date_quality=?, published_precision=?, date_evidence=?, "
                    "summary=?, last_verified_at=?, updated_at=?, doc_number=COALESCE(doc_number, ?), "
                    "capacity_info=COALESCE(capacity_info, ?), attachment_url=COALESCE(attachment_url, ?), "
                    "price_info=COALESCE(price_info, ?) WHERE id=?",
                    (new_pub, new_dq, new_prec, new_ev, new_sum, now, now, doc_number, capacity_info, record.get("attachment_url"), price_info, item_id),
                )
                return "updated"
            cn.execute("UPDATE items SET last_verified_at=? WHERE id=?", (now, item_id))
            return "deduped"

        ident = str(uuid.uuid5(uuid.NAMESPACE_URL, f"doi:{doi}" if doi else url))
        cn.execute(
            """INSERT INTO items(
                id, title, title_zh, raw_url, url, source, publisher, kind, sub_kind,
                category, primary_category, solid_state_status, sub_tags_json,
                region, language, published_at, published_precision, event_at, updated_at,
                fetched_at, last_verified_at, date_quality, date_evidence,
                verification_status, credibility_tier, doi, summary, attachment_url,
                doc_number, policy_status, effective_date, project_stage, capacity_info,
                is_preprint, access_status, ingest_batch, scraper_version, needs_review,
                price_info, entities_json, event_type, journal_tier,
                importance_score, importance_level, importance_reasons_json, extra_json
            ) VALUES (
                :id, :title, :title_zh, :raw_url, :url, :source, :publisher, :kind, :sub_kind,
                :category, :primary_category, :solid_state_status, :sub_tags_json,
                :region, :language, :published_at, :published_precision, :event_at, :updated_at,
                :fetched_at, :last_verified_at, :date_quality, :date_evidence,
                :verification_status, :credibility_tier, :doi, :summary, :attachment_url,
                :doc_number, :policy_status, :effective_date, :project_stage, :capacity_info,
                :is_preprint, :access_status, :ingest_batch, :scraper_version, :needs_review,
                :price_info, :entities_json, :event_type, :journal_tier,
                :importance_score, :importance_level, :importance_reasons_json, :extra_json
            )""",
            {
                "id": ident,
                "title": title,
                "title_zh": record.get("title_zh"),
                "raw_url": raw_url,
                "url": url,
                "source": source_name,
                "publisher": record.get("publisher") or source_name,
                "kind": kind,
                "sub_kind": record.get("sub_kind"),
                "category": primary_cat,
                "primary_category": primary_cat,
                "solid_state_status": solid_status,
                "sub_tags_json": json.dumps(cls.sub_tags, ensure_ascii=False),
                "region": region,
                "language": lang,
                "published_at": published_at,
                "published_precision": published_precision,
                "event_at": record.get("event_at"),
                "updated_at": record.get("updated_at"),
                "fetched_at": now,
                "last_verified_at": now,
                "date_quality": date_quality,
                "date_evidence": record.get("date_evidence"),
                "verification_status": ver_status,
                "credibility_tier": cred_tier,
                "doi": doi,
                "summary": summary,
                "attachment_url": record.get("attachment_url"),
                "doc_number": doc_number,
                "policy_status": policy_status,
                "effective_date": record.get("effective_date"),
                "project_stage": project_stage,
                "capacity_info": capacity_info,
                "is_preprint": int(bool(record.get("is_preprint"))),
                "access_status": record.get("access_status") or "open",
                "ingest_batch": record.get("ingest_batch") or "daily",
                "scraper_version": SCRAPER_VERSION,
                "needs_review": int(bool(record.get("needs_review") or cls.needs_review)),
                "price_info": price_info,
                "entities_json": entities_json,
                "event_type": event_type,
                "journal_tier": journal_tier,
                "importance_score": importance_score,
                "importance_level": importance_level,
                "importance_reasons_json": importance_reasons_json,
                "extra_json": json.dumps(record.get("extra") or {}, ensure_ascii=False),
            },
        )
        for tg in tech_tags:
            cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, ?)", (ident, tg))
        cn.execute(
            "INSERT OR IGNORE INTO item_sources(item_id, source_name, source_url, credibility_tier, fetched_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (ident, source_name, url, cred_tier, now),
        )
        return "inserted"


def _hydrate_items(cn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    ph = ",".join("?" for _ in ids)
    tags_map: dict[str, list[str]] = {i: [] for i in ids}
    for tr in cn.execute(f"SELECT item_id, tag FROM item_tech_tags WHERE item_id IN ({ph})", ids).fetchall():
        tags_map[tr["item_id"]].append(tr["tag"])
    src_map: dict[str, list[dict[str, str]]] = {i: [] for i in ids}
    for sr in cn.execute(
        f"SELECT item_id, source_name, source_url, credibility_tier FROM item_sources WHERE item_id IN ({ph})", ids
    ).fetchall():
        src_map[sr["item_id"]].append(
            {"name": sr["source_name"], "url": sr["source_url"], "tier": sr["credibility_tier"]}
        )
    out = []
    for r in rows:
        d = dict(r)
        d["tech_tags"] = tags_map.get(r["id"]) or [d.get("primary_category") or "general"]
        d["sources"] = src_map.get(r["id"]) or [{"name": d["source"], "url": d["url"], "tier": d.get("credibility_tier", "S1")}]
        for jkey, out_key in (
            ("sub_tags_json", "sub_tags"),
            ("entities_json", "entities"),
            ("importance_reasons_json", "importance_reasons"),
        ):
            try:
                d[out_key] = json.loads(d.get(jkey) or "[]")
            except Exception:
                d[out_key] = []
        d["is_preprint"] = bool(d.get("is_preprint"))
        d["needs_review"] = bool(d.get("needs_review"))
        out.append(d)
    return out


def _escape_like(val: str) -> str:
    return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def query_items(filters: dict[str, list[str]], *, db_path: Path | None = None) -> dict[str, Any]:
    wh: list[str] = []
    args: list[Any] = []
    tech = (filters.get("tech") or filters.get("category") or [""])[0].strip()
    if tech:
        wh.append("EXISTS (SELECT 1 FROM item_tech_tags tt WHERE tt.item_id=items.id AND tt.tag=?)")
        args.append(tech)
    kind = (filters.get("kind") or [""])[0].strip()
    if kind:
        wh.append("kind=?")
        args.append(kind)
    region = (filters.get("region") or [""])[0].strip()
    if region:
        wh.append("region=?")
        args.append(region)
    pstatus = (filters.get("policy_status") or [""])[0].strip()
    if pstatus:
        wh.append("policy_status=?")
        args.append(pstatus)
    pstage = (filters.get("project_stage") or [""])[0].strip()
    if pstage:
        wh.append("project_stage=?")
        args.append(pstage)
    event_type = (filters.get("event_type") or [""])[0].strip()
    if event_type:
        wh.append("event_type=?")
        args.append(event_type)
    importance = (filters.get("importance") or [""])[0].strip()
    if importance:
        lvls = [x.strip().upper() for x in importance.split(",") if x.strip().upper() in ("P0", "P1", "P2")]
        if lvls:
            wh.append("importance_level IN (" + ",".join("?" for _ in lvls) + ")")
            args.extend(lvls)
    jtier = (filters.get("journal_tier") or [""])[0].strip()
    if jtier in ("top", "standard", "preprint"):
        wh.append("journal_tier=?")
        args.append(jtier)
    entity = (filters.get("entity") or [""])[0].strip()
    if entity:
        wh.append("entities_json LIKE ? ESCAPE '\\'")
        args.append(f'%"{_escape_like(entity)}"%')
    dfrom = (filters.get("date_from") or [""])[0].strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dfrom):
        wh.append("published_at >= ?")
        args.append(dfrom)
    dto = (filters.get("date_to") or [""])[0].strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dto):
        wh.append("published_at <= ?")
        args.append(dto)
    fetched_date = (filters.get("fetched_date") or [""])[0].strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fetched_date):
        from radar.digest import shanghai_day_utc_bounds

        start_utc, end_utc = shanghai_day_utc_bounds(fetched_date)
        wh.append("fetched_at >= ? AND fetched_at < ?")
        args.extend([start_utc, end_utc])
    if filters.get("ids"):
        ids = [x for x in filters["ids"][0].split(",") if re.fullmatch(r"[0-9a-f-]{36}", x)][:250]
        if not ids:
            return {"total": 0, "kind_total": 0, "items": [], "limit": 100, "offset": 0}
        wh.append("id IN (" + ",".join("?" for _ in ids) + ")")
        args.extend(ids)
    q = (filters.get("q") or [""])[0].strip()[:120]
    if q:
        pat = f"%{_escape_like(q)}%"
        wh.append(
            "(title LIKE ? ESCAPE '\\' OR COALESCE(summary,'') LIKE ? ESCAPE '\\' "
            "OR COALESCE(summary_zh,'') LIKE ? ESCAPE '\\' "
            "OR COALESCE(entities_json,'') LIKE ? ESCAPE '\\' "
            "OR COALESCE(price_info,'') LIKE ? ESCAPE '\\' "
            "OR source LIKE ? ESCAPE '\\' OR COALESCE(doc_number,'') LIKE ? ESCAPE '\\' "
            "OR COALESCE(doi,'') LIKE ? ESCAPE '\\')"
        )
        args.extend([pat] * 8)

    where = (" WHERE " + " AND ".join(wh)) if wh else ""
    sort_mode = (filters.get("sort") or ["published"])[0].strip()
    if sort_mode == "fetched":
        order_sql = "fetched_at DESC, COALESCE(published_at,'') DESC"
    elif sort_mode == "importance":
        order_sql = "importance_score DESC, COALESCE(published_at,'') DESC, fetched_at DESC"
    else:
        # Verified published dates first, newest first; unverified dates explicitly last
        order_sql = (
            "CASE WHEN date_quality='verified' AND published_at IS NOT NULL THEN 0 ELSE 1 END ASC, "
            "COALESCE(published_at, '') DESC, fetched_at DESC"
        )
    limit = max(1, min(100, int((filters.get("limit") or ["30"])[0])))
    offset = max(0, int((filters.get("offset") or ["0"])[0]))
    with connect(db_path) as cn:
        total = cn.execute("SELECT COUNT(*) FROM items" + where, args).fetchone()[0]
        kind_total = cn.execute("SELECT COUNT(*) FROM items WHERE kind=?", (kind,)).fetchone()[0] if kind else total
        rows = cn.execute(
            f"SELECT * FROM items{where} ORDER BY {order_sql} LIMIT ? OFFSET ?", args + [limit, offset]
        ).fetchall()
        items = _hydrate_items(cn, rows)
    return {"total": total, "kind_total": kind_total, "items": items, "limit": limit, "offset": offset, "sort": sort_mode}


def reclassify_all_items(*, prune_noise: bool = True, db_path: Path | None = None) -> dict[str, int]:
    """Re-run taxonomy, region inference, entities, unit pricing, importance scoring, and terminology cleanup on stored rows."""
    from radar.intelligence import enrich_item_intelligence
    from radar.translate import normalize_storage_terminology

    pruned = updated = recategorized_kind = 0
    with connect(db_path) as cn:
        rows = cn.execute("SELECT * FROM items").fetchall()
        for r in rows:
            item_id = r["id"]
            title = r["title"] or ""
            summary = r["summary"] or ""
            source = r["source"] or ""
            kind = r["kind"] or "产业动态"

            if prune_noise and is_noise_item(title, summary, kind, source):
                cn.execute("DELETE FROM items WHERE id=?", (item_id,))
                pruned += 1
                continue

            # Re-route misfiled NEA portal reports / statistics cleanly
            if source.startswith("国家能源局"):
                from radar.taxonomy import detect_policy_or_industry

                better_kind = detect_policy_or_industry(title)
                if better_kind != kind:
                    kind = better_kind
                    recategorized_kind += 1

            cls = classify_tech(title, summary, "general")
            tech_tags = cls.tech_tags or ["general"]
            primary_cat = tech_tags[0]
            p_status = r["policy_status"]
            if kind == "政策文件" and (not p_status or p_status == "unknown"):
                p_status = detect_policy_status(title, r["sub_kind"] or "")
            p_stage = r["project_stage"]
            if kind == "产业动态" and (not p_stage or p_stage == "unknown"):
                p_stage = detect_project_stage(title, summary)
            cap = r["capacity_info"] or extract_capacity(f"{title} {summary}")
            doc_num = r["doc_number"] or extract_doc_number(f"{title} {summary}")

            # Force geography inference for international media & CNESA global columns
            is_global_outlet = (
                r["region"] == "INTL"
                or source in ("Energy-Storage.news", "PV Magazine", "Utility Dive", "RenewEconomy", "Canary Media")
                or "市场动态" in source
                or "政策动态" in source
                or "产业观察" in source
            )
            intel = enrich_item_intelligence(
                {
                    "title": title,
                    "summary": summary,
                    "source": source,
                    "publisher": r["publisher"] or source,
                    "kind": kind,
                    "sub_kind": r["sub_kind"],
                    "region": r["region"] or "INTL",
                    "credibility_tier": r["credibility_tier"] or "S1",
                    "policy_status": p_status,
                    "project_stage": p_stage,
                    "capacity_info": cap,
                    "price_info": None,
                    "solid_state_status": cls.solid_state_status,
                    "is_preprint": bool(r["is_preprint"]),
                    "date_quality": r["date_quality"],
                },
                force_region=is_global_outlet,
            )
            new_sum_zh = normalize_storage_terminology(r["summary_zh"]) if r["summary_zh"] else r["summary_zh"]
            cn.execute(
                """UPDATE items SET
                    kind=?, category=?, primary_category=?, solid_state_status=?, sub_tags_json=?,
                    region=?, policy_status=?, project_stage=?, capacity_info=?, doc_number=?,
                    needs_review=?, price_info=?, entities_json=?, event_type=?, journal_tier=?,
                    importance_score=?, importance_level=?, importance_reasons_json=?, summary_zh=?
                WHERE id=?""",
                (
                    kind,
                    primary_cat,
                    primary_cat,
                    cls.solid_state_status,
                    json.dumps(cls.sub_tags, ensure_ascii=False),
                    intel["region"],
                    p_status,
                    p_stage,
                    cap,
                    doc_num,
                    int(bool(cls.needs_review)),
                    intel["price_info"],
                    json.dumps(intel["entities"], ensure_ascii=False),
                    intel["event_type"],
                    intel["journal_tier"],
                    int(intel["importance_score"]),
                    intel["importance_level"],
                    json.dumps(intel["importance_reasons"], ensure_ascii=False),
                    new_sum_zh,
                    item_id,
                ),
            )
            cn.execute("DELETE FROM item_tech_tags WHERE item_id=?", (item_id,))
            for tg in tech_tags:
                cn.execute("INSERT OR IGNORE INTO item_tech_tags(item_id, tag) VALUES(?, ?)", (item_id, tg))
            updated += 1
    return {"updated": updated, "pruned": pruned, "recategorized_kind": recategorized_kind}


def get_counts(db_path: Path | None = None) -> dict[str, Any]:
    with connect(db_path) as cn:
        total = cn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        kind_counts = {r["kind"]: r["c"] for r in cn.execute("SELECT kind, COUNT(*) c FROM items GROUP BY kind").fetchall()}
        tech_counts = {r["tag"]: r["c"] for r in cn.execute("SELECT tag, COUNT(DISTINCT item_id) c FROM item_tech_tags GROUP BY tag").fetchall()}
        cross_rows = cn.execute(
            "SELECT i.kind, tt.tag, COUNT(DISTINCT i.id) c "
            "FROM items i JOIN item_tech_tags tt ON i.id = tt.item_id "
            "GROUP BY i.kind, tt.tag"
        ).fetchall()
        by_tech_by_kind: dict[str, dict[str, int]] = {}
        by_kind_by_tech: dict[str, dict[str, int]] = {}
        for r in cross_rows:
            by_tech_by_kind.setdefault(r["kind"], {})[r["tag"]] = r["c"]
            by_kind_by_tech.setdefault(r["tag"], {})[r["kind"]] = r["c"]
        verified_dates = cn.execute("SELECT COUNT(*) FROM items WHERE date_quality='verified'").fetchone()[0]
        today_prefix = config.shanghai_now().date().isoformat()
        return {
            "total": total,
            "verified_dates": verified_dates,
            "unverified_dates": total - verified_dates,
            "by_kind": kind_counts,
            "by_tech": tech_counts,
            "by_tech_by_kind": by_tech_by_kind,
            "by_kind_by_tech": by_kind_by_tech,
            "as_of_date": today_prefix,
        }


def get_status(refresh_running: bool = False, db_path: Path | None = None) -> dict[str, Any]:
    counts = get_counts(db_path)
    with connect(db_path) as cn:
        sources = [dict(r) for r in cn.execute("SELECT * FROM source_runs ORDER BY kind, name").fetchall()]
        last_run = cn.execute("SELECT * FROM refresh_log ORDER BY started_at DESC LIMIT 1").fetchone()
        last_ok = cn.execute(
            "SELECT MAX(last_success_at) AS ts FROM source_runs WHERE last_success_at IS NOT NULL"
        ).fetchone()["ts"]
        sched = {r["key"]: r["value"] for r in cn.execute("SELECT key, value FROM scheduler_state").fetchall()}
    return {
        **counts,
        "sources": sources,
        "last_run": dict(last_run) if last_run else None,
        "last_success_at": last_ok,
        "scheduler_state": sched,
        "timezone": "Asia/Shanghai",
        "schedule_time": f"{config.SCHEDULE_HOUR:02d}:{config.SCHEDULE_MINUTE:02d}",
        "refresh_running": refresh_running,
    }


def build_categories_payload(db_path: Path | None = None) -> dict[str, Any]:
    counts = get_counts(db_path)
    by_kind = counts["by_kind"]
    by_tech = counts["by_tech"]
    kinds = [{**k, "count": by_kind.get(k["id"], 0)} for k in config.KINDS]
    tech = [
        {"id": tid, "name": name, "parent": parent, "group": grp, "count": by_tech.get(tid, 0)}
        for tid, name, parent, grp in config.TECH_CATEGORIES
    ]
    return {
        "kinds": kinds,
        "categories": tech,
        "by_tech_by_kind": counts["by_tech_by_kind"],
        "by_kind_by_tech": counts["by_kind_by_tech"],
        "policy_statuses": config.POLICY_STATUS_LABELS,
        "project_stages": config.PROJECT_STAGE_LABELS,
        "regions": config.REGIONS,
        "event_types": config.EVENT_TYPE_LABELS,
        "importance_labels": config.IMPORTANCE_LABELS,
        "total": counts["total"],
    }


def export_all_items(db_path: Path | None = None) -> list[dict[str, Any]]:
    order_sql = (
        "CASE WHEN date_quality='verified' AND published_at IS NOT NULL THEN 0 ELSE 1 END ASC, "
        "COALESCE(published_at, '') DESC, fetched_at DESC"
    )
    with connect(db_path) as cn:
        rows = cn.execute(f"SELECT * FROM items ORDER BY {order_sql}").fetchall()
        return _hydrate_items(cn, rows)


def checkpoint_db(db_path: Path | None = None) -> None:
    target = Path(db_path) if db_path else get_db_path()
    with connect(target) as cn:
        cn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        cn.commit()


def record_source_run(
    name: str,
    *,
    source_id: str,
    kind: str,
    ok: bool,
    status_code: str,
    candidates: int = 0,
    inserted: int = 0,
    updated: int = 0,
    deduped: int = 0,
    rejected: int = 0,
    duration_ms: int = 0,
    error: str | None = None,
    db_path: Path | None = None,
) -> None:
    now = utcnow_iso()
    count = inserted + updated + deduped
    with connect(db_path) as cn:
        prev = cn.execute("SELECT last_success_at FROM source_runs WHERE name=?", (name,)).fetchone()
        last_ok = now if ok else (prev["last_success_at"] if prev else None)
        cn.execute(
            """INSERT INTO source_runs(
                name, source_id, kind, ok, status_code, count, candidates, inserted,
                updated, deduped, rejected, duration_ms, error, checked_at, last_success_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET
                source_id=excluded.source_id, kind=excluded.kind, ok=excluded.ok,
                status_code=excluded.status_code, count=excluded.count,
                candidates=excluded.candidates, inserted=excluded.inserted,
                updated=excluded.updated, deduped=excluded.deduped,
                rejected=excluded.rejected, duration_ms=excluded.duration_ms,
                error=excluded.error, checked_at=excluded.checked_at,
                last_success_at=COALESCE(excluded.last_success_at, source_runs.last_success_at)""",
            (name, source_id, kind, int(ok), status_code, count, candidates, inserted, updated, deduped, rejected, duration_ms, error, now, last_ok),
        )


def prune_stale_source_runs(active_names: list[str], db_path: Path | None = None) -> int:
    """Remove status rows for retired/replaced connectors without touching any stored items."""
    if not active_names:
        return 0
    placeholders = ",".join("?" for _ in active_names)
    with connect(db_path) as cn:
        cur = cn.execute(f"DELETE FROM source_runs WHERE name NOT IN ({placeholders})", active_names)
        return cur.rowcount


def get_scheduler_state(key: str, db_path: Path | None = None) -> str | None:
    with connect(db_path) as cn:
        row = cn.execute("SELECT value FROM scheduler_state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None


def set_scheduler_state(key: str, value: str, db_path: Path | None = None) -> None:
    with connect(db_path) as cn:
        cn.execute(
            "INSERT INTO scheduler_state(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, utcnow_iso()),
        )


def backup_db(target_path: Path | None = None, db_path: Path | None = None) -> Path:
    src_path = db_path or get_db_path()
    if not src_path.exists():
        setup(src_path)
    if target_path is None:
        config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = config.shanghai_now().strftime("%Y%m%d_%H%M%S")
        target_path = config.BACKUP_DIR / f"radar_{stamp}.sqlite3"
    else:
        target_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(target_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target_path


def restore_db(backup_path: Path, db_path: Path | None = None) -> None:
    dst_path = db_path or get_db_path()
    if not backup_path.exists():
        raise FileNotFoundError(f"备份文件不存在: {backup_path}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_path, dst_path)
    # Remove stale WAL/SHM files so restored DB opens cleanly
    for suffix in ("-wal", "-shm"):
        side = Path(str(dst_path) + suffix)
        if side.exists():
            side.unlink()
