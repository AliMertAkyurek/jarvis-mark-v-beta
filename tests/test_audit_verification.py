"""
Comprehensive Audit Verification Tests (tests/test_audit_verification.py)
Tests that every tool executes correctly, signature bindings work without TypeError,
and newly added natural Turkish command variations fast-route properly.
"""

import os
import unittest

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from tools.journal_manager import JournalManager
from tools.translator import Translator
from tools.focus_blocker import FocusBlocker
from tools.expense_tracker import ExpenseTracker


class TestAuditVerification(unittest.TestCase):
    def setUp(self):
        self.agent = JarvisAgent()

    def test_journal_manager_annotations_and_add(self):
        jm = JournalManager()
        res = jm.add_note("Audit test notu", tags=["test"])
        self.assertIn("kaydedildi", res)
        # Search note
        found_str = jm.search_notes("Audit")
        self.assertIn("Audit", found_str)
        # List notes with integer limit
        list_str = jm.list_notes(10)
        self.assertIn("notunuz", list_str)

    def test_translator_with_llm_client_keyword(self):
        tr = Translator(llm_client=self.agent.llm)
        # Should not throw TypeError even if llm_client is passed explicitly
        res = tr.translate("merhaba", "ingilizce", llm_client=self.agent.llm)
        self.assertTrue(isinstance(res, str))
        self.assertTrue(len(res) > 0)

    def test_fast_intent_variations_for_new_features(self):
        variations = [
            ("youtube da tarkan aç", "play_or_search_web"),
            ("wikipedia yapay zeka", "research_topic"),
            ("bugünkü haberler", "get_news_briefing"),
            ("merhaba dünyayı ingilizceye çevir", "translate_text"),
            ("odak modunu aç", "start_focus_blocker"),
            ("odak modunu kapat", "stop_focus_blocker"),
            ("odak durumum", "get_focus_status"),
        ]
        for phrase, expected_action in variations:
            res = self.agent.process_input(phrase)
            self.assertEqual(
                res.get("action"),
                expected_action,
                f"Failed fast-routing for phrase: '{phrase}', got action '{res.get('action')}'"
            )

    def test_expense_tracker_operations(self):
        et = ExpenseTracker()
        res = et.add_expense(45.5, "yemek", "Audit testi")
        self.assertIn("kaydedildi", res)
        summary = et.get_summary("bugun")
        self.assertIn("Harcama Özeti", summary)

    def test_focus_blocker_lifecycle(self):
        fb = FocusBlocker()
        start_res = fb.start_monitoring()
        self.assertIn("aktif", start_res.lower())
        st_res = fb.get_status()
        self.assertIn("aktif", st_res.lower())
        stop_res = fb.stop_monitoring()
        self.assertIn("kapatıldı", stop_res.lower())


if __name__ == "__main__":
    unittest.main()
