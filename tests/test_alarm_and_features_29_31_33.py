"""
Özellik 17 (Saatlik ve Süreli Alarm Düzeltmesi) ve Özellik 29, 31, 33 Birim Testleri
(tests/test_alarm_and_features_29_31_33.py)
"""

import os
import unittest

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent


class TestAlarmAndFeatures29To33(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = JarvisAgent()

    def test_01_clock_time_alarms(self):
        """'saat 9 a alarm kur', 'saat 09:30'a alarm kur', 'saat 9 buçuğa alarm kur' testleri."""
        res1 = self.agent.process_input("saat 9 a alarm kur")
        self.assertEqual(res1["status"], "EXECUTED")
        self.assertEqual(res1["action"], "set_alarm_at_time")
        self.assertIn("alarmınız kuruldu efendim", res1["reply"])

        res2 = self.agent.process_input("saat 09:30'a alarm kur")
        self.assertEqual(res2["status"], "EXECUTED")
        self.assertEqual(res2["action"], "set_alarm_at_time")
        self.assertIn("09:30", res2["reply"])

        res3 = self.agent.process_input("saat 9 buçuğa alarm kur")
        self.assertEqual(res3["status"], "EXECUTED")
        self.assertEqual(res3["action"], "set_alarm_at_time")
        self.assertIn(":30", res3["reply"])

    def test_02_relative_duration_alarms(self):
        """'2 saat sonraya alarm kur', 'yarım saat sonraya alarm kur', '10 dakika sonra fırını kapat' testleri."""
        res1 = self.agent.process_input("2 saat sonraya alarm kur")
        self.assertEqual(res1["status"], "EXECUTED")
        self.assertEqual(res1["action"], "set_reminder")
        self.assertIn("2 saat sonra", res1["reply"])

        res2 = self.agent.process_input("yarım saat sonraya alarm kur")
        self.assertEqual(res2["status"], "EXECUTED")
        self.assertEqual(res2["action"], "set_reminder")
        self.assertIn("30 dakika sonra", res2["reply"])

        res3 = self.agent.process_input("10 dakika sonra fırını kapat diye hatırlat")
        self.assertEqual(res3["status"], "EXECUTED")
        self.assertEqual(res3["action"], "set_reminder")
        self.assertIn("fırını kapat", res3["reply"])

        res_list = self.agent.process_input("kurulu alarmlar")
        self.assertEqual(res_list["action"], "list_reminders")

        res_cancel = self.agent.process_input("alarmları iptal et")
        self.assertEqual(res_cancel["action"], "cancel_reminders")
        self.assertIn("iptal edildi", res_cancel["reply"])

    def test_03_feature_29_pomodoro_coach(self):
        """Özellik 29: Pomodoro başlatma, durum sorgulama, mola ve durdurma testleri."""
        self.agent.pomodoro_coach.stop_pomodoro()
        r_start = self.agent.process_input("Pomodoro başlat")
        self.assertEqual(r_start["status"], "EXECUTED")
        self.assertEqual(r_start["action"], "start_pomodoro")
        self.assertIn("25 dakika", r_start["reply"])

        r_status = self.agent.process_input("Pomodoro durumu")
        self.assertEqual(r_status["action"], "get_pomodoro_status")
        self.assertIn("devam ediyor", r_status["reply"])

        r_break = self.agent.process_input("5 dakika pomodoro molası başlat")
        self.assertEqual(r_break["action"], "start_break")
        self.assertIn("molası başlatıldı", r_break["reply"])

        r_stop = self.agent.process_input("Pomodoro durdur")
        self.assertEqual(r_stop["action"], "stop_pomodoro")
        self.assertIn("sonlandırıldı", r_stop["reply"])

    def test_04_feature_31_hud_theme_switcher(self):
        """Özellik 31: Iron Man HUD Tema Değiştirici (Hulkbuster, Stealth, Classic) testleri."""
        r_hulk = self.agent.process_input("Hulkbuster moduna geç")
        self.assertEqual(r_hulk["action"], "set_hud_theme")
        self.assertEqual(r_hulk.get("theme"), "hulkbuster")

        r_stealth = self.agent.process_input("Stealth moduna geç")
        self.assertEqual(r_stealth["action"], "set_hud_theme")
        self.assertEqual(r_stealth.get("theme"), "stealth")

        r_classic = self.agent.process_input("Klasik temaya geç")
        self.assertEqual(r_classic["action"], "set_hud_theme")
        self.assertEqual(r_classic.get("theme"), "classic")

    def test_05_feature_33_custom_voice_shortcuts(self):
        """Özellik 33: Kişisel Kısayol / Özel Komut ekleme, çalıştırma, listeleme ve silme testleri."""
        r_add = self.agent.process_input(
            "Özel komut ekle: yayın modu dediğimde sesi 65 yap ve parlaklığı 85 yap"
        )
        self.assertEqual(r_add["action"], "add_custom_shortcut")
        self.assertIn("yayın modu", r_add["reply"])

        r_run = self.agent.process_input("yayın modu")
        self.assertEqual(r_run["action"], "run_custom_shortcut")
        self.assertIn("65", r_run["reply"])
        self.assertIn("85", r_run["reply"])

        r_list = self.agent.process_input("Özel komutları listele")
        self.assertEqual(r_list["action"], "list_custom_shortcuts")
        self.assertIn("yayın modu", r_list["reply"])

        r_del = self.agent.process_input("yayın modu kısayolunu sil")
        self.assertEqual(r_del["action"], "remove_custom_shortcut")
        self.assertIn("silindi", r_del["reply"])


if __name__ == "__main__":
    unittest.main()
