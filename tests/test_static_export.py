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
            for name in ("index.html", "style.css", "tokens.css"):
                self.assertTrue((out / name).exists(), name)
            self.assertTrue((out / "js" / "main.js").exists())
            self.assertTrue((out / "js" / "daily.js").exists())
            self.assertTrue((out / "data" / "daily.json").exists())
            self.assertTrue((out / "data" / "brief.json").exists())
            self.assertTrue((out / "feed.xml").exists())

            import xml.etree.ElementTree as ET
            rss_root = ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
            self.assertEqual(rss_root.tag, "rss")
            self.assertEqual(len(rss_root.findall("./channel/item")), 2)

            brief = json.loads((out / "data" / "brief.json").read_text(encoding="utf-8"))
            self.assertEqual(brief["total"], 2)
            self.assertIn("markdown", brief)

            import hashlib
            import re
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn(STATIC_META_TAG, html)
            for attr, fname in (("href", "tokens.css"), ("href", "style.css")):
                digest = hashlib.sha256((out / fname).read_bytes()).hexdigest()[:8]
                self.assertIn(f'{attr}="./{fname}?v={digest}"', html)
            self.assertRegex(html, r'type="module" src="./js/main\.js\?v=[0-9a-f]{8}"')
            main_js = (out / "js" / "main.js").read_text(encoding="utf-8")
            self.assertRegex(main_js, r"from '\./daily\.js\?v=[0-9a-f]{8}'")

            status = json.loads((out / "data" / "status.json").read_text(encoding="utf-8"))
            self.assertTrue(status["static_mode"])
            self.assertEqual(status["total"], 2)
            self.assertTrue(status["exported_at"])

            daily = json.loads((out / "data" / "daily.json").read_text(encoding="utf-8"))
            self.assertEqual(daily["timezone"], "Asia/Shanghai")
            self.assertEqual(len(daily["days"]), 1)
            self.assertEqual(daily["days"][0]["total"], 2)
            self.assertNotIn("items", daily)

            daily_latest = json.loads((out / "data" / "daily_latest.json").read_text(encoding="utf-8"))
            self.assertEqual(daily_latest["date"], daily["latest_date"])
            self.assertEqual(daily_latest["total"], 2)
            self.assertEqual(len(daily_latest["items"]), 2)
            self.assertEqual(summary["daily_latest_bytes"], (out / "data" / "daily_latest.json").stat().st_size)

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
            self.assertIn("importance_level", items_payload["items"][0])

    def test_export_github_dispatch_metadata(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "test.sqlite3"
            out = root / "pages"
            setup(db)
            env_keys = ("RADAR_GITHUB_REPO", "GITHUB_REPOSITORY", "RADAR_GITHUB_REF", "GITHUB_REF_NAME", "RADAR_WORKFLOW_FILE")
            saved = {k: os.environ.get(k) for k in env_keys}
            try:
                os.environ["GITHUB_REPOSITORY"] = "Mc-No1/storage-research-radar"
                os.environ["GITHUB_REF_NAME"] = "main"
                os.environ["RADAR_WORKFLOW_FILE"] = "daily.yml"
                os.environ.pop("RADAR_GITHUB_REPO", None)
                os.environ.pop("RADAR_GITHUB_REF", None)
                export_static_site(out, db_path=db)
                status = json.loads((out / "data" / "status.json").read_text(encoding="utf-8"))
                self.assertEqual(status["github_repo"], "Mc-No1/storage-research-radar")
                self.assertEqual(status["github_ref"], "main")
                self.assertEqual(status["workflow_file"], "daily.yml")
                self.assertEqual(
                    status["actions_workflow_url"],
                    "https://github.com/Mc-No1/storage-research-radar/actions/workflows/daily.yml",
                )

                # Invalid repo value must be rejected to prevent malformed URLs
                os.environ["RADAR_GITHUB_REPO"] = "https://evil.example/a/b"
                os.environ["RADAR_WORKFLOW_FILE"] = "../bad.yml"
                export_static_site(out, db_path=db)
                status_bad = json.loads((out / "data" / "status.json").read_text(encoding="utf-8"))
                self.assertEqual(status_bad["github_repo"], "")
                self.assertEqual(status_bad["actions_workflow_url"], "")
                self.assertEqual(status_bad["workflow_file"], "daily.yml")
            finally:
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
