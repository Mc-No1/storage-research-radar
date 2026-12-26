import unittest

from radar.connectors.base import parse_any_date, parse_date_parts
from radar.taxonomy import (
    classify_tech,
    detect_policy_or_industry,
    detect_policy_status,
    detect_project_stage,
    extract_capacity,
    extract_doc_number,
    is_noise_item,
    is_storage_relevant,
)


class TaxonomyTests(unittest.TestCase):
    def test_lithium_solid_state_strict_rules(self):
        cases = [
            ("All-solid-state lithium battery with halide electrolyte", "li-all-solid", "confirmed_all_solid"),
            ("全固态锂电池硫化物界面稳定性研究", "li-all-solid", "confirmed_all_solid"),
            ("All-solid-state lithium-sulfur battery for high energy density", "li-all-solid", "confirmed_all_solid"),
            ("Liquid-electrolyte lithium-sulfur battery cathode", "li-other", "confirmed_non_all_solid"),
            ("Quasi-solid lithium battery with gel polymer electrolyte", "li-other", "confirmed_non_all_solid"),
            ("锂金属半固态电池安全性评估", "li-other", "confirmed_non_all_solid"),
            ("All-solid-state sodium battery with NASICON electrolyte", "other-solid", "not_applicable"),
            ("All-solid-state magnesium battery review", "other-solid", "not_applicable"),
            ("Lithium-ion battery anode cycling", "li-other", "confirmed_non_all_solid"),
            ("Polysulfide redox flow battery membrane", "flow", "not_applicable"),
            ("Pumped hydro energy storage peak shaving", "physical", "not_applicable"),
            ("国务院2026年政府工作报告（涉及新型储能与抽水蓄能）", "physical", "not_applicable"),
            ("关于促进新型储能并网和调度运用的通知", "general", "not_applicable"),
        ]
        for title, want_cat, want_status in cases:
            with self.subTest(title=title):
                res = classify_tech(title)
                self.assertEqual(res.primary_category, want_cat)
                self.assertEqual(res.solid_state_status, want_status)

    def test_ambiguous_solid_state_lithium_marked_unverified(self):
        res = classify_tech("Solid-state lithium battery interface characterization")
        self.assertEqual(res.primary_category, "li-other")
        self.assertEqual(res.solid_state_status, "unverified")
        self.assertTrue(res.needs_review)

    def test_unicode_dash_and_non_lithium_and_noise_filters(self):
        # Wiley Unicode hyphen U+2010
        res = classify_tech("ZrCl4 Solid Electrolytes Enabling All\u2010Solid\u2010State Lithium Batteries")
        self.assertEqual(res.primary_category, "li-all-solid")
        self.assertEqual(res.solid_state_status, "confirmed_all_solid")
        # Non-lithium and corporate/passport news must not trigger unverified solid-state warning
        self.assertNotEqual(classify_tech("RE+ 2026: growth of non-lithium BESS").solid_state_status, "unverified")
        self.assertNotEqual(classify_tech("全球首批！亿纬锂能成功注册欧盟电池护照").solid_state_status, "unverified")
        self.assertNotEqual(classify_tech("Ganfeng Lithium: Strong Q3 results").solid_state_status, "unverified")
        self.assertNotEqual(classify_tech("Why sulfur stays present in lithium-sulfur pouch cells").solid_state_status, "unverified")
        self.assertEqual(classify_tech("两部门关于做好锂离子电池产业链供应链协同稳定发展工作的通知").solid_state_status, "confirmed_non_all_solid")
        self.assertEqual(classify_tech("模拟锂电池热失控，贵州开展数据中心储能火灾实战演练！").solid_state_status, "not_applicable")
        # Confirmed noise rejected
        self.assertTrue(is_noise_item("国务院办公厅转发关于加快推进快递包装绿色转型意见的通知"))
        self.assertTrue(is_noise_item("Correction to: 'A composite polymer electrolyte for all-solid-state lithium battery'"))
        self.assertTrue(is_noise_item("Corrigendum to vanadium redox flow batteries"))
        self.assertTrue(is_noise_item("Molecular locking of lithium ions for perovskite solar cells"))
        self.assertFalse(is_storage_relevant("Molecular locking of lithium ions for perovskite solar cells"))
        self.assertFalse(is_storage_relevant("EU natural gas storage levels are the lowest since 2012"))

    def test_non_lithium_solid_never_in_li_all_solid(self):
        res = classify_tech("All-solid-state sodium-ion battery electrolyte")
        self.assertNotIn("li-all-solid", res.tech_tags)
        self.assertIn("other-solid", res.tech_tags)

    def test_policy_and_stage_semantics(self):
        self.assertEqual(detect_policy_status("关于向社会公开征求《新型储能项目管理规范》意见的公告"), "consultation")
        self.assertEqual(detect_policy_status("关于印发《虚拟电厂参与电力市场交易工作指引》的通知"), "published")
        self.assertEqual(detect_policy_status("国务院办公厅关于完善全国统一电力市场体系的实施意见"), "published")
        self.assertEqual(detect_policy_status("中共中央 国务院关于加快经济社会发展全面绿色转型的意见"), "published")
        self.assertEqual(detect_policy_status("国家能源局综合司关于内蒙古电力交易中心开展绿色电力证书交易请示的复函"), "published")
        self.assertEqual(detect_policy_status("国家能源局关于电力市场典型违规案件的通报"), "published")
        self.assertEqual(detect_policy_status("国家发改委有关负责同志答记者问"), "interpretation")
        self.assertEqual(detect_policy_status("废止有关旧版办法的公告"), "repealed")
        self.assertEqual(detect_policy_status("5.02GW/12.02GWh！四川2026年电网侧独立储能项目清单公示"), "consultation")
        self.assertNotEqual(detect_policy_status("公开征求意见稿"), "effective")

        self.assertEqual(detect_project_stage("200MW/800MWh独立储能电站计划建设"), "planned")
        self.assertNotEqual(detect_project_stage("计划建设200MW储能电站"), "commissioned")
        self.assertEqual(detect_project_stage("500MWh电网侧储能电站成功并网投运"), "commissioned")
        self.assertEqual(detect_project_stage("某储能电站项目招标公告"), "bidding")

    def test_nea_split_and_extractors(self):
        self.assertEqual(detect_policy_or_industry("关于向社会公开征求《新型储能项目管理规范》意见的公告"), "政策文件")
        self.assertEqual(detect_policy_or_industry("关于2026年11月全国新增建档立卡新能源发电项目情况的公告"), "产业动态")
        self.assertEqual(extract_doc_number("关于印发工作指引的通知(发改办能源〔2026〕814号)"), "发改办能源〔2026〕814号")
        self.assertEqual(extract_capacity("投资9亿元建设200MW/800MWh电网侧储能电站"), "200MW/800MWh")
        self.assertEqual(extract_capacity("超11GWh！海博思创连签德国储能大单"), "11GWh")
        self.assertEqual(extract_capacity("1.6GWh大单！储能市场再突破"), "1.6GWh")
        self.assertEqual(extract_capacity("AGL installs units at 2,000MWh BESS"), "2,000MWh")
        self.assertEqual(extract_capacity("1GW data centre with 5,000MWh battery storage"), "1GW / 5,000MWh")
        self.assertTrue(is_storage_relevant("关于完善全国统一电力市场体系的实施意见", allow_policy_indirect=True))
        self.assertFalse(is_storage_relevant("关于《太湖流域防洪规划》的批复", allow_policy_indirect=True))

    def test_date_precision_and_no_future_hallucination(self):
        self.assertEqual(parse_date_parts([2026, 9]), ("2026-09", "month"))
        self.assertEqual(parse_date_parts([2106, 1, 1]), (None, "unknown"))
        self.assertEqual(parse_any_date("November 2026"), ("2026-11", "month"))
        self.assertEqual(parse_any_date("Tue, 22 Dec 2026 00:00:00 +0000"), ("2026-12-22", "day"))
        self.assertEqual(parse_any_date("2026-12-01 15:24:47"), ("2026-12-01", "day"))


if __name__ == "__main__":
    unittest.main()
