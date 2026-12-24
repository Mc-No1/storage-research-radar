"""Daily additions digest builder (grouped by Asia/Shanghai ingestion date)."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from radar import config
from radar.storage import _hydrate_items, connect

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def to_shanghai_date(iso_ts: str | None) -> str | None:
    """Convert an ISO-8601 timestamp into its Asia/Shanghai YYYY-MM-DD date."""
    raw = (iso_ts or "").strip()
    if not raw:
        return None
    if DATE_RE.match(raw):
        return raw
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(config.TZ).date().isoformat()
    except Exception:
        return raw[:10] if DATE_RE.match(raw[:10]) else None


def shanghai_day_utc_bounds(date_str: str) -> tuple[str, str]:
    """Return [start_iso, end_iso) UTC ISO bounds for an Asia/Shanghai calendar date."""
    day = dt.date.fromisoformat(date_str)
    start_local = dt.datetime.combine(day, dt.time.min, tzinfo=config.TZ)
    end_local = start_local + dt.timedelta(days=1)
    return (
        start_local.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat(),
        end_local.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat(),
    )


def format_day_label(date_str: str, today: dt.date) -> tuple[str, str]:
    """Return (relative_label, weekday_zh) for a YYYY-MM-DD date string."""
    try:
        d = dt.date.fromisoformat(date_str)
    except ValueError:
        return (date_str, "")
    delta = (today - d).days
    weekday = WEEKDAYS_ZH[d.weekday()]
    if delta == 0:
        return ("今天", weekday)
    if delta == 1:
        return ("昨天", weekday)
    if delta == 2:
        return ("前天", weekday)
    return (f"{d.month:02d}/{d.day:02d}", weekday)


def build_daily_digest(
    *,
    days_limit: int = 30,
    date: str | None = None,
    include_items: bool = True,
    db_path: Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Aggregate newly ingested items and refresh runs by Asia/Shanghai date."""
    ref_now = (now or config.shanghai_now()).astimezone(config.TZ)
    today_date = ref_now.date()
    today_key = today_date.isoformat()
    yesterday_key = (today_date - dt.timedelta(days=1)).isoformat()
    max_days = max(1, min(180, int(days_limit or 30)))

    with connect(db_path) as cn:
        rows = cn.execute(
            "SELECT id, fetched_at, kind, primary_category, date_quality, published_at, importance_level, importance_score "
            "FROM items ORDER BY fetched_at DESC"
        ).fetchall()
        tag_rows = cn.execute("SELECT item_id, tag FROM item_tech_tags").fetchall()
        run_rows = cn.execute(
            "SELECT run_id, started_at, ended_at, trigger_type, attempted, succeeded, failed, inserted_total "
            "FROM refresh_log ORDER BY started_at DESC LIMIT 200"
        ).fetchall()

        tags_by_item: dict[str, list[str]] = defaultdict(list)
        for tr in tag_rows:
            tags_by_item[tr["item_id"]].append(tr["tag"])

        by_day_total: Counter[str] = Counter()
        by_day_verified: Counter[str] = Counter()
        by_day_p0: Counter[str] = Counter()
        by_day_p1: Counter[str] = Counter()
        by_day_kind: dict[str, Counter[str]] = defaultdict(Counter)
        by_day_tech: dict[str, Counter[str]] = defaultdict(Counter)
        by_day_latest: dict[str, str] = {}

        for r in rows:
            day_key = to_shanghai_date(r["fetched_at"])
            if not day_key:
                continue
            by_day_total[day_key] += 1
            if r["date_quality"] == "verified":
                by_day_verified[day_key] += 1
            lvl = r["importance_level"] or "P2"
            if lvl == "P0":
                by_day_p0[day_key] += 1
            elif lvl == "P1":
                by_day_p1[day_key] += 1
            by_day_kind[day_key][r["kind"]] += 1
            for tg in tags_by_item.get(r["id"]) or [r["primary_category"] or "general"]:
                by_day_tech[day_key][tg] += 1
            prev_ts = by_day_latest.get(day_key, "")
            if (r["fetched_at"] or "") > prev_ts:
                by_day_latest[day_key] = r["fetched_at"] or ""

        runs_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rr in run_rows:
            day_key = to_shanghai_date(rr["ended_at"] or rr["started_at"])
            if not day_key:
                continue
            runs_by_day[day_key].append(dict(rr))

        all_day_keys = sorted(by_day_total.keys(), reverse=True)
        selected_keys = all_day_keys[:max_days]

        days: list[dict[str, Any]] = []
        for dk in selected_keys:
            rel_label, weekday = format_day_label(dk, today_date)
            kind_map = {k["id"]: by_day_kind[dk].get(k["id"], 0) for k in config.KINDS}
            top_tech = [
                {"id": tid, "name": config.TECH_NAMES.get(tid, tid), "count": cnt}
                for tid, cnt in by_day_tech[dk].most_common(6)
            ]
            day_runs = runs_by_day.get(dk, [])
            valid_runs = [x for x in day_runs if (x.get("attempted") or 0) > 0]
            best_run = max(valid_runs, key=lambda x: (x.get("attempted") or 0, x.get("started_at") or "")) if valid_runs else None
            days.append(
                {
                    "date": dk,
                    "label": rel_label,
                    "weekday": weekday,
                    "is_today": dk == today_key,
                    "total": by_day_total[dk],
                    "p0_count": by_day_p0[dk],
                    "p1_count": by_day_p1[dk],
                    "verified_dates": by_day_verified[dk],
                    "by_kind": kind_map,
                    "top_tech": top_tech,
                    "latest_fetched_at": by_day_latest.get(dk) or None,
                    "run_count": len(day_runs),
                    "last_run": best_run,
                }
            )

        latest_date = all_day_keys[0] if all_day_keys else None
        selected_date = None
        items: list[dict[str, Any]] = []
        top_signals: list[dict[str, Any]] = []
        if include_items:
            from radar.intelligence import cluster_items

            if date and DATE_RE.match(date):
                selected_date = date
            else:
                selected_date = latest_date
            if selected_date:
                start_utc, end_utc = shanghai_day_utc_bounds(selected_date)
                item_rows = cn.execute(
                    "SELECT * FROM items WHERE fetched_at >= ? AND fetched_at < ? "
                    "ORDER BY CASE WHEN date_quality='verified' AND published_at IS NOT NULL THEN 0 ELSE 1 END ASC, "
                    "COALESCE(published_at, '') DESC, fetched_at DESC",
                    (start_utc, end_utc),
                ).fetchall()
                items = cluster_items(_hydrate_items(cn, item_rows))
                top_signals = sorted(
                    [x for x in items if (x.get("importance_level") in ("P0", "P1"))],
                    key=lambda x: (x.get("importance_score") or 0, x.get("published_at") or ""),
                    reverse=True,
                )[:5]

    payload: dict[str, Any] = {
        "timezone": "Asia/Shanghai",
        "today_date": today_key,
        "yesterday_date": yesterday_key,
        "latest_date": latest_date,
        "today_count": by_day_total.get(today_key, 0),
        "yesterday_count": by_day_total.get(yesterday_key, 0),
        "days_total": len(all_day_keys),
        "days": days,
    }
    if include_items:
        payload["selected_date"] = selected_date
        payload["items"] = items
        payload["top_signals"] = top_signals
    return payload
