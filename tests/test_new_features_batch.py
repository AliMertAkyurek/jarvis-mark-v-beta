"""
8 Yeni Özellik Kapsamlı Test Paketi (tests/test_new_features_batch.py)
Özellikler:
- #8: Sesli Not Defteri ve Günlük (JournalManager)
- #9: Akıllı Hedef ve Alışkanlık Takipçisi (HabitTracker)
- #11: Otomatik Odak Engelleyici (FocusBlocker)
- #14: Anlık Sesli Tercüman (Translator)
- #18: Uygulama Bazlı Ses Mikseri (AppVolumeMixer)
- #19: Git Depo Asistanı (GitAssistant)
- #27: Nöbetçi Modu - Hareket Algılama (SentryMode)
- #29: Akıllı Bütçe ve Harcama Takipçisi (ExpenseTracker)
"""

import os
import unittest
from pathlib import Path

# Test modunu zorla
os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from tools.journal_manager import JournalManager
from tools.habit_tracker import HabitTracker
from tools.focus_blocker import FocusBlocker
from tools.translator import Translator
from tools.app_volume_mixer import AppVolumeMixer
from tools.git_assistant import GitAssistant
from tools.sentry_mode import SentryMode
from tools.expense_tracker import ExpenseTracker
from tools.alert_bus import alert_bus


class TestNewFeaturesBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = JarvisAgent()

    # -------------------------------------------------------------
    # Özellik 8: Sesli Not Defteri ve Günlük
    # -------------------------------------------------------------
    def test_01_journal_manager(self):
        jm = JournalManager()
        # Not ekle
        res = jm.add_note("Yapay zeka projesi v3.0 tamamlandı", tags=["proje", "ai"])
        self.assertIn("Notunuz kaydedildi", res)

        # Listele
        notes_str = jm.list_notes(limit=5)
        self.assertIn("Yapay zeka projesi", notes_str)

        # Ara
        found = jm.search_notes("projesi")
        self.assertIn("Yapay zeka projesi", found)

        # Markdown dışa aktar
        exp = jm.export_markdown()
        self.assertIn("Markdown", exp)

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("not al: Yarın sabah 10'da ekip toplantısı var")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "add_journal_note")

    # -------------------------------------------------------------
    # Özellik 9: Akıllı Hedef ve Alışkanlık Takipçisi
    # -------------------------------------------------------------
    def test_02_habit_tracker(self):
        ht = HabitTracker()
        # İlerleme kaydet
        log_res = ht.log_progress("su", 2)
        self.assertIn("su", log_res.lower())
        self.assertIn("kaydedildi", log_res.lower())

        # Rapor al
        report = ht.get_status_report()
        self.assertIn("hedef durumunuz", report.lower())
        self.assertIn("su:", report.lower())

        # Agent fast-intent entegrasyonu: '2 bardak su içtim', '30 dakika spor yaptım'
        agent_res1 = self.agent.process_input("2 bardak su içtim")
        self.assertEqual(agent_res1["status"], "EXECUTED")
        self.assertEqual(agent_res1["action"], "log_habit")

        agent_res2 = self.agent.process_input("alışkanlık durumum")
        self.assertEqual(agent_res2["status"], "EXECUTED")
        self.assertEqual(agent_res2["action"], "get_habit_status")

    # -------------------------------------------------------------
    # Özellik 11: Otomatik Odak Engelleyici
    # -------------------------------------------------------------
    def test_03_focus_blocker(self):
        fb = FocusBlocker()
        # Başlat ve durdur
        start_msg = fb.start_monitoring()
        self.assertIn("Odak", start_msg)
        self.assertTrue(fb.is_active())

        status = fb.get_status()
        self.assertIn("aktif", status.lower())

        stop_msg = fb.stop_monitoring()
        self.assertIn("Odak", stop_msg)
        self.assertFalse(fb.is_active())

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("odak engelleyiciyi başlat")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "start_focus_blocker")

        # Kapatma komutu (onay gerektirmeli)
        agent_close = self.agent.process_input("dikkat dağıtıcı uygulamaları kapat")
        self.assertEqual(agent_close["status"], "CONFIRM_REQUIRED")
        self.assertEqual(agent_close["action"], "close_distracting_apps")

    # -------------------------------------------------------------
    # Özellik 14: Anlık Sesli Tercüman
    # -------------------------------------------------------------
    def test_04_translator(self):
        tr = Translator()
        # Doğrudan tercüme
        res = tr.translate("Merhaba, nasılsın?", target_lang="en")
        self.assertIn("İngilizce", res)
        self.assertIsNotNone(tr.last_translation)

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("ingilizceye çevir: Bugün hava çok güzel")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "translate_text")

    # -------------------------------------------------------------
    # Özellik 18: Uygulama Bazlı Ses Mikseri
    # -------------------------------------------------------------
    def test_05_app_volume_mixer(self):
        mixer = AppVolumeMixer()
        # list_app_volumes
        list_msg = mixer.list_app_volumes()
        self.assertIsInstance(list_msg, str)

        set_msg = mixer.set_app_volume("chrome", 60)
        self.assertIn("chrome", set_msg.lower())

        mute_msg = mixer.mute_app("spotify", True)
        self.assertIn("spotify", mute_msg.lower())

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("uygulama seslerini listele")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "list_app_volumes")

    # -------------------------------------------------------------
    # Özellik 19: Git Depo Asistanı
    # -------------------------------------------------------------
    def test_06_git_assistant(self):
        ga = GitAssistant()
        # Git olmayan veya olan dizinde hata vermemeli
        status = ga.get_status()
        self.assertIsInstance(status, str)

        commits = ga.get_recent_commits(limit=3)
        self.assertIsInstance(commits, str)

        diff = ga.get_diff_summary()
        self.assertIsInstance(diff, str)

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("git durumu")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "get_git_status")

    # -------------------------------------------------------------
    # Özellik 27: Nöbetçi Modu (Hareket Algılama)
    # -------------------------------------------------------------
    def test_07_sentry_mode(self):
        sentry = SentryMode()
        # Başlat
        start_res = sentry.start_sentry()
        self.assertIn("Nöbetçi modu aktif edildi", start_res)
        self.assertTrue(sentry.is_active())

        # Durum kontrolü
        st = sentry.get_status()
        self.assertTrue(st["active"])

        # Durdur
        stop_res = sentry.stop_sentry()
        self.assertIn("Nöbetçi modu sonlandırıldı", stop_res)
        self.assertFalse(sentry.is_active())

        # Agent fast-intent entegrasyonu
        agent_res = self.agent.process_input("nöbetçi modunu başlat")
        self.assertEqual(agent_res["status"], "EXECUTED")
        self.assertEqual(agent_res["action"], "start_sentry")

    # -------------------------------------------------------------
    # Özellik 29: Akıllı Bütçe ve Harcama Takipçisi
    # -------------------------------------------------------------
    def test_08_expense_tracker(self):
        et = ExpenseTracker()
        # Harcama ekle
        add_res = et.add_expense(amount=120.50, category="yemek", note="Öğle yemeği")
        self.assertIn("120.50 TL", add_res)

        # Özet al
        summary = et.get_summary(period="bu_ay")
        self.assertIn("Harcama Özeti", summary)

        # Listele
        items = et.list_expenses(limit=5)
        self.assertGreaterEqual(len(items), 1)

        # Agent fast-intent entegrasyonu
        agent_res1 = self.agent.process_input("harcama ekle: 250 TL market")
        self.assertEqual(agent_res1["status"], "EXECUTED")
        self.assertEqual(agent_res1["action"], "add_expense")

        agent_res2 = self.agent.process_input("harcama özeti")
        self.assertEqual(agent_res2["status"], "EXECUTED")
        self.assertEqual(agent_res2["action"], "get_expense_summary")

    # -------------------------------------------------------------
    # Alert Bus ve HUD Durum Entegrasyonu
    # -------------------------------------------------------------
    def test_09_alert_bus_integration(self):
        alert_bus.push("Test uyarısı: Odak ihlali tespit edildi!", level="warning", source="test")
        due = self.agent.check_due_reminders()
        # device_changes listesinde görünmeli
        found = any("Test uyarısı" in change.get("text", "") for change in self.agent.device_changes)
        self.assertTrue(found, "Alert bus uyarısı device_changes listesine aktarılmalı")


if __name__ == "__main__":
    unittest.main()
