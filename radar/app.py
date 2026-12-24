"""HTTP server & REST API with security headers, admin auth, and rate limiting."""
from __future__ import annotations

import hmac
import json
import logging
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from radar import VERSION, config
from radar.digest import build_daily_digest
from radar.exporter import build_rss_feed_xml
from radar.notifier import build_executive_brief
from radar.pipeline import REFRESH_LOCK, get_all_connectors, run_refresh
from radar.scheduler import scheduler_loop
from radar.storage import backup_db, build_categories_payload, export_all_items, get_status, query_items, setup

LOG = logging.getLogger("storage_radar.app")
WEB_DIR = config.ROOT / "web"
_JS_MODULE_RE = re.compile(r"^/js/([a-z0-9_-]+\.js)$")
_LAST_ADMIN_CALL: dict[str, float] = {}


def _check_rate_limit(ip: str, min_interval: float = 2.0) -> bool:
    now = time.monotonic()
    last = _LAST_ADMIN_CALL.get(ip, 0.0)
    if now - last < min_interval:
        return False
    _LAST_ADMIN_CALL[ip] = now
    return True


def _build_categories_payload() -> dict[str, Any]:
    return build_categories_payload()


class RadarHandler(BaseHTTPRequestHandler):
    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )

    def _send_json(self, status_code: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _require_admin(self) -> bool:
        token = config.ADMIN_TOKEN
        if not token:
            self._send_json(403, {"error": "RADAR_ADMIN_TOKEN not configured"})
            return False
        provided = self.headers.get("X-Admin-Token", "")
        if not hmac.compare_digest(provided, token):
            self._send_json(403, {"error": "unauthorized"})
            return False
        if not _check_rate_limit(self.client_address[0]):
            self._send_json(429, {"error": "rate_limited"})
            return False
        return True

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path == "/api/health":
                return self._send_json(200, {"ok": True, "version": VERSION, "refresh_running": REFRESH_LOCK.locked()})
            if parsed.path == "/api/items":
                return self._send_json(200, query_items(qs))
            if parsed.path == "/api/daily":
                date_val = (qs.get("date") or [""])[0].strip() or None
                days_val = int((qs.get("days") or ["30"])[0])
                inc_items = (qs.get("include_items") or ["1"])[0] != "0"
                return self._send_json(200, build_daily_digest(days_limit=days_val, date=date_val, include_items=inc_items))
            if parsed.path == "/api/brief":
                date_val = (qs.get("date") or [""])[0].strip() or None
                return self._send_json(200, build_executive_brief(date=date_val))
            if parsed.path == "/feed.xml":
                xml_bytes = build_rss_feed_xml(export_all_items()).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._security_headers()
                self.send_header("Content-Length", str(len(xml_bytes)))
                self.end_headers()
                self.wfile.write(xml_bytes)
                return
            if parsed.path == "/api/categories":
                return self._send_json(200, _build_categories_payload())
            if parsed.path == "/api/status":
                return self._send_json(200, get_status(refresh_running=REFRESH_LOCK.locked()))
            if parsed.path == "/api/sources":
                st = get_status(refresh_running=REFRESH_LOCK.locked())
                registry = [
                    {
                        "source_id": s.source_id,
                        "name": s.name,
                        "kind": s.kind,
                        "url": s.url,
                        "language": s.language,
                        "region": s.region,
                        "method": s.method,
                        "credibility_tier": s.credibility_tier,
                    }
                    for s in get_all_connectors()
                ]
                return self._send_json(200, {"registry": registry, "runs": st["sources"]})

            js_match = _JS_MODULE_RE.match(parsed.path)
            if js_match:
                fpath = (WEB_DIR / "js" / js_match.group(1)).resolve()
                js_root = (WEB_DIR / "js").resolve()
                if not fpath.is_relative_to(js_root) or not fpath.is_file():
                    return self._send_json(404, {"error": "not_found"})
                data = fpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self._security_headers()
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            static_map = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/index.html": ("index.html", "text/html; charset=utf-8"),
                "/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
                "/style.css": ("style.css", "text/css; charset=utf-8"),
            }
            if parsed.path not in static_map:
                return self._send_json(404, {"error": "not_found"})
            fname, ctype = static_map[parsed.path]
            fpath = WEB_DIR / fname
            data = fpath.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self._security_headers()
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ValueError, OverflowError):
            self._send_json(400, {"error": "invalid_arguments"})
        except Exception:
            LOG.exception("GET %s failed", parsed.path)
            self._send_json(500, {"error": "internal_server_error"})

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path not in ("/api/refresh", "/api/backup"):
            return self._send_json(404, {"error": "not_found"})
        if not self._require_admin():
            return
        if path == "/api/backup":
            bpath = backup_db()
            return self._send_json(200, {"ok": True, "backup": str(bpath.name)})
        if REFRESH_LOCK.locked():
            return self._send_json(409, {"error": "refresh_running"})
        length = min(int(self.headers.get("Content-Length") or "0"), 16_384)
        body: dict[str, Any] = {}
        if length > 0:
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                return self._send_json(400, {"error": "invalid_json"})
        batch = body.get("batch") if body.get("batch") in ("backfill", "daily") else "daily"
        src_ids = body.get("sources") if isinstance(body.get("sources"), list) else None
        threading.Thread(target=run_refresh, kwargs={"source_ids": src_ids, "batch": batch, "trigger_type": "api"}, daemon=True).start()
        return self._send_json(202, {"status": "started", "batch": batch})

    def log_message(self, fmt: str, *args: Any) -> None:
        LOG.info("%s %s", self.address_string(), fmt % args)


def run_server() -> None:
    setup()
    if not config.DISABLE_SCHEDULE:
        threading.Thread(target=scheduler_loop, daemon=True).start()
    srv = ThreadingHTTPServer((config.HOST, config.PORT), RadarHandler)
    LOG.info("Storage Research Radar v%s listening on %s:%d", VERSION, config.HOST, config.PORT)
    srv.serve_forever()
