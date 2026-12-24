"""100% free executive daily brief builder and optional Webhook/Telegram notifier."""
from __future__ import annotations

import json
import logging
import os
import urllib.parse
from pathlib import Path
from typing import Any

from radar import config
from radar.digest import build_daily_digest
from radar.http_client import fetch_url

LOG = logging.getLogger("storage_radar.notifier")
KIND_ORDER = ("政策文件", "产业动态", "市场报告", "研究论文")
KIND_SHORT = {"政策文件": "政策", "产业动态": "产业", "市场报告": "报告", "研究论文": "科研"}
TECH_SHORT = {
    "li-all-solid": "全固态锂电",
    "li-other": "非全固态锂电",
    "other-solid": "其他固态电池",
    "flow": "液流电池",
    "solar-storage": "光储协同",
    "physical": "物理储能",
    "electrochemical": "其他电化学",
    "hydrogen": "氢储能",
    "long-duration": "长时与电网",
    "general": "综合储能",
}


def _short_summary(item: dict[str, Any], limit: int = 120) -> str:
    txt = str(item.get("summary_zh") or item.get("summary") or "").strip()
    txt = " ".join(txt.split())
    if not txt or txt == str(item.get("title") or "").strip():
        return ""
    if len(txt) <= limit:
        return txt
    return txt[:limit].rstrip("，。；,; ") + "…"


def _item_badges(item: dict[str, Any]) -> str:
    tags = [TECH_SHORT.get(t, t) for t in (item.get("tech_tags") or []) if t and t != "general"]
    ents = [e for e in (item.get("entities") or [])[:2] if e]
    parts: list[str] = []
    if tags:
        parts.append("/".join(dict.fromkeys(tags[:2])))
    if ents:
        parts.append("·".join(ents))
    if item.get("price_info"):
        parts.append(str(item["price_info"]))
    elif item.get("capacity_info"):
        parts.append(str(item["capacity_info"]))
    return f" [{' | '.join(parts)}]" if parts else ""


def build_executive_brief(
    *,
    date: str | None = None,
    db_path: Path | None = None,
    site_url: str | None = None,
) -> dict[str, Any]:
    """Build structured + Markdown/plain-text executive brief for a single Shanghai date."""
    digest = build_daily_digest(days_limit=14, date=date, include_items=True, db_path=db_path)
    target_date = digest.get("selected_date") or digest.get("today_date") or ""
    day_meta = next((d for d in (digest.get("days") or []) if d.get("date") == target_date), None)
    items = digest.get("items") or []
    top_signals = digest.get("top_signals") or []
    p0_count = sum(1 for x in items if x.get("importance_level") == "P0")
    p1_count = sum(1 for x in items if x.get("importance_level") == "P1")
    by_kind = {k: sum(1 for x in items if x.get("kind") == k) for k in KIND_ORDER}
    weekday = day_meta.get("weekday", "") if day_meta else ""
    public_url = (site_url or os.environ.get("RADAR_SITE_URL") or "").strip()

    kind_line = " · ".join(f"{KIND_SHORT[k]} {by_kind[k]}" for k in KIND_ORDER if by_kind[k] > 0)
    md_lines = [
        f"# 储能研究雷达 · 情报简报（{target_date} {weekday}）".strip(),
        f"新增 **{len(items)}** 条（重磅 P0: **{p0_count}** · 重点 P1: **{p1_count}**）"
        + (f"｜{kind_line}" if kind_line else ""),
        "",
    ]

    if top_signals:
        md_lines.append("## 一、核心信号（Top 5）")
        for idx, it in enumerate(top_signals[:5], 1):
            lvl = "重磅" if it.get("importance_level") == "P0" else "重点"
            ks = KIND_SHORT.get(it.get("kind") or "", it.get("kind") or "")
            reasons = " / ".join((it.get("importance_reasons") or [])[:3])
            src = it.get("source") or it.get("publisher") or ""
            dt_str = it.get("published_at") or ""
            meta = f"{src} · {dt_str}" if dt_str else src
            md_lines.append(f"{idx}. 【{lvl}·{ks}】{it.get('title', '')}{_item_badges(it)}（{meta}）")
            detail_bits = [b for b in (reasons, _short_summary(it, 120)) if b]
            if detail_bits:
                md_lines.append(f"   {'｜'.join(detail_bits)}")
            if it.get("url"):
                md_lines.append(f"   {it['url']}")
        md_lines.append("")

    md_lines.append("## 二、分板块新增明细")
    for kind_id in KIND_ORDER:
        grp = [x for x in items if x.get("kind") == kind_id]
        if not grp:
            continue
        grp.sort(key=lambda x: (x.get("importance_score") or 0, x.get("published_at") or ""), reverse=True)
        md_lines.append(f"### {kind_id}（{len(grp)}）")
        for it in grp[:10]:
            src = it.get("source") or it.get("publisher") or ""
            dt_str = it.get("published_at") or ""
            meta = f"{src} · {dt_str}" if dt_str else src
            prefix = "[重磅] " if it.get("importance_level") == "P0" else ""
            md_lines.append(f"- {prefix}{it.get('title', '')}{_item_badges(it)}（{meta}）")
            s_txt = _short_summary(it, 110)
            if s_txt:
                md_lines.append(f"  摘要：{s_txt}")
            if it.get("url"):
                md_lines.append(f"  {it['url']}")
        if len(grp) > 10:
            md_lines.append(f"- …其余 {len(grp) - 10} 条请查看完整页面")
        md_lines.append("")

    if public_url:
        md_lines.append(f"完整雷达与筛选：{public_url}")

    markdown_text = "\n".join(md_lines).strip()
    plain_text = markdown_text.replace("**", "").replace("### ", "").replace("## ", "").replace("# ", "")

    return {
        "date": target_date,
        "weekday": weekday,
        "generated_at": config.utcnow_iso(),
        "total": len(items),
        "p0_count": p0_count,
        "p1_count": p1_count,
        "by_kind": by_kind,
        "top_signals": [
            {
                "id": it.get("id"),
                "title": it.get("title"),
                "url": it.get("url"),
                "kind": it.get("kind"),
                "region": it.get("region"),
                "source": it.get("source"),
                "published_at": it.get("published_at"),
                "importance_level": it.get("importance_level"),
                "importance_score": it.get("importance_score"),
                "importance_reasons": it.get("importance_reasons") or [],
                "price_info": it.get("price_info"),
                "capacity_info": it.get("capacity_info"),
                "entities": it.get("entities") or [],
                "summary_zh": it.get("summary_zh") or it.get("summary"),
            }
            for it in top_signals[:5]
        ],
        "markdown": markdown_text,
        "plain_text": plain_text,
    }


def detect_webhook_provider(url: str) -> str:
    host = (urllib.parse.urlsplit((url or "").strip()).hostname or "").lower()
    if host.endswith("feishu.cn") or host.endswith("larksuite.com"):
        return "feishu"
    if host.endswith("dingtalk.com"):
        return "dingtalk"
    if host.endswith("weixin.qq.com"):
        return "wecom"
    return "generic"


def build_webhook_payload(provider: str, brief: dict[str, Any]) -> dict[str, Any]:
    title = f"储能研究雷达 · {brief['date']} 新增 {brief['total']} 条（重磅 {brief['p0_count']}）"
    if provider == "feishu":
        return {"msg_type": "text", "content": {"text": brief["plain_text"][:3800]}}
    if provider == "dingtalk":
        return {"msg_type": "markdown", "markdown": {"title": title, "text": brief["markdown"][:3800]}}
    if provider == "wecom":
        return {"msg_type": "markdown", "markdown": {"content": brief["markdown"][:3800]}}
    return {
        "title": title,
        "date": brief["date"],
        "total": brief["total"],
        "p0_count": brief["p0_count"],
        "p1_count": brief["p1_count"],
        "by_kind": brief["by_kind"],
        "top_signals": brief["top_signals"],
        "markdown": brief["markdown"],
        "text": brief["plain_text"],
    }


def send_webhook_notification(
    *,
    date: str | None = None,
    db_path: Path | None = None,
    webhook_url: str | None = None,
    tg_bot_token: str | None = None,
    tg_chat_id: str | None = None,
    site_url: str | None = None,
    min_items: int = 1,
) -> dict[str, Any]:
    """Push today's executive brief to configured free Webhook / Telegram Bot channels."""
    wh_url = (webhook_url if webhook_url is not None else os.environ.get("RADAR_WEBHOOK_URL", "")).strip()
    tg_tok = (tg_bot_token if tg_bot_token is not None else os.environ.get("RADAR_TG_BOT_TOKEN", "")).strip()
    tg_cid = (tg_chat_id if tg_chat_id is not None else os.environ.get("RADAR_TG_CHAT_ID", "")).strip()

    if not wh_url and not (tg_tok and tg_cid):
        return {"ok": True, "skipped": True, "reason": "not_configured"}

    target_date = date or config.shanghai_now().date().isoformat()
    brief = build_executive_brief(date=target_date, db_path=db_path, site_url=site_url)
    if brief["total"] < max(0, int(min_items)):
        return {
            "ok": True,
            "skipped": True,
            "reason": "no_new_items",
            "date": target_date,
            "total": brief["total"],
        }

    deliveries: list[dict[str, Any]] = []
    if wh_url:
        provider = detect_webhook_provider(wh_url)
        payload = build_webhook_payload(provider, brief)
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            resp = fetch_url(
                wh_url,
                timeout=15,
                retries=1,
                method="POST",
                data=raw,
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            deliveries.append({"channel": f"webhook:{provider}", "ok": 200 <= resp.status < 300, "status": resp.status})
        except Exception as exc:
            LOG.warning("Webhook notification failed (%s): %s", provider, exc)
            deliveries.append({"channel": f"webhook:{provider}", "ok": False, "error": str(exc)[:180]})

    if tg_tok and tg_cid:
        tg_url = f"https://api.telegram.org/bot{tg_tok}/sendMessage"
        tg_payload = {
            "chat_id": tg_cid,
            "text": brief["plain_text"][:3900],
            "disable_web_page_preview": True,
        }
        try:
            resp = fetch_url(
                tg_url,
                timeout=15,
                retries=1,
                method="POST",
                data=json.dumps(tg_payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
            )
            deliveries.append({"channel": "telegram", "ok": 200 <= resp.status < 300, "status": resp.status})
        except Exception as exc:
            LOG.warning("Telegram notification failed: %s", exc)
            deliveries.append({"channel": "telegram", "ok": False, "error": str(exc)[:180]})

    return {
        "ok": all(d.get("ok") for d in deliveries),
        "skipped": False,
        "date": brief["date"],
        "total": brief["total"],
        "p0_count": brief["p0_count"],
        "deliveries": deliveries,
    }
