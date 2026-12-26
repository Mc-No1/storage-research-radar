#!/usr/bin/env python3
"""Energy Storage Research Radar v2.0 entrypoint (server + CLI operations)."""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from radar.app import run_server
from radar.decision_triage import DEFAULT_THRESHOLD, backtest_manual_verifications, triage_pending_items
from radar.exporter import export_static_site
from radar.notifier import build_executive_brief, send_webhook_notification
from radar.pipeline import run_refresh
from radar.storage import backup_db, checkpoint_db, get_status, reclassify_all_items, setup
from radar.translate import translate_missing_summaries


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="储能研究雷达 v3.4")
    parser.add_argument("--backfill", action="store_true", help="执行一次真实历史回填采集并退出")
    parser.add_argument("--refresh", action="store_true", help="执行一次增量采集并退出")
    parser.add_argument("--sources", default="", help="仅采集指定 source_id（逗号分隔）")
    parser.add_argument("--translate", action="store_true", help="为缺失中文摘要的英文条目执行免费翻译并退出")
    parser.add_argument("--translate-limit", type=int, default=int(os.getenv("RADAR_TRANSLATE_LIMIT", "80")), help="单次翻译最大条数")
    parser.add_argument("--translate-date", default="", help="仅翻译指定收录日期（YYYY-MM-DD，北京时间）")
    parser.add_argument("--triage-decisions", action="store_true", help="可选：用 Gemini Decision 2 复核待定条目（未设 Key 自动跳过，默认 dry-run）")
    parser.add_argument("--apply-decisions", action="store_true", help="与 --triage-decisions 配合使用：将超过阈值的结果写库并记录审计日志")
    parser.add_argument("--decision-backtest", action="store_true", help="可选：用历史 manual_verification 样本回测 Gemini Decision 2 阈值")
    parser.add_argument("--decision-threshold", type=float, default=float(os.getenv("RADAR_DECISION_THRESHOLD", str(DEFAULT_THRESHOLD))), help="Decision 2 保守判定阈值（默认 0.92）")
    parser.add_argument("--decision-limit", type=int, default=int(os.getenv("RADAR_DECISION_LIMIT", "20")), help="单次 Decision 2 最大复核条数")
    parser.add_argument("--reclassify", action="store_true", help="按最新规则重算全库技术标签、地区、实体、报价、重要度并清理噪声")
    parser.add_argument("--keep-noise", action="store_true", help="与 --reclassify 配合使用：仅重算字段，不删除噪声条目")
    parser.add_argument("--brief", action="store_true", help="输出指定日期（默认最新日）的高管情报简报 Markdown 并退出")
    parser.add_argument("--brief-date", default="", help="指定简报或推送日期（YYYY-MM-DD，北京时间）")
    parser.add_argument("--notify", action="store_true", help="若配置了免费 Webhook/Telegram 环境变量，则推送当日情报简报并退出")
    parser.add_argument("--backup", action="store_true", help="执行 SQLite 在线备份并退出")
    parser.add_argument("--checkpoint", action="store_true", help="合并 SQLite WAL 日志到主库文件并退出")
    parser.add_argument("--export-static", default="", metavar="DIR", help="导出静态快照站点（含 RSS feed.xml 与 brief.json）到指定目录并退出")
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
    if args.reclassify:
        res = reclassify_all_items(prune_noise=not args.keep_noise)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.translate:
        res = translate_missing_summaries(
            limit=args.translate_limit,
            fetched_date=args.translate_date.strip() or None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.triage_decisions:
        res = triage_pending_items(
            threshold=args.decision_threshold,
            limit=args.decision_limit,
            apply=args.apply_decisions,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.decision_backtest:
        res = backtest_manual_verifications(threshold=args.decision_threshold)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.brief:
        brief = build_executive_brief(date=args.brief_date.strip() or None)
        print(brief["markdown"])
        return
    if args.notify:
        res = send_webhook_notification(date=args.brief_date.strip() or None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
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
