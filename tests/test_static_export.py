"""Tests for static snapshot export (GitHub Pages mode)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from radar.exporter import STATIC_META_TAG, export_static_site
from radar.storage import checkpoint_db, record_source_run, setup, upsert_item


class StaticExportTests(unittest.TestCase):
    def test_export_static_site_bundle_and_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "test.sqlite3"
            out = root / "pages"
            setup(db)
            upsert_item(
                {
                    "title": "All-Solid-State Lithium Battery Electrolyte Study",
                    "url": "https://example.org/paper-1",
                    "source": "Crossref",
                    "kind": "研究论文",
                    "region": "INTL",
                    "published_at": "2026-12-20",
                    "date_quality": "verified",
                    "date_precision": "day",
                    "summary": "Sulfide solid electrolyte interface stability.",
                    "credibility_tier": "S0",
                },
                db_path=db,
            )
            upsert_item(
                {
                    "title": "国家能源局关于新型储能发展的通知",
                    "url": "https://www.nea.gov.cn/example-policy",
                    "source": "国家能源局",
                    "kind": "政策文件",
                    "region": "CN",
                    "published_at": "2026-12-18",
                    "date_quality": "verified",
                    "date_precision": "day",
                    "doc_number": "国能发科技〔2026〕99号",
                    "policy_status": "published",
                    "credibility_tier": "S0",
                },
                db_path=db,
            )
            record_source_run(
                "测试来源",
                source_id="test_src",
                kind="政策文件",
                ok=True,
                status_code="success_with_new_items",
                candidates=1,
                inserted=1,
                db_path=db,
            )
            checkpoint_db(db)
            summary = export_static_site(out, db_path=db)

            self.assertTrue(summary["ok"])
            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["sources_ok"], 1)
            self.assertTrue((out / ".nojekyll").exists())
            for name in ("index.html", "style.css", "tokens.css", "app.js"):
                self.assertTrue((out / name).exists(), name)

            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn(STATIC_META_TAG, html)
            self.assertIn('href="./tokens.css"', html)
            self.assertIn('href="./style.css"', html)
            self.assertIn('src="./app.js"', html)

            status = json.loads((out / "data" / "status.json").read_text(encoding="utf-8"))
            self.assertTrue(status["static_mode"])
            self.assertEqual(status["total"], 2)
            self.assertTrue(status["exported_at"])

            cats = json.loads((out / "data" / "categories.json").read_text(encoding="utf-8"))
            self.assertEqual(cats["total"], 2)
            self.assertIn("by_tech_by_kind", cats)
            self.assertIn("by_kind_by_tech", cats)

            items_payload = json.loads((out / "data" / "items.json").read_text(encoding="utf-8"))
            self.assertEqual(items_payload["total"], 2)
            self.assertEqual(len(items_payload["items"]), 2)
            self.assertEqual(items_payload["items"][0]["published_at"], "2026-12-20")
            self.assertTrue(items_payload["items"][0]["tech_tags"])
            self.assertTrue(items_payload["items"][0]["sources"])


if __name__ == "__main__":
    unittest.main()
