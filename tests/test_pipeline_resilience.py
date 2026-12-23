import datetime as dt
import tempfile
import unittest
from pathlib import Path

from radar import config, pipeline, scheduler, storage
from radar.connectors.base import ConnectorSpec
from radar.http_client import FetchError


class PipelineAndSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = config.DB_PATH
        config.DB_PATH = Path(self.tmp.name) / "radar.sqlite3"
        storage.setup()

    def tearDown(self):
        config.DB_PATH = self.orig_db
        self.tmp.cleanup()

    def test_fault_isolation_and_history_protection(self):
        # Seed existing policy item before failures occur
        storage.upsert_item({
            "title": "历史政策文件必须保留",
            "url": "https://www.gov.cn/zhengce/history-keep",
            "source": "中国政府网",
            "kind": "政策文件",
            "published_at": "2026-11-01",
            "date_quality": "verified",
        })

        def fail_403(w, b):
            raise FetchError("access_denied", "HTTP 403 Forbidden", status=403)

        def fail_timeout(w, b):
            raise FetchError("timeout", "Request timed out")

        def empty_html(w, b):
            return [], 0

        def good_source(w, b):
            return [{
                "title": "200MW/800MWh独立储能电站投运",
                "url": "https://example.org/new-project",
                "source": "测试正常源",
                "kind": "产业动态",
                "published_at": "2026-12-20",
                "date_quality": "verified",
            }], 5

        specs = [
            ConnectorSpec("s_403", "模拟403源", "市场报告", "https://example.org/403", "en", "INTL", "HTML", "S0", fail_403),
            ConnectorSpec("s_to", "模拟超时源", "政策文件", "https://example.org/to", "zh", "CN", "HTML", "S0", fail_timeout),
            ConnectorSpec("s_empty", "模拟空HTML源", "政策文件", "https://example.org/empty", "zh", "CN", "HTML", "S0", empty_html),
            ConnectorSpec("s_ok", "模拟正常源", "产业动态", "https://example.org/ok", "zh", "CN", "HTML", "S1", good_source),
        ]
        res = pipeline.run_refresh(connectors=specs, batch="daily", trigger_type="test")
        self.assertFalse(res["busy"])
        self.assertEqual(res["attempted"], 4)
        self.assertEqual(res["succeeded"], 1)
        self.assertEqual(res["failed"], 3)

        by_id = {r["source_id"]: r for r in res["results"]}
        self.assertEqual(by_id["s_403"]["status_code"], "access_denied")
        self.assertEqual(by_id["s_to"]["status_code"], "timeout")
        # HTTP 200 + 0 parsed MUST be flagged parse_failed, never success
        self.assertFalse(by_id["s_empty"]["ok"])
        self.assertEqual(by_id["s_empty"]["status_code"], "parse_failed")
        self.assertEqual(by_id["s_ok"]["status_code"], "success_with_new_items")

        # Historical policy still intact
        self.assertEqual(storage.query_items({"kind": ["政策文件"]})["total"], 1)
        self.assertEqual(storage.query_items({"kind": ["产业动态"]})["total"], 1)

    def test_idempotent_refresh_and_scheduler_persistence(self):
        before = dt.datetime(2026, 12, 23, 7, 55, tzinfo=config.TZ)
        after = dt.datetime(2026, 12, 23, 8, 5, tzinfo=config.TZ)
        self.assertFalse(scheduler.should_run_daily(before))
        self.assertTrue(scheduler.should_run_daily(after))

        # Mark today's daily run completed -> survives restarts because persisted in SQLite
        storage.set_scheduler_state("last_daily_date", "2026-12-23")
        self.assertFalse(scheduler.should_run_daily(after))
        next_day = dt.datetime(2026, 12, 24, 8, 1, tzinfo=config.TZ)
        self.assertTrue(scheduler.should_run_daily(next_day))

    def test_concurrent_refresh_lock(self):
        acquired = pipeline.REFRESH_LOCK.acquire(blocking=False)
        self.assertTrue(acquired)
        try:
            res = pipeline.run_refresh(connectors=[], batch="daily")
            self.assertTrue(res["busy"])
        finally:
            pipeline.REFRESH_LOCK.release()

    def test_prune_stale_source_runs_preserves_items(self):
        storage.upsert_item({
            "title": "旧连接器采集的历史论文必须保留",
            "url": "https://doi.org/10.1038/s41560-026-00001-0",
            "source": "Nature Energy",
            "kind": "研究论文",
            "published_at": "2026-12-01",
            "date_quality": "verified",
        })
        storage.record_source_run("Retired RSS Source", source_id="retired_rss", kind="研究论文", ok=False, status_code="access_denied", error="403")
        storage.record_source_run("Active API Source", source_id="active_api", kind="研究论文", ok=True, status_code="success_with_new_items", inserted=1)
        removed = storage.prune_stale_source_runs(["Active API Source"])
        self.assertEqual(removed, 1)
        st = storage.get_status()
        self.assertEqual([s["name"] for s in st["sources"]], ["Active API Source"])
        self.assertEqual(st["total"], 1)


if __name__ == "__main__":
    unittest.main()
