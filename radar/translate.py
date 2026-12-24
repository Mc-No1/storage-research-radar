"""Best-effort free machine translation for Chinese summaries (zero third-party deps)."""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from radar import config
from radar.storage import connect

LOG = logging.getLogger("storage_radar.translate")

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_PREFIX_RE = re.compile(r"^\s*(?:Abstract|ABSTRACT|摘要)[:：\s]+")
_WP_BOILERPLATE_RE = re.compile(r"\s*The post\s+.+?\s+appeared first on\s+.+$", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_BAD_MARKERS = ("MYMEMORY WARNING", "QUOTA EXCEEDED", "INVALID TARGET LANGUAGE", "<!DOCTYPE", "<html")

GOOGLE_GTX_URL = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"


def has_enough_cjk(text: str, min_ratio: float = 0.25) -> bool:
    """Return True if text already contains a meaningful share of Chinese characters."""
    s = re.sub(r"\s+", "", text or "")
    if not s:
        return False
    cjk_count = len(_CJK_RE.findall(s))
    if cjk_count >= 12:
        return True
    return (cjk_count / len(s)) >= min_ratio and cjk_count >= 2


def clean_source_summary(text: str | None, max_len: int = 320) -> str:
    """Strip abstract prefixes, HTML tags, RSS boilerplate, and excess whitespace before translation."""
    raw = _HTML_TAG_RE.sub(" ", str(text or ""))
    raw = _PREFIX_RE.sub("", raw)
    cleaned = " ".join(raw.split()).strip()
    cleaned = _WP_BOILERPLATE_RE.sub("", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    # Cut cleanly on word boundary where possible
    cut = cleaned[:max_len]
    sp = cut.rfind(" ")
    if sp > int(max_len * 0.7):
        cut = cut[:sp]
    return cut.rstrip(" ,;:.") + "…"


def _is_valid_zh(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    upper = s.upper()
    if any(m in upper for m in _BAD_MARKERS):
        return False
    return bool(_CJK_RE.search(s))


def _default_get_json(url: str, timeout: float = 10.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def translate_via_google_gtx(text: str, *, get_json: Callable[[str, float], Any] = _default_get_json, timeout: float = 10.0) -> str:
    params = urllib.parse.urlencode({"client": "gtx", "sl": "en", "tl": "zh-CN", "dt": "t", "q": text})
    data = get_json(f"{GOOGLE_GTX_URL}?{params}", timeout)
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise ValueError("unexpected google_gtx payload")
    parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str)]
    result = "".join(parts).strip()
    if not _is_valid_zh(result):
        raise ValueError("google_gtx returned non-Chinese or empty text")
    return result


def translate_via_mymemory(text: str, *, get_json: Callable[[str, float], Any] = _default_get_json, timeout: float = 10.0) -> str:
    params = urllib.parse.urlencode({"langpair": "en|zh-CN", "q": text})
    data = get_json(f"{MYMEMORY_URL}?{params}", timeout)
    if not isinstance(data, dict):
        raise ValueError("unexpected mymemory payload")
    status = data.get("responseStatus")
    if status not in (200, "200", None):
        raise urllib.error.HTTPError(MYMEMORY_URL, int(status or 500), "mymemory error", {}, None)
    resp_data = data.get("responseData") or {}
    result = str(resp_data.get("translatedText") or "").strip()
    if not _is_valid_zh(result):
        raise ValueError("mymemory returned invalid or warning text")
    return result


# Energy storage domain glossary applied post-translation so machine output reads naturally to industry practitioners.
POST_GLOSSARY: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"电网充电规则|电力网络充电规则|网络充电规则"), "电网输配电价/过网费规则"),
    (re.compile(r"电网电价改革"), "电网输配电价改革"),
    (re.compile(r"长期电力存储|长持续时间电力存储"), "长时电力储能"),
    (re.compile(r"长期储能|较长持续时间储能|长持续时间储能"), "长时储能"),
    (re.compile(r"电池存储"), "电池储能"),
    (re.compile(r"电力存储"), "电力储能"),
    (re.compile(r"能量存储|能源存储"), "储能"),
    (re.compile(r"热能存储"), "热储能"),
    (re.compile(r"飞轮存储"), "飞轮储能"),
    (re.compile(r"抽水蓄能存储|抽水存储"), "抽水蓄能"),
    (re.compile(r"固体电解质界面"), "固体电解质界面（SEI）"),
    (re.compile(r"固体电解质(?!界面)"), "固态电解质"),
    (re.compile(r"无阳极"), "无负极"),
    (re.compile(r"硬碳阳极"), "硬碳负极"),
    (re.compile(r"锂金属阳极"), "锂金属负极"),
    (re.compile(r"复合阴极"), "复合正极"),
    (re.compile(r"硫酸铁钠阴极"), "硫酸铁钠正极"),
    (re.compile(r"高压阴极"), "高压正极"),
    (re.compile(r"正极和固体电解质"), "正极与固态电解质"),
    (re.compile(r"协调场继电器"), "配位场中继"),
    (re.compile(r"互联队列|互连队列"), "并网排队队列"),
    (re.compile(r"网格形成|成网型"), "构网型"),
    (re.compile(r"电力购买协议"), "购电协议（PPA）"),
    (re.compile(r"电池水平"), "电芯/电池层级"),
    (re.compile(r"最终投资决定"), "最终投资决策（FID）"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*千兆瓦时"), r"\1 GWh"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*千兆瓦"), r"\1 GW"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*兆瓦时"), r"\1 MWh"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*兆瓦"), r"\1 MW"),
    (re.compile(r"许多千兆瓦"), "数吉瓦"),
]


def normalize_storage_terminology(zh_text: str) -> str:
    """Fix common literal machine-translation errors using an energy storage industry glossary."""
    out = (zh_text or "").strip()
    for rx, repl in POST_GLOSSARY:
        out = rx.sub(repl, out)
    # Fix generic cathode/anode literal translation when inside battery context
    if re.search(r"电池|电芯|储能|正极|负极|电解质|锂|钠", out):
        out = out.replace("阴极", "正极").replace("阳极", "负极")
    return out


def translate_en_to_zh(
    text: str,
    *,
    get_json: Callable[[str, float], Any] = _default_get_json,
    timeout: float = 10.0,
) -> tuple[str | None, str]:
    """Translate English text into Chinese via free endpoints with domain glossary normalization."""
    cleaned = clean_source_summary(text)
    if not cleaned:
        return None, "empty"
    if has_enough_cjk(cleaned):
        return cleaned, "already_zh"

    saw_429 = False
    for name, fn in (("google_gtx", translate_via_google_gtx), ("mymemory", translate_via_mymemory)):
        try:
            zh = normalize_storage_terminology(fn(cleaned, get_json=get_json, timeout=timeout))
            return zh, name
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                saw_429 = True
            LOG.debug("Translate provider %s HTTP %s", name, exc.code)
        except Exception as exc:
            LOG.debug("Translate provider %s failed: %s", name, exc)
    return None, ("rate_limited" if saw_429 else "failed")


def translate_missing_summaries(
    *,
    limit: int = 80,
    fetched_date: str | None = None,
    sleep_seconds: float = 0.2,
    db_path: Path | None = None,
    translate_fn: Callable[[str], tuple[str | None, str]] | None = None,
) -> dict[str, Any]:
    """Populate items.summary_zh for newest rows missing Chinese summaries without overwriting originals."""
    if os.environ.get("RADAR_DISABLE_TRANSLATE", "") == "1":
        return {"skipped": True, "reason": "disabled", "translated": 0, "failed": 0, "attempted": 0}

    max_rows = max(0, int(limit))
    if max_rows == 0:
        return {"skipped": False, "translated": 0, "failed": 0, "attempted": 0, "rate_limited": False}

    wh = ["(summary_zh IS NULL OR trim(summary_zh) = '')", "COALESCE(language, 'en') != 'zh'"]
    args: list[Any] = []
    if fetched_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", fetched_date):
        from radar.digest import shanghai_day_utc_bounds

        start_utc, end_utc = shanghai_day_utc_bounds(fetched_date)
        wh.append("fetched_at >= ? AND fetched_at < ?")
        args.extend([start_utc, end_utc])

    with connect(db_path) as cn:
        rows = cn.execute(
            f"SELECT id, title, summary, language FROM items "
            f"WHERE {' AND '.join(wh)} ORDER BY fetched_at DESC LIMIT ?",
            args + [max_rows],
        ).fetchall()

    tx_fn = translate_fn or (lambda t: translate_en_to_zh(t))
    attempted = translated = skipped_zh = failed = consecutive_fail = 0
    rate_limited = False

    updates: list[tuple[str, str]] = []
    for row in rows:
        raw_sum = clean_source_summary(row["summary"])
        raw_title = " ".join(str(row["title"] or "").split()).strip()
        # Skip Chinese rows that already have a Chinese summary or have no English content to translate
        if raw_sum and has_enough_cjk(raw_sum):
            skipped_zh += 1
            continue
        if not raw_sum and (row["language"] == "zh" or has_enough_cjk(raw_title)):
            skipped_zh += 1
            continue

        is_title_fallback = not bool(raw_sum)
        src_text = raw_title if is_title_fallback else raw_sum
        if not src_text:
            continue

        attempted += 1
        zh_text, status = tx_fn(src_text)
        if zh_text:
            final_zh = f"标题译文：{zh_text}" if is_title_fallback else zh_text
            updates.append((final_zh, row["id"]))
            translated += 1
            consecutive_fail = 0
        else:
            failed += 1
            consecutive_fail += 1
            if status == "rate_limited":
                rate_limited = True
            if rate_limited or consecutive_fail >= 4:
                LOG.warning("Stopping translation batch early (status=%s, consecutive_fail=%d)", status, consecutive_fail)
                break
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    if updates:
        with connect(db_path) as cn:
            cn.executemany("UPDATE items SET summary_zh=? WHERE id=?", updates)

    return {
        "skipped": False,
        "attempted": attempted,
        "translated": translated,
        "skipped_zh": skipped_zh,
        "failed": failed,
        "rate_limited": rate_limited,
    }
