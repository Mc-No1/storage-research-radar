import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from radar.decision_triage import (
    backtest_manual_verifications,
    decide_policy_status,
    decide_solid_state,
    triage_pending_items,
)
from radar.storage import connect, setup


def _seed_db(db_path: Path) -> None:
    setup(db_path)
    with connect(db_path) as cn:
        cn.execute(
            """INSERT INTO items(id, title, url, source, kind, fetched_at, solid_state_status, needs_review, summary, extra_json)
               VALUES('u1', 'Solid-state lithium battery anode study', 'https://example.org/u1', 'Test', '研究论文',
                      '2026-12-25T00:00:00+00:00', 'unverified', 1, 'all-solid-state Li6PS5Cl sulfide ASSLB', '{}')"""
        )
        cn.execute("INSERT INTO item_tech_tags(item_id, tag) VALUES('u1', 'li-other')")
        cn.execute(
            """INSERT INTO items(id, title, url, source, kind, fetched_at, solid_state_status, needs_review, summary, extra_json)
               VALUES('u2', 'Solid-state lithium cell note', 'https://example.org/u2', 'Test', '研究论文',
                      '2026-12-25T00:00:00+00:00', 'unverified', 1, 'ambiguous abstract', '{}')"""
        )
        cn.execute("INSERT INTO item_tech_tags(item_id, tag) VALUES('u2', 'li-other')")
        cn.execute(
            """INSERT INTO items(id, title, url, source, kind, fetched_at, policy_status, summary, extra_json)
               VALUES('p1', 'Grid-scale storage project list notice', 'https://example.org/p1', 'CNESA', '政策文件',
                      '2026-12-25T00:00:00+00:00', 'unknown', 'Public notice for comment period', '{}')"""
        )
        cn.execute(
            """INSERT INTO items(id, title, url, source, kind, fetched_at, solid_state_status, summary, extra_json)
               VALUES('m1', 'Ni-Rich cathode ASSLB', 'https://example.org/m1', 'Test', '研究论文',
                      '2026-12-25T00:00:00+00:00', 'confirmed_all_solid', 'all-solid-state lithium battery', ?)""",
            (json.dumps({"manual_verification": {"field": "solid_state_status", "from": "unverified", "to": "confirmed_all_solid"}}),),
        )


def _ss_answers(li=0.996, all_s=0.994, partial=0.003, non_li=0.002):
    return {
        "is_lithium_battery": {"type": "noul", "noul": li, "confidence": max(li, 1 - li)},
        "is_all_solid_state": {"type": "noul", "noul": all_s, "confidence": max(all_s, 1 - all_s)},
        "has_partial_or_liquid_cue": {"type": "noul", "noul": partial, "confidence": max(partial, 1 - partial)},
        "is_non_lithium_solid": {"type": "noul", "noul": non_li, "confidence": max(non_li, 1 - non_li)},
        "importance_tier": {"type": "score", "score": 2.1, "confidence": 0.85},
    }


def _ps_answers(is_doc=0.97, choice="consultation", conf=0.95):
    return {
        "is_policy_document": {"type": "noul", "noul": is_doc, "confidence": max(is_doc, 1 - is_doc)},
        "policy_status": {"type": "choice", "choice": choice, "probabilities": {choice: conf}, "confidence": conf},
        "importance_tier": {"type": "score", "score": 2.0, "confidence": 0.9},
    }


class DecisionTriageTests(unittest.TestCase):
    def test_skips_cleanly_without_api_key(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "radar.sqlite3"
            _seed_db(db)
            res = triage_pending_items(db_path=db, api_key="", delay_sec=0)
            self.assertTrue(res["ok"])
            self.assertTrue(res["skipped"])
            self.assertEqual(res["attempted"], 0)
            bt = backtest_manual_verifications(db_path=db, api_key="", delay_sec=0)
            self.assertTrue(bt["skipped"])

    def test_full_0_to_1_bounds_accepted(self):
        # Gemini Decision 2 emits values outside Decision 1's [0.01, 0.99] clamp.
        dec = decide_solid_state(_ss_answers(li=0.999, all_s=0.998, partial=0.001, non_li=0.0), threshold=0.92)
        self.assertEqual(dec["proposed_status"], "confirmed_all_solid")
        self.assertEqual(dec["proposed_tag"], "li-all-solid")
        self.assertEqual(dec["needs_review"], 0)

    def test_ambiguous_or_partial_never_promoted_to_all_solid(self):
        # Partial/liquid cue blocks all-solid promotion even when all_solid score is high.
        dec_partial = decide_solid_state(_ss_answers(li=0.99, all_s=0.98, partial=0.95, non_li=0.01), threshold=0.92)
        self.assertEqual(dec_partial["proposed_status"], "confirmed_non_all_solid")
        self.assertEqual(dec_partial["proposed_tag"], "li-other")
        # Low-confidence all-solid stays unverified.
        dec_low = decide_solid_state(_ss_answers(li=0.96, all_s=0.80, partial=0.02, non_li=0.01), threshold=0.92)
        self.assertEqual(dec_low["proposed_status"], "unverified")
        self.assertEqual(dec_low["needs_review"], 1)
        # Non-lithium solid goes to other-solid, never li-all-solid.
        dec_na = decide_solid_state(_ss_answers(li=0.01, all_s=0.99, partial=0.01, non_li=0.98), threshold=0.92)
        self.assertEqual(dec_na["proposed_status"], "not_applicable")
        self.assertEqual(dec_na["proposed_tag"], "other-solid")

    def test_policy_scope_guard_keeps_non_rules_unknown(self):
        non_rule = decide_policy_status(_ps_answers(is_doc=0.40, choice="published", conf=0.95), threshold=0.92)
        self.assertEqual(non_rule["proposed_status"], "unknown")
        other = decide_policy_status(_ps_answers(is_doc=0.98, choice="other_non_rule", conf=0.96), threshold=0.92)
        self.assertEqual(other["proposed_status"], "unknown")
        ok = decide_policy_status(_ps_answers(is_doc=0.98, choice="consultation", conf=0.96), threshold=0.92)
        self.assertEqual(ok["proposed_status"], "consultation")

    def test_dry_run_vs_apply_and_audit_trail(self):
        def fake_post(url, payload, headers, timeout):
            self.assertIn("x-goog-api-key", headers)
            self.assertEqual(payload["model"], "gemini-decision-2")
            txt = payload["input"]
            if "u1" in txt:
                return {"answers": _ss_answers(0.995, 0.995, 0.002, 0.001), "usage": {"total_input_tokens": 120}}
            if "u2" in txt:
                return {"answers": _ss_answers(0.95, 0.65, 0.30, 0.01), "usage": {"total_input_tokens": 110}}
            return {"answers": _ps_answers(0.98, "consultation", 0.96), "usage": {"total_input_tokens": 100}}

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "radar.sqlite3"
            _seed_db(db)

            dry = triage_pending_items(db_path=db, api_key="test-key", delay_sec=0, apply=False, post_json=fake_post)
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["attempted"], 3)
            self.assertEqual(dry["proposed_changes"], 2)
            self.assertEqual(dry["applied"], 0)
            self.assertEqual(dry["total_output_tokens"], 0)

            cn = sqlite3.connect(str(db))
            self.assertEqual(cn.execute("SELECT solid_state_status FROM items WHERE id='u1'").fetchone()[0], "unverified")
            cn.close()

            real = triage_pending_items(db_path=db, api_key="test-key", delay_sec=0, apply=True, post_json=fake_post)
            self.assertEqual(real["applied"], 2)

            cn = sqlite3.connect(str(db))
            u1_ss, u1_nr, u1_ex = cn.execute("SELECT solid_state_status, needs_review, extra_json FROM items WHERE id='u1'").fetchone()
            self.assertEqual(u1_ss, "confirmed_all_solid")
            self.assertEqual(u1_nr, 0)
            self.assertEqual(json.loads(u1_ex)["decision_triage"][0]["model"], "gemini-decision-2")
            u1_tags = [r[0] for r in cn.execute("SELECT tag FROM item_tech_tags WHERE item_id='u1'")]
            self.assertEqual(u1_tags, ["li-all-solid"])
            self.assertEqual(cn.execute("SELECT solid_state_status FROM items WHERE id='u2'").fetchone()[0], "unverified")
            self.assertEqual(cn.execute("SELECT policy_status FROM items WHERE id='p1'").fetchone()[0], "consultation")
            cn.close()

    def test_backtest_computes_precision_and_abstain(self):
        def fake_post(url, payload, headers, timeout):
            return {"answers": _ss_answers(0.99, 0.99, 0.002, 0.001), "usage": {"total_input_tokens": 90}}

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "radar.sqlite3"
            _seed_db(db)
            bt = backtest_manual_verifications(db_path=db, api_key="test-key", delay_sec=0, post_json=fake_post)
            self.assertEqual(bt["total"], 1)
            self.assertEqual(bt["match"], 1)
            self.assertEqual(bt["mismatch"], 0)
            self.assertEqual(bt["precision_when_decided"], 1.0)


if __name__ == "__main__":
    unittest.main()
