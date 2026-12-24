"""Tests for executive intelligence engine, clustering, free notifier, and new connector parsers."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.connectors import industry as ind_mod
from radar.connectors import policy as pol_mod
from radar.http_client import HttpResponse
from radar.intelligence import (
    classify_event_type,
    classify_journal_tier,
    cluster_items,
    detect_region,
    extract_entities,
    extract_price_info,
    score_importance,
)
from radar.notifier import build_executive_brief, build_webhook_payload, detect_webhook_provider, send_webhook_notification
from radar.storage import query_items, reclassify_all_items, setup, upsert_item


def _fake_resp(body: str, url: str = "https://example.org/", status: int = 200) -> HttpResponse:
    return HttpResponse(url=url, status=status, body=body.encode("utf-8"), content_type="application/json", charset="utf-8", headers={})


class IntelligenceTests(unittest.TestCase):
    def test_region_price_entity_and_journal_extractors(self) -> None:
        self.assertEqual(detect_region("Germany passes grid fee exemption for BESS"), "EU")
        self.assertEqual(detect_region("Ofgem approves UK LDES cap and floor scheme"), "UK")
        self.assertEqual(detect_region("AEMO reports record big battery output in Queensland"), "AU")
        self.assertEqual(detect_region("SECI opens 2 GWh BESS tender in Maharashtra"), "IN")
        self.assertEqual(detect_region("ERCOT Texas battery storage reaches 10 GW"), "US")
        self.assertEqual(detect_region("国家能源局印发十五五新型储能实施方案"), "CN")

        self.assertEqual(extract_price_info("中标均价0.4239-0.445元/Wh，最低报价0.41元/Wh"), "0.4239-0.445元/Wh / 0.41元/Wh")
        self.assertEqual(extract_price_info("Turnkey BESS prices fall to $115/kWh"), "$115/kWh")
        self.assertIsNone(extract_price_info("100MW/200MWh 储能电站开工"))

        ents = extract_entities("宁德时代与阳光电源签署2.5GWh构网型储能合同，同时特斯拉Megapack交付欧洲")
        self.assertIn("宁德时代", ents)
        self.assertIn("阳光电源", ents)
        self.assertIn("Tesla", ents)

        self.assertEqual(classify_journal_tier("Nature Energy", "Nature Energy"), "top")
        self.assertEqual(classify_journal_tier("Advanced Energy Materials", "Wiley"), "top")
        self.assertEqual(classify_journal_tier("Journal of Energy Storage", "Elsevier"), "standard")
        self.assertEqual(classify_journal_tier("arXiv", "arXiv", is_preprint=True), "preprint")

    def test_event_type_importance_scoring_and_clustering(self) -> None:
        p0_policy = {
            "title": "国家能源局关于印发《“十五五”新型储能实施方案》的通知（国能发科技〔2026〕88号）",
            "summary": "明确容量电价与电力现货市场机制，推动构网型储能发展。",
            "kind": "政策文件",
            "credibility_tier": "S0",
            "policy_status": "published",
            "doc_number": "国能发科技〔2026〕88号",
            "region": "CN",
            "source": "国家能源局 · 政策文件",
        }
        ev_pol = classify_event_type("政策文件", p0_policy["title"], p0_policy["summary"], policy_status="published")
        self.assertEqual(ev_pol, "policy_rule")
        score, level, reasons = score_importance({**p0_policy, "event_type": ev_pol})
        self.assertEqual(level, "P0")
        self.assertGreaterEqual(score, 70)
        self.assertTrue(any("政策" in r or "监管" in r for r in reasons))

        p0_tender = {
            "title": "宁德时代中标2GWh独立储能集采，报价0.43元/Wh",
            "summary": "2026年大型构网型储能系统采购开标。",
            "kind": "产业动态",
            "credibility_tier": "S1",
            "capacity_info": "2GWh",
            "price_info": "0.43元/Wh",
            "entities": ["宁德时代"],
            "source": "CNESA · 储能项目动态",
        }
        ev_ten = classify_event_type("产业动态", p0_tender["title"], p0_tender["summary"], price_info="0.43元/Wh")
        self.assertEqual(ev_ten, "bidding_price")
        sc2, lv2, r2 = score_importance({**p0_tender, "event_type": ev_ten})
        self.assertEqual(lv2, "P0")
        self.assertIn("披露报价", r2)

        # Clustering folds same doc_number policy + interpretation under the primary S0 item
        items = [
            {
                "id": "p-main",
                "title": "国家能源局关于印发《电力并网运行管理规定》的通知",
                "url": "https://www.nea.gov.cn/p1",
                "source": "国家能源局 · 政策文件",
                "kind": "政策文件",
                "credibility_tier": "S0",
                "doc_number": "国能发监管〔2026〕12号",
                "importance_score": 88,
                "published_at": "2026-12-21",
                "summary": "正式通知全文",
            },
            {
                "id": "p-interp",
                "title": "一图读懂：《电力并网运行管理规定》政策解读",
                "url": "https://www.cnesa.org/p2",
                "source": "CNESA · 政策动态",
                "kind": "政策文件",
                "credibility_tier": "S1",
                "doc_number": "国能发监管〔2026〕12号",
                "importance_score": 68,
                "published_at": "2026-12-22",
                "summary": "解读",
            },
        ]
        clustered = cluster_items(items)
        self.assertEqual(len(clustered), 1)
        self.assertEqual(clustered[0]["id"], "p-main")
        self.assertEqual(len(clustered[0]["related_items"]), 1)
        self.assertEqual(clustered[0]["related_items"][0]["id"], "p-interp")

    def test_reclassify_query_filters_and_notifier(self) -> None:
        from radar.storage import connect

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "radar.sqlite3"
            setup(db)
            upsert_item(
                {
                    "title": "宁德时代中标1.5GWh构网型储能项目，单价0.45元/Wh",
                    "url": "https://example.org/bid-1",
                    "source": "CNESA · 储能项目动态",
                    "kind": "产业动态",
                    "region": "CN",
                    "published_at": "2026-12-23",
                    "date_quality": "verified",
                    "credibility_tier": "S1",
                    "summary": "构网型磷酸铁锂储能系统集采中标公示。",
                },
                db_path=db,
            )
            rejected = upsert_item(
                {
                    "title": "喜报！某公司荣获年度瞪羚企业称号",
                    "url": "https://example.org/noise-new",
                    "source": "CNESA · 储能企业动态",
                    "kind": "产业动态",
                    "region": "CN",
                    "published_at": "2026-12-23",
                    "date_quality": "verified",
                    "credibility_tier": "S1",
                },
                db_path=db,
            )
            self.assertEqual(rejected, "rejected")
            with connect(db) as cn:
                cn.execute(
                    "INSERT INTO items(id, title, url, source, kind, category, fetched_at) "
                    "VALUES('legacy-noise-id', '喜报！某公司荣获年度瞪羚企业称号', 'https://example.org/legacy-noise', 'CNESA', '产业动态', 'general', '2026-12-23T01:00:00+00:00')"
                )

            stats = reclassify_all_items(db_path=db, prune_noise=True)
            self.assertEqual(stats["pruned"], 1)
            self.assertEqual(stats["updated"], 1)

            q_p0 = query_items({"importance": ["P0"], "sort": ["importance"]}, db_path=db)
            self.assertEqual(q_p0["total"], 1)
            it = q_p0["items"][0]
            self.assertEqual(it["price_info"], "0.45元/Wh")
            self.assertIn("宁德时代", it["entities"])
            self.assertEqual(it["event_type"], "bidding_price")

            brief = build_executive_brief(db_path=db, site_url="https://example.github.io/radar/")
            self.assertEqual(brief["total"], 1)
            self.assertEqual(brief["p0_count"], 1)
            self.assertIn("核心信号", brief["markdown"])
            self.assertIn("0.45元/Wh", brief["markdown"])

            self.assertEqual(detect_webhook_provider("https://open.feishu.cn/open-apis/bot/v2/hook/abc"), "feishu")
            self.assertEqual(detect_webhook_provider("https://oapi.dingtalk.com/robot/send?access_token=x"), "dingtalk")
            self.assertEqual(detect_webhook_provider("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=y"), "wecom")
            self.assertEqual(detect_webhook_provider("https://hooks.example.org/notify"), "generic")

            payload = build_webhook_payload("feishu", brief)
            self.assertEqual(payload["msg_type"], "text")
            self.assertIn("宁德时代", payload["content"]["text"])

            # Unconfigured notifier skips cleanly with zero network traffic
            res_skip = send_webhook_notification(db_path=db, webhook_url="", tg_bot_token="", tg_chat_id="")
            self.assertTrue(res_skip["skipped"])
            self.assertEqual(res_skip["reason"], "not_configured")

    def test_new_connector_parsers_mocked(self) -> None:
        # Mock CNINFO disclosure JSON
        cninfo_json = json.dumps(
            {
                "announcements": [
                    {
                        "secCode": "300750",
                        "secName": "宁德时代",
                        "announcementId": "123456789",
                        "announcementTitle": "关于签订20GWh储能电池战略供货协议的公告",
                        "adjunctUrl": "finalpage/2026-12-23/123456789.PDF",
                        "announcementTime": 1797984000000,
                    },
                    {
                        "secCode": "300750",
                        "secName": "宁德时代",
                        "announcementTitle": "独立董事关于董事会决议的独立意见",
                        "adjunctUrl": "finalpage/2026-12-23/999.PDF",
                        "announcementTime": 1797984000000,
                    },
                ]
            }
        )
        with patch("radar.connectors.industry.fetch_url", return_value=_fake_resp(cninfo_json)):
            recs, cand = ind_mod.fetch_cninfo_disclosures(30, "daily")
        self.assertEqual(cand, 2)
        self.assertEqual(len(recs), 1)
        self.assertIn("宁德时代", recs[0]["title"])
        self.assertEqual(recs[0]["credibility_tier"], "S0")
        self.assertTrue(recs[0]["attachment_url"].endswith(".PDF"))

        # Mock UK GOV Search API
        uk_json = json.dumps(
            {
                "results": [
                    {
                        "title": "Long duration electricity storage: cap and floor technical decision",
                        "description": "DESNZ and Ofgem final scheme rules for LDES projects.",
                        "link": "/government/publications/ldes-cap-and-floor",
                        "public_timestamp": "2026-12-10T09:00:00Z",
                        "content_store_document_type": "policy_paper",
                    }
                ]
            }
        )
        with patch("radar.connectors.policy.fetch_url", return_value=_fake_resp(uk_json)):
            recs_uk, cand_uk = pol_mod.fetch_uk_gov_energy(30, "daily")
        self.assertGreaterEqual(cand_uk, 1)
        self.assertEqual(len(recs_uk), 1)
        self.assertEqual(recs_uk[0]["region"], "UK")
        self.assertEqual(recs_uk[0]["published_at"], "2026-12-10")


if __name__ == "__main__":
    unittest.main()
