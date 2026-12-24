"""Ingestion pipeline with per-source isolation, error taxonomy, and non-destructive writes."""
from __future__ import annotations

import logging
import threading
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from radar import config
from radar.connectors.base import ConnectorSpec
from radar.connectors.industry import get_industry_connectors
from radar.connectors.policy import get_policy_connectors
from radar.connectors.reports import get_report_connectors
from radar.connectors.research import get_research_connectors
from radar.http_client import FetchError
from radar.storage import connect, prune_stale_source_runs, record_source_run, upsert_item

LOG = logging.getLogger("storage_radar.pipeline")
REFRESH_LOCK = threading.Lock()
DB_WRITE_LOCK = threading.Lock()
_HOST_GUARD_LOCK = threading.Lock()
_HOST_LOCKS: dict[str, threading.Lock] = {}
_TRANSIENT_CODES = frozenset({"timeout", "rate_limited", "http_error", "network_error"})


def get_all_connectors() -> list[ConnectorSpec]:
    return [
        *get_research_connectors(),
        *get_policy_connectors(),
        *get_report_connectors(),
        *get_industry_connectors(),
    ]


def _host_lock_for(url: str) -> threading.Lock:
    host = (urllib.parse.urlsplit((url or "").strip()).hostname or "_default").lower()
    with _HOST_GUARD_LOCK:
        lock = _HOST_LOCKS.get(host)
        if lock is None:
            lock = threading.Lock()
            _HOST_LOCKS[host] = lock
        return lock


def _classify_exception(exc: Exception) -> str:
    if isinstance(exc, FetchError):
        if exc.code in ("access_denied", "rate_limited", "timeout"):
            return exc.code
        return "parse_failed" if exc.code == "response_too_large" else exc.code
    if isinstance(exc, (ET.ParseError, ValueError, KeyError)):
        return "parse_failed"
    return "parse_failed"


def run_connector(spec: ConnectorSpec, *, window_days: int, batch: str = "daily") -> dict[str, Any]:
    t0 = time.monotonic()
    host_lock = _host_lock_for(spec.url)
    try:
        with host_lock:
            records, candidates = spec.fetch_fn(window_days, batch)
            time.sleep(0.15)
        inserted = updated = deduped = rejected = 0
        with DB_WRITE_LOCK:
            for rec in records:
                res = upsert_item(rec)
                if res == "inserted":
                    inserted += 1
                elif res == "updated":
                    updated += 1
                elif res == "deduped":
                    deduped += 1
                else:
                    rejected += 1
        duration_ms = int((time.monotonic() - t0) * 1000)
        # HTTP 200 with 0 parsed candidates indicates possible HTML layout breakage
        if candidates == 0:
            status_code = "parse_failed"
            ok = False
            err_msg = "HTTP 200 但解析候选数为 0；可能存在页面结构变更或空响应"
        elif inserted > 0 or updated > 0:
            status_code = "success_with_new_items"
            ok = True
            err_msg = None
        else:
            status_code = "success_zero_new"
            ok = True
            err_msg = None
        with DB_WRITE_LOCK:
            record_source_run(
                spec.name,
                source_id=spec.source_id,
                kind=spec.kind,
                ok=ok,
                status_code=status_code,
                candidates=candidates,
                inserted=inserted,
                updated=updated,
                deduped=deduped,
                rejected=rejected,
                duration_ms=duration_ms,
                error=err_msg,
            )
        LOG.info("%s %s | cand=%d ins=%d upd=%d dup=%d rej=%d (%dms)", status_code, spec.source_id, candidates, inserted, updated, deduped, rejected, duration_ms)
        return {
            "source_id": spec.source_id,
            "name": spec.name,
            "kind": spec.kind,
            "ok": ok,
            "status_code": status_code,
            "candidates": candidates,
            "inserted": inserted,
            "updated": updated,
            "deduped": deduped,
            "rejected": rejected,
            "duration_ms": duration_ms,
            "error": err_msg,
        }
    except Exception as exc:
        duration_ms = int((time.monotonic() - t0) * 1000)
        code = _classify_exception(exc)
        err_msg = str(exc)[:280]
        with DB_WRITE_LOCK:
            record_source_run(
                spec.name,
                source_id=spec.source_id,
                kind=spec.kind,
                ok=False,
                status_code=code,
                duration_ms=duration_ms,
                error=err_msg,
            )
        LOG.warning("FAIL %s [%s]: %s (%dms)", spec.source_id, code, err_msg, duration_ms)
        return {
            "source_id": spec.source_id,
            "name": spec.name,
            "kind": spec.kind,
            "ok": False,
            "status_code": code,
            "candidates": 0,
            "inserted": 0,
            "updated": 0,
            "deduped": 0,
            "rejected": 0,
            "duration_ms": duration_ms,
            "error": err_msg,
        }


def run_refresh(
    *,
    connectors: list[ConnectorSpec] | None = None,
    source_ids: list[str] | None = None,
    batch: str = "daily",
    trigger_type: str = "manual",
    window_days: int | None = None,
    max_workers: int = 5,
    retry_transient: bool = True,
) -> dict[str, Any]:
    """Execute a locked, fault-isolated, host-throttled concurrent ingestion pass."""
    if not REFRESH_LOCK.acquire(blocking=False):
        return {"busy": True}
    run_id = str(uuid.uuid4())
    win = window_days if window_days is not None else (config.BACKFILL_DAYS if batch == "backfill" else config.DAILY_WINDOW_DAYS)
    all_specs = get_all_connectors() if connectors is None else None
    pool = connectors if connectors is not None else list(all_specs or [])
    if source_ids:
        wanted = set(source_ids)
        pool = [c for c in pool if c.source_id in wanted]
    attempted = len(pool)
    results_by_idx: dict[int, dict[str, Any]] = {}
    try:
        if all_specs is not None:
            with DB_WRITE_LOCK:
                pruned = prune_stale_source_runs([c.name for c in all_specs])
            if pruned:
                LOG.info("Pruned %d stale source_runs entries", pruned)
        with DB_WRITE_LOCK:
            with connect() as cn:
                cn.execute(
                    "INSERT INTO refresh_log(run_id, started_at, trigger_type) VALUES(?,?,?)",
                    (run_id, config.utcnow_iso(), trigger_type),
                )

        workers = max(1, min(int(max_workers or 1), len(pool) or 1))
        if workers == 1 or len(pool) <= 1:
            for idx, spec in enumerate(pool):
                results_by_idx[idx] = run_connector(spec, window_days=win, batch=batch)
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                fut_map = {ex.submit(run_connector, spec, window_days=win, batch=batch): idx for idx, spec in enumerate(pool)}
                for fut in as_completed(fut_map):
                    idx = fut_map[fut]
                    results_by_idx[idx] = fut.result()

        # One-time automatic retry for transient network/timeout/5xx/429 failures
        if retry_transient:
            retry_indices = [
                idx
                for idx, res in results_by_idx.items()
                if not res.get("ok") and res.get("status_code") in _TRANSIENT_CODES
            ]
            if retry_indices:
                LOG.info("Retrying %d transiently failed connectors after 1.5s backoff", len(retry_indices))
                time.sleep(1.5)
                for idx in retry_indices:
                    results_by_idx[idx] = run_connector(pool[idx], window_days=win, batch=batch)

        results = [results_by_idx[i] for i in range(len(pool))]
        succeeded = sum(1 for r in results if r.get("ok"))
        failed = attempted - succeeded
        inserted_total = sum(int(r.get("inserted") or 0) for r in results)

        with DB_WRITE_LOCK:
            with connect() as cn:
                cn.execute(
                    "UPDATE refresh_log SET ended_at=?, attempted=?, succeeded=?, failed=?, inserted_total=? WHERE run_id=?",
                    (config.utcnow_iso(), attempted, succeeded, failed, inserted_total, run_id),
                )
        return {
            "busy": False,
            "run_id": run_id,
            "attempted": attempted,
            "succeeded": succeeded,
            "failed": failed,
            "inserted_total": inserted_total,
            "results": results,
        }
    finally:
        REFRESH_LOCK.release()
