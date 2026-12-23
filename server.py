#!/usr/bin/env python3
"""Energy Storage Research Radar v2.0 entrypoint (server + CLI operations)."""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from radar.app import run_server
from radar.exporter import export_static_site
from radar.pipeline import run_refresh
from radar.storage import backup_db, checkpoint_db, get_status, setup


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="储能研究雷达 v2.0")
    parser.add_argument("--backfill", action="store_true", help="执行一次真实历史回填采集并退出")
    parser.add_argument("--refresh", action="store_true", help="执行一次增量采集并退出")
    parser.add_argument("--sources", default="", help="仅采集指定 source_id（逗号分隔）")
    parser.add_argument("--backup", action="store_true", help="执行 SQLite 在线备份并退出")
    parser.add_argument("--checkpoint", action="store_true", help="合并 SQLite WAL 日志到主库文件并退出")
    parser.add_argument("--export-static", default="", metavar="DIR", help="导出静态快照站点（用于 GitHub Pages）到指定目录并退出")
    parser.add_argument("--status", action="store_true", help="输出当前库与来源状态 JSON 并退出")
    args = parser.parse_args()

    setup()
    if args.backup:
        path = backup_db()
        print(json.dumps({"ok": True, "backup": str(path)}, ensure_ascii=False))
        return
    if args.checkpoint:
        checkpoint_db()
        print(json.dumps({"ok": True, "checkpoint": "done"}, ensure_ascii=False))
        return
    if args.export_static:
        res = export_static_site(Path(args.export_static))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.status:
        print(json.dumps(get_status(), ensure_ascii=False, indent=2))
        return
    if args.backfill or args.refresh:
        src_ids = [s.strip() for s in args.sources.split(",") if s.strip()] or None
        batch = "backfill" if args.backfill else "daily"
        res = run_refresh(source_ids=src_ids, batch=batch, trigger_type="cli")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    run_server()


if __name__ == "__main__":
    main()
