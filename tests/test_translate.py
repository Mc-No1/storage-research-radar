"""Tests for radar/translate.py and summary_zh schema migration."""
from __future__ import annotations

import os
import tempfile
import unittest
import urllib.error
from pathlib import Path

from radar.storage import connect, query_items, setup, upsert_item
from radar.translate import (
    clean_source_summary,
    has_enough_cjk,
    normalize_storage_terminology,
    translate_en_to_zh,
    translate_missing_summaries,
    translate_via_google_gtx,
    translate_via_mymemory,
)


class TranslateTests(unittest.TestCase):
    def test_helpers_and_warning_rejection(self) -> None:
        self.assertTrue(has_enough_cjk("全固态硫化物电解质研究进展"))
        self.assertFalse(has_enough_cjk("All-solid-state lithium battery study"))
        self.assertEqual(
            clean_source_summary("ABSTRACT: Solid electrolyte\n  interface stability."),
            "Solid electrolyte interface stability.",
        )
        self.assertEqual(
            clean_source_summary("Battery auction awards 12 GW. The post Italy awards 12 GW appeared first on pv magazine Global ."),
            "Battery auction awards 12 GW.",
        )
        self.assertEqual(
            normalize_storage_terminology("德国修订长期储能与电池存储的电网充电规则，推进无阳极固态电池最终投资决定。"),
            "德国修订长时储能与电池储能的电网输配电价/过网费规则，推进无负极固态电池最终投资决策（FID）。",
        )

        # google_gtx valid payload
        ok = translate_via_google_gtx(
            "Solid electrolyte study",
            get_json=lambda url, timeout: [[["固态电解质研究", "Solid electrolyte study"]]],
        )
        self.assertEqual(ok, "固态电解质研究")

        # mymemory warning text must be rejected
        with self.assertRaises(ValueError):
            translate_via_mymemory(
                "Solid electrolyte study",
                get_json=lambda url, timeout: {
                    "responseStatus": 200,
                    "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS"},
                },
            )

        # Fallback to mymemory when google_gtx raises HTTP 429
        def fake_get(url: str, timeout: float):
            if "translate.googleapis.com" in url:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return {"responseStatus": 200, "responseData": {"translatedText": "液流电池技术综述"}}

        zh, status = translate_en_to_zh("Flow battery technology review", get_json=fake_get)
        self.assertEqual(zh, "液流电池技术综述")
        self.assertEqual(status, "mymemory")

    def test_translate_missing_summaries_and_rate_limit_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "radar.sqlite3"
            setup(db)
            upsert_item(
                {
                    "title": "All-solid-state battery paper",
                    "url": "https://example.org/en-1",
                    "source": "Crossref",
                    "kind": "研究论文",
                    "language": "en",
                    "summary": "Sulfide electrolyte interface study.",
                    "published_at": "2026-12-23",
                    "date_quality": "verified",
                },
                db_path=db,
            )
            upsert_item(
                {
                    "title": "Titanium flow battery review",
                    "url": "https://example.org/en-2",
                    "source": "OpenAlex",
                    "kind": "研究论文",
                    "language": "en",
                    "summary": "",
                    "published_at": "2026-12-22",
                    "date_quality": "verified",
                },
                db_path=db,
            )
            upsert_item(
                {
                    "title": "国家能源局新型储能通知",
                    "url": "https://www.nea.gov.cn/zh-1",
                    "source": "国家能源局",
                    "kind": "政策文件",
                    "language": "zh",
                    "summary": "推进新型储能高质量发展。",
                    "published_at": "2026-12-23",
                    "date_quality": "verified",
                },
                db_path=db,
            )

            seen_inputs: list[str] = []

            def fake_tx(text: str) -> tuple[str | None, str]:
                seen_inputs.append(text)
                if "Sulfide" in text:
                    return "硫化物电解质界面研究。", "google_gtx"
                if "Titanium" in text:
                    return "钛基液流电池综述", "google_gtx"
                return None, "failed"

            res = translate_missing_summaries(limit=10, sleep_seconds=0, db_path=db, translate_fn=fake_tx)
            self.assertEqual(res["attempted"], 2)
            self.assertEqual(res["translated"], 2)
            self.assertFalse(res["rate_limited"])

            with connect(db) as cn:
                r1 = cn.execute("SELECT summary, summary_zh FROM items WHERE url='https://example.org/en-1'").fetchone()
                r2 = cn.execute("SELECT summary, summary_zh FROM items WHERE url='https://example.org/en-2'").fetchone()
                r3 = cn.execute("SELECT summary_zh FROM items WHERE url='https://www.nea.gov.cn/zh-1'").fetchone()
            self.assertEqual(r1["summary"], "Sulfide electrolyte interface study.")
            self.assertEqual(r1["summary_zh"], "硫化物电解质界面研究。")
            self.assertEqual(r2["summary_zh"], "标题译文：钛基液流电池综述")
            self.assertIsNone(r3["summary_zh"])

            # Verify query_items searches Chinese summary_zh
            found = query_items({"q": ["硫化物电解质"]}, db_path=db)
            self.assertEqual(found["total"], 1)

            # Verify disabled env var skips cleanly
            old = os.environ.get("RADAR_DISABLE_TRANSLATE")
            os.environ["RADAR_DISABLE_TRANSLATE"] = "1"
            try:
                skipped = translate_missing_summaries(limit=10, sleep_seconds=0, db_path=db, translate_fn=fake_tx)
                self.assertTrue(skipped["skipped"])
            finally:
                if old is None:
                    os.environ.pop("RADAR_DISABLE_TRANSLATE", None)
                else:
                    os.environ["RADAR_DISABLE_TRANSLATE"] = old

    def test_stops_early_on_rate_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "radar.sqlite3"
            setup(db)
            for i in range(5):
                upsert_item(
                    {
                        "title": f"Battery study {i}",
                        "url": f"https://example.org/rl-{i}",
                        "source": "Crossref",
                        "kind": "研究论文",
                        "language": "en",
                        "summary": f"Energy storage result {i}.",
                        "published_at": "2026-12-23",
                        "date_quality": "verified",
                    },
                    db_path=db,
                )
            calls = {"n": 0}

            def rate_limit_tx(text: str):
                calls["n"] += 1
                if calls["n"] == 1:
                    return "储能研究结果。", "google_gtx"
                return None, "rate_limited"

            res = translate_missing_summaries(limit=10, sleep_seconds=0, db_path=db, translate_fn=rate_limit_tx)
            self.assertEqual(res["attempted"], 2)
            self.assertEqual(res["translated"], 1)
            self.assertTrue(res["rate_limited"])
            # Successful first translation MUST still be persisted
            with connect(db) as cn:
                cnt = cn.execute("SELECT COUNT(*) FROM items WHERE summary_zh IS NOT NULL").fetchone()[0]
            self.assertEqual(cnt, 1)


if __name__ == "__main__":
    unittest.main()
