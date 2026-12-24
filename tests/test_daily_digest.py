"""Tests for daily additions digest aggregation and Asia/Shanghai date filtering."""
from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from radar import config
from radar.digest import build_daily_digest, shanghai_day_utc_bounds, to_shanghai_date
from radar.storage import connect, query_items, setup, upsert_item


class DailyDigestTests(unittest.TestCase):
    def test_shanghai_date_boundary_and_digest_grouping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "radar.sqlite3"
            setup(db)
            upsert_item(
                {
                    "title": "全固态硫化物电解质界面研究",
                    "url": "https://example.org/p1",
                    "source": "Crossref",
                    "kind": "研究论文",
                    "published_at": "2026-12-23",
                    "date_quality": "verified",
                },
                db_path=db,
            )
            upsert_item(
                {
                    "title": "国家能源局新型储能通知",
                    "url": "https://www.nea.gov.cn/p2",
                    "source": "国家能源局",
                    "kind": "政策文件",
                    "published_at": "2026-12-22",
                    "date_quality": "verified",
                },
                db_path=db,
            )
            # Force exact UTC timestamps crossing Shanghai midnight (2026-12-23 16:00 UTC == 2026-12-24 00:00 CST)
            with connect(db) as cn:
                cn.execute("UPDATE items SET fetched_at='2026-12-23T16:30:00+00:00' WHERE url='https://example.org/p1'")
                cn.execute("UPDATE items SET fetched_at='2026-12-23T15:59:59+00:00' WHERE url='https://www.nea.gov.cn/p2'")
                cn.execute(
                    "INSERT INTO refresh_log(run_id, started_at, ended_at, trigger_type, attempted, succeeded, failed, inserted_total) "
                    "VALUES('r1', '2026-12-23T16:28:00+00:00', '2026-12-23T16:30:05+00:00', 'schedule', 24, 24, 0, 1)"
                )

            self.assertEqual(to_shanghai_date("2026-12-23T16:30:00+00:00"), "2026-12-24")
            self.assertEqual(to_shanghai_date("2026-12-23T15:59:59+00:00"), "2026-12-23")
            start_utc, end_utc = shanghai_day_utc_bounds("2026-12-24")
            self.assertEqual(start_utc, "2026-12-23T16:00:00+00:00")
            self.assertEqual(end_utc, "2026-12-24T16:00:00+00:00")

            now_sh = dt.datetime(2026, 12, 24, 9, 0, 0, tzinfo=config.TZ)
            digest = build_daily_digest(db_path=db, now=now_sh)
            self.assertEqual(digest["today_date"], "2026-12-24")
            self.assertEqual(digest["today_count"], 1)
            self.assertEqual(digest["yesterday_count"], 1)
            self.assertEqual(digest["latest_date"], "2026-12-24")
            self.assertEqual(digest["selected_date"], "2026-12-24")
            self.assertEqual(len(digest["days"]), 2)
            self.assertEqual(digest["days"][0]["label"], "今天")
            self.assertEqual(digest["days"][0]["by_kind"]["研究论文"], 1)
            self.assertEqual(digest["days"][0]["last_run"]["succeeded"], 24)
            self.assertEqual(digest["days"][1]["label"], "昨天")
            self.assertEqual(digest["days"][1]["by_kind"]["政策文件"], 1)
            self.assertEqual(len(digest["items"]), 1)
            self.assertEqual(digest["items"][0]["url"], "https://example.org/p1")

            # Verify query_items supports fetched_date filtering cleanly
            q_today = query_items({"fetched_date": ["2026-12-24"]}, db_path=db)
            self.assertEqual(q_today["total"], 1)
            self.assertEqual(q_today["items"][0]["kind"], "研究论文")
            q_yest = query_items({"fetched_date": ["2026-12-23"]}, db_path=db)
            self.assertEqual(q_yest["total"], 1)
            self.assertEqual(q_yest["items"][0]["kind"], "政策文件")


if __name__ == "__main__":
    unittest.main()
