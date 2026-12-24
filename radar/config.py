"""Configuration, timezone fallback, taxonomy constants, and source registry."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("RADAR_DB", str(ROOT / "data" / "radar.sqlite3")))
BACKUP_DIR = Path(os.environ.get("RADAR_BACKUP_DIR", str(ROOT / "data" / "backups")))
PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "0.0.0.0")
ADMIN_TOKEN = os.environ.get("RADAR_ADMIN_TOKEN", "")
OPENALEX_API_KEY = os.environ.get("OPENALEX_API_KEY", "")
DISABLE_SCHEDULE = os.environ.get("RADAR_DISABLE_SCHEDULE", "") == "1"
SCHEDULE_HOUR = int(os.environ.get("RADAR_SCHEDULE_HOUR", "8"))
SCHEDULE_MINUTE = int(os.environ.get("RADAR_SCHEDULE_MINUTE", "0"))
MAX_HTTP_BYTES = int(os.environ.get("RADAR_MAX_HTTP_BYTES", str(2_500_000)))
HTTP_TIMEOUT = float(os.environ.get("RADAR_HTTP_TIMEOUT", "18"))
BACKFILL_DAYS = int(os.environ.get("RADAR_BACKFILL_DAYS", "120"))
DAILY_WINDOW_DAYS = int(os.environ.get("RADAR_DAILY_WINDOW_DAYS", "21"))
USER_AGENT = os.environ.get(
    "RADAR_USER_AGENT",
    "Mozilla/5.0 (compatible; StorageResearchRadar/2.0; +research-intelligence)",
)


def _load_shanghai_tz() -> dt.tzinfo:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Asia/Shanghai")
    except Exception:
        # Asia/Shanghai has no DST and is fixed UTC+8 year-round.
        return dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")


TZ = _load_shanghai_tz()


def utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def shanghai_now() -> dt.datetime:
    return dt.datetime.now(TZ)


# Axis B: Information kinds (orthogonal to tech taxonomy)
KINDS = [
    {"id": "研究论文", "name": "科研进展", "short": "科研"},
    {"id": "市场报告", "name": "市场报告", "short": "报告"},
    {"id": "政策文件", "name": "政策文件", "short": "政策"},
    {"id": "产业动态", "name": "产业动态", "short": "产业"},
]
KIND_IDS = [k["id"] for k in KINDS]
KIND_LABELS = {k["id"]: k["name"] for k in KINDS}

# Axis A: Technology taxonomy (multi-label capable)
TECH_CATEGORIES = [
    ("li-all-solid", "全固态锂电池", "锂电池", "li-battery"),
    ("li-other", "非全固态锂电池", "锂电池", "li-battery"),
    ("other-solid", "其他固态电池", "其他技术", "other"),
    ("flow", "液流电池", "其他技术", "other"),
    ("solar-storage", "光储协同", "其他技术", "other"),
    ("physical", "物理储能", "其他技术", "other"),
    ("electrochemical", "其他电化学储能", "其他技术", "other"),
    ("hydrogen", "氢储能/化学储能", "其他技术", "other"),
    ("long-duration", "长时储能与电网", "其他技术", "other"),
    ("general", "综合储能/跨技术", "其他技术", "other"),
]
TECH_IDS = [t[0] for t in TECH_CATEGORIES]
TECH_NAMES = {t[0]: t[1] for t in TECH_CATEGORIES}

POLICY_STATUS_LABELS = {
    "draft": "草案",
    "consultation": "征求意见稿",
    "published": "正式发布",
    "effective": "已生效",
    "repealed": "已废止",
    "interpretation": "政策解读",
    "unknown": "状态待核实",
}

PROJECT_STAGE_LABELS = {
    "planned": "规划/拟建",
    "bidding": "招标/中标",
    "signed": "签约",
    "under_construction": "在建/开工",
    "commissioned": "并网/投运",
    "unknown": "阶段未注明",
}

REGIONS = [
    {"id": "CN", "name": "中国"},
    {"id": "US", "name": "美国"},
    {"id": "EU", "name": "欧洲"},
    {"id": "UK", "name": "英国"},
    {"id": "AU", "name": "澳洲"},
    {"id": "IN", "name": "印度"},
    {"id": "INTL", "name": "国际"},
]
REGION_LABELS = {r["id"]: r["name"] for r in REGIONS}

EVENT_TYPE_LABELS = {
    "consultation": "征求意见",
    "standard": "技术标准",
    "policy_rule": "政策法规",
    "safety_incident": "安全警示",
    "bidding_price": "招中标/报价",
    "order_contract": "大单/签约",
    "capital_earnings": "资本/财报/扩产",
    "project_milestone": "项目进展",
    "tech_breakthrough": "顶刊/技术突破",
    "market_report": "权威报告",
    "industry_update": "行业动态",
}

IMPORTANCE_LABELS = {
    "P0": "核心重磅",
    "P1": "重要动态",
    "P2": "常规追踪",
}

