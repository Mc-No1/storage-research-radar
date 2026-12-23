"""Persistent single-entry scheduler (daily Asia/Shanghai 08:00 + bounded retry)."""
from __future__ import annotations

import json
import logging
import time

from radar import config
from radar.pipeline import run_refresh
from radar.storage import get_scheduler_state, set_scheduler_state

LOG = logging.getLogger("storage_radar.scheduler")


def should_run_daily(now=None) -> bool:
    """Return True if today's scheduled Beijing 08:00 window has arrived and not yet completed."""
    now = now or config.shanghai_now()
    if (now.hour, now.minute) < (config.SCHEDULE_HOUR, config.SCHEDULE_MINUTE):
        return False
    today_key = now.date().isoformat()
    last_done = get_scheduler_state("last_daily_date")
    return last_done != today_key


def scheduler_tick(now=None) -> dict | None:
    """Run one persisted scheduler decision (safe to call in tests or daemon loop)."""
    now = now or config.shanghai_now()
    today_key = now.date().isoformat()
    if should_run_daily(now):
        LOG.info("Scheduler triggering daily run for %s", today_key)
        res = run_refresh(batch="daily", trigger_type="schedule")
        if not res.get("busy"):
            set_scheduler_state("last_daily_date", today_key)
            failed_ids = [r["source_id"] for r in res.get("results", []) if not r.get("ok") and r.get("status_code") != "access_denied"]
            set_scheduler_state("retry_pending_ids", json.dumps(failed_ids))
            set_scheduler_state("retry_count", "0")
        return res

    # Retry transient failed sources up to 2 times later the same day
    pending_raw = get_scheduler_state("retry_pending_ids") or "[]"
    try:
        pending = json.loads(pending_raw)
    except Exception:
        pending = []
    retry_count = int(get_scheduler_state("retry_count") or "0")
    last_retry_ts = float(get_scheduler_state("last_retry_epoch") or "0")
    if pending and retry_count < 2 and (time.time() - last_retry_ts) >= 1800:
        LOG.info("Scheduler retrying %d failed sources (attempt %d)", len(pending), retry_count + 1)
        res = run_refresh(source_ids=pending, batch="daily", trigger_type="retry")
        if not res.get("busy"):
            still_failed = [r["source_id"] for r in res.get("results", []) if not r.get("ok") and r.get("status_code") != "access_denied"]
            set_scheduler_state("retry_pending_ids", json.dumps(still_failed))
            set_scheduler_state("retry_count", str(retry_count + 1))
            set_scheduler_state("last_retry_epoch", str(time.time()))
        return res
    return None


def scheduler_loop(poll_seconds: float = 45.0) -> None:
    LOG.info("Scheduler active: daily %02d:%02d Asia/Shanghai", config.SCHEDULE_HOUR, config.SCHEDULE_MINUTE)
    while True:
        try:
            scheduler_tick()
        except Exception:
            LOG.exception("Scheduler tick error")
        time.sleep(poll_seconds)
