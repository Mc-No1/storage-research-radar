import sqlite3
import tempfile
import unittest
from pathlib import Path

from radar import config, storage


class StorageAndMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = config.DB_PATH
        self.orig_bkp = config.BACKUP_DIR
        config.DB_PATH = Path(self.tmp.name) / "radar.sqlite3"
        config.BACKUP_DIR = Path(self.tmp.name) / "backups"
        storage.setup()

    def tearDown(self):
        config.DB_PATH = self.orig_db
        config.BACKUP_DIR = self.orig_bkp
        self.tmp.cleanup()

    def test_layered_dedupe_doi_url_doc_number(self):
        r1 = {
            "title": "All-solid-state lithium battery review",
            "url": "https://doi.org/10.1000/ABC123?utm_source=x",
            "doi": "10.1000/ABC123",
            "source": "Crossref",
            "kind": "研究论文",
            "published_at": "2026-10-01",
            "date_quality": "verified",
        }
        r2 = {
            "title": "All-solid-state lithium battery review",
            "url": "https://api.openalex.org/W999999",
            "doi": "https://doi.org/10.1000/abc123",
            "source": "OpenAlex",
            "kind": "研究论文",
            "summary": "A much longer and verified abstract describing solid-state lithium battery progress in detail.",
        }
        self.assertEqual(storage.upsert_item(r1), "inserted")
        self.assertEqual(storage.upsert_item(r2), "updated")
        data = storage.query_items({})
        self.assertEqual(data["total"], 1)
        self.assertEqual(len(data["items"][0]["sources"]), 2)

        # Policy doc number dedupe across official + repost URLs
        p1 = {
            "title": "关于印发《虚拟电厂参与电力市场交易工作指引》的通知(发改办能源〔2026〕814号)",
            "url": "https://www.ndrc.gov.cn/xxgk/zcfb/tz/202612/t20261201_1409184.html",
            "source": "国家发改委",
            "kind": "政策文件",
            "published_at": "2026-12-01",
            "date_quality": "verified",
        }
        p2 = {
            "title": "转发：虚拟电厂参与电力市场交易工作指引(发改办能源〔2026〕814号)",
            "url": "https://example.org/repost/814",
            "source": "转载媒体",
            "kind": "政策文件",
        }
        self.assertEqual(storage.upsert_item(p1), "inserted")
        self.assertEqual(storage.upsert_item(p2), "deduped")
        pol = storage.query_items({"kind": ["政策文件"]})
        self.assertEqual(pol["total"], 1)
        self.assertEqual(len(pol["items"][0]["sources"]), 2)

    def test_cross_column_policy_dedupe_and_date_precision_upgrade(self):
        # Same policy across NDRC columns & NEA within 20 days merges into 1
        self.assertEqual(storage.upsert_item({
            "title": "关于印发《“十五五”新型储能实施方案》的通知(发改能源〔2026〕1565号)",
            "url": "https://www.ndrc.gov.cn/xxgk/zcfb/tz/202611/t20261113_1408810.html",
            "source": "国家发改委 · 通知",
            "kind": "政策文件",
            "published_at": "2026-11-13",
            "published_precision": "day",
            "date_quality": "verified",
        }), "inserted")
        self.assertEqual(storage.upsert_item({
            "title": "关于印发《“十五五”新型储能实施方案》的通知",
            "url": "https://www.nea.gov.cn/20261113/bb7e8be257fb43048ca17184be6cb27f/c.html",
            "source": "国家能源局 · 政策文件",
            "kind": "政策文件",
            "published_at": "2026-10-29",
            "published_precision": "day",
            "date_quality": "verified",
        }), "deduped")
        self.assertEqual(storage.query_items({"kind": ["政策文件"]})["total"], 1)

        # Month-precision item upgraded to exact day precision on refresh
        self.assertEqual(storage.upsert_item({
            "title": "Fluence to retrofit 408MWh BESS",
            "url": "https://www.energy-storage.news/fluence-408mwh/",
            "source": "Energy-Storage.news",
            "kind": "产业动态",
            "published_at": "2026-12",
            "published_precision": "month",
            "date_quality": "verified",
        }), "inserted")
        self.assertEqual(storage.upsert_item({
            "title": "Fluence to retrofit 408MWh BESS",
            "url": "https://www.energy-storage.news/fluence-408mwh/",
            "source": "Energy-Storage.news",
            "kind": "产业动态",
            "published_at": "2026-12-22",
            "published_precision": "day",
            "date_quality": "verified",
            "date_evidence": "Energy-Storage.news:rss-pubDate",
        }), "updated")
        row = storage.query_items({"kind": ["产业动态"]})["items"][0]
        self.assertEqual(row["published_at"], "2026-12-22")
        self.assertEqual(row["published_precision"], "day")

        # Noise rejected & http NEA upgraded to https
        self.assertEqual(storage.upsert_item({
            "title": "国务院办公厅关于加快推进快递包装绿色转型意见的通知",
            "url": "https://www.gov.cn/noise-packaging",
            "source": "中国政府网",
            "kind": "政策文件",
        }), "rejected")
        self.assertEqual(storage.normalize_url("http://www.nea.gov.cn/20260923/abc/c.html"), "https://www.nea.gov.cn/20260923/abc/c.html")

    def test_orthogonal_filter_does_not_wipe_policy(self):
        storage.upsert_item({
            "title": "All-solid-state lithium battery cathode",
            "url": "https://doi.org/10.1111/asslb1",
            "source": "Crossref",
            "kind": "研究论文",
            "published_at": "2026-11-10",
            "date_quality": "verified",
        })
        storage.upsert_item({
            "title": "关于加快新型储能发展的指导意见（跨技术政策）",
            "url": "https://www.gov.cn/zhengce/test-policy-1",
            "source": "中国政府网",
            "kind": "政策文件",
            "published_at": "2026-11-15",
            "date_quality": "verified",
        })
        # Combined filter narrows properly
        narrowed = storage.query_items({"kind": ["政策文件"], "tech": ["li-all-solid"]})
        self.assertEqual(narrowed["total"], 0)
        self.assertEqual(narrowed["kind_total"], 1)
        # Clearing tech filter returns all policies regardless of prior lithium selection
        all_policies = storage.query_items({"kind": ["政策文件"]})
        self.assertEqual(all_policies["total"], 1)

    def test_like_escape_and_date_ordering(self):
        storage.upsert_item({"title": "100% solid_state test policy", "url": "https://example.org/a", "source": "s", "kind": "政策文件", "published_at": None})
        storage.upsert_item({"title": "100X solidYstate other policy", "url": "https://example.org/b", "source": "s", "kind": "政策文件", "published_at": "2026-12-01", "date_quality": "verified"})
        res = storage.query_items({"q": ["100%"]})
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["items"][0]["url"], "https://example.org/a")
        ordered = storage.query_items({"kind": ["政策文件"], "sort": ["published"]})
        self.assertEqual(ordered["items"][0]["url"], "https://example.org/b")
        self.assertEqual(ordered["items"][1]["date_quality"], "unverified")

    def test_legacy_v1_migration_and_backup_restore(self):
        legacy_db = Path(self.tmp.name) / "legacy.sqlite3"
        cn = sqlite3.connect(str(legacy_db))
        cn.executescript("""
            CREATE TABLE items (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
                published_at TEXT, fetched_at TEXT NOT NULL, doi TEXT, summary TEXT,
                date_quality TEXT NOT NULL DEFAULT 'unverified'
            );
            INSERT INTO items VALUES (
                '00000000-0000-0000-0000-000000000001',
                '全固态锂电池旧库历史记录', 'https://example.org/legacy1',
                '旧来源', '研究论文', 'li-all-solid', '2026-10-01',
                '2026-10-02T00:00:00+00:00', NULL, NULL, 'verified'
            );
            CREATE TABLE source_runs (name TEXT PRIMARY KEY, ok INTEGER NOT NULL, count INTEGER NOT NULL, error TEXT, checked_at TEXT NOT NULL);
            CREATE TABLE refresh_log (run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT, attempted INTEGER DEFAULT 0, succeeded INTEGER DEFAULT 0);
        """)
        cn.close()

        storage.setup(legacy_db)
        data = storage.query_items({}, db_path=legacy_db)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["tech_tags"], ["li-all-solid"])

        bkp = storage.backup_db(db_path=legacy_db)
        self.assertTrue(bkp.exists())
        # Simulate accidental wipe and rollback from backup
        cn2 = sqlite3.connect(str(legacy_db))
        try:
            cn2.execute("DELETE FROM items")
            cn2.commit()
        finally:
            cn2.close()
        self.assertEqual(storage.query_items({}, db_path=legacy_db)["total"], 0)
        storage.restore_db(bkp, db_path=legacy_db)
        self.assertEqual(storage.query_items({}, db_path=legacy_db)["total"], 1)


if __name__ == "__main__":
    unittest.main()
