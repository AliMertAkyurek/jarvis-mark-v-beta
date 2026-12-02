"""
Yeni Özellikler (2, 19, 26, 29) ve Sistem Tepsisi / Başlangıç Test Paketi
(tests/test_new_batch_features_2_19_26_29_tray.py)
"""

import os
import unittest
from pathlib import Path

# Test izolasyonu
os.environ["JARVIS_TEST_MODE"] = "1"

from tools.startup_manager import StartupManager
from tools.multi_monitor_manager import MultiMonitorManager
from tools.decision_maker import DecisionMaker
from tools.snooping_detector import SnoopingDetector
from tools.tray_manager import TrayManager
from core.agent import JarvisAgent
from core.guardrails import Guardrails


class TestNewBatchFeatures(unittest.TestCase):
    def setUp(self):
        self.guardrails = Guardrails()
        self.agent = JarvisAgent(guardrails=self.guardrails)

    # 1. Başlangıç Yöneticisi Testleri
    def test_startup_manager(self):
        sm = StartupManager()
        cmd = sm._get_target_command()
        self.assertTrue(len(cmd) > 0)
        report = sm.get_status_report()
        self.assertIn("J.A.R.V.I.S.", report)

    # 2. Çoklu Monitör Yöneticisi Testleri (Özellik 2)
    def test_multi_monitor_manager(self):
        mm = MultiMonitorManager()
        mons = mm.get_connected_monitors()
        self.assertIsInstance(mons, list)
        self.assertGreaterEqual(len(mons), 1)

        first = mons[0]
        self.assertTrue(first["width"] > 0)
        self.assertTrue(first["height"] > 0)

        res = mm.list_monitors()
        self.assertTrue(res["success"])
        self.assertIn("ekran tespit edildi", res["message"])

        # Geçersiz monitör indeksi kontrolü
        invalid_res = mm.move_window_to_monitor(target_monitor_index=99)
        self.assertFalse(invalid_res["success"])
        self.assertIn("bulunamadı", invalid_res["message"])

    # 3. Akıllı Karar Verici & Kura Asistanı Testleri (Özellik 19)
    def test_decision_maker_coin_flip(self):
        dm = DecisionMaker()
        res = dm.flip_coin()
        self.assertTrue(res["success"])
        self.assertIn(res["result"], ["Yazı", "Tura"])
        self.assertIn(res["result"], res["message"])

    def test_decision_maker_pick_option(self):
        dm = DecisionMaker()
        opts = ["Pizza", "Makarna", "Burger"]
        res = dm.pick_random_option(opts)
        self.assertTrue(res["success"])
        self.assertIn(res["choice"], opts)

        empty_res = dm.pick_random_option([])
        self.assertFalse(empty_res["success"])

    def test_decision_maker_random_number(self):
        dm = DecisionMaker()
        res = dm.pick_random_number(10, 20)
        self.assertTrue(res["success"])
        self.assertGreaterEqual(res["value"], 10)
        self.assertLessEqual(res["value"], 20)

    def test_decision_maker_analysis(self):
        dm = DecisionMaker()
        res = dm.analyze_decision("Python", "Rust", context="Web projesi")
        self.assertTrue(res["success"])
        self.assertIn("Python", res["message"])
        self.assertIn("Rust", res["message"])

    # 4. Casus Donanım & Meraklı Göz Uyarısı Testleri (Özellik 26)
    def test_snooping_detector(self):
        sd = SnoopingDetector()
        res = sd.check_hardware_snooping()
        self.assertTrue(res["success"])
        self.assertIn("webcam_active", res)
        self.assertIn("microphone_active", res)
        self.assertIsInstance(res["webcam_apps"], list)
        self.assertIsInstance(res["microphone_apps"], list)

    # 5. Sistem Tepsisi (Tray) Nesnesi
    def test_tray_manager_menu(self):
        tm = TrayManager()
        menu = tm._build_menu()
        self.assertIsNotNone(menu)

    # 6. Hızlı Niyet Yönlendirici (0ms Fast Intent Routing) Testleri
    def test_fast_intent_multi_monitor(self):
        # Monitör listeleme
        dec1 = self.agent._fast_detect_intent("monitörleri listele")
        self.assertIsNotNone(dec1)
        self.assertEqual(dec1["action"], "list_monitors")

        # İkinci ekrana taşı
        dec2 = self.agent._fast_detect_intent("bu pencereyi 2. ekrana taşı")
        self.assertIsNotNone(dec2)
        self.assertEqual(dec2["action"], "move_window_to_monitor")
        self.assertEqual(dec2["params"]["monitor"], 2)

    def test_fast_intent_decision_maker(self):
        # Yazı tura
        dec_coin = self.agent._fast_detect_intent("yazı tura at")
        self.assertIsNotNone(dec_coin)
        self.assertEqual(dec_coin["action"], "flip_coin")

        # Kura çekme
        dec_kura = self.agent._fast_detect_intent("kura çek: lahmacun, pide, kebap")
        self.assertIsNotNone(dec_kura)
        self.assertEqual(dec_kura["action"], "pick_decision_option")
        self.assertEqual(len(dec_kura["params"]["options"]), 3)

        # Karar analizi
        dec_ana = self.agent._fast_detect_intent("karar ver: python mı yoksa rust mı?")
        self.assertIsNotNone(dec_ana)
        self.assertEqual(dec_ana["action"], "analyze_decision")
        self.assertIn("python", dec_ana["params"]["option_a"].lower())

    def test_fast_intent_snooping(self):
        dec_snoop = self.agent._fast_detect_intent("kameramı kullanan var mı?")
        self.assertIsNotNone(dec_snoop)
        self.assertEqual(dec_snoop["action"], "check_hardware_snooping")

    def test_fast_intent_matrix(self):
        dec_mat_on = self.agent._fast_detect_intent("matrix modunu aç")
        self.assertIsNotNone(dec_mat_on)
        self.assertEqual(dec_mat_on["action"], "set_matrix_mode")
        self.assertTrue(dec_mat_on["params"]["enabled"])

        dec_mat_off = self.agent._fast_detect_intent("matrix modunu kapat")
        self.assertIsNotNone(dec_mat_off)
        self.assertEqual(dec_mat_off["action"], "set_matrix_mode")
        self.assertFalse(dec_mat_off["params"]["enabled"])

    def test_fast_intent_startup(self):
        dec_start = self.agent._fast_detect_intent("başlangıçta çalışmayı aç")
        self.assertIsNotNone(dec_start)
        self.assertEqual(dec_start["action"], "set_startup")
        self.assertTrue(dec_start["params"]["enabled"])

        dec_status = self.agent._fast_detect_intent("başlangıç durumu nedir")
        self.assertIsNotNone(dec_status)
        self.assertEqual(dec_status["action"], "get_startup_status")

    # 7. Eylem İcrası (Execution) Testleri
    def test_execute_actions(self):
        # Monitör listele
        res1 = self.agent.process_input("monitörleri listele")
        self.assertEqual(res1["status"], "EXECUTED")
        self.assertIn("ekran tespit edildi", res1["reply"])

        # Yazı tura
        res2 = self.agent.process_input("yazı tura at")
        self.assertEqual(res2["status"], "EXECUTED")
        self.assertTrue("Yazı" in res2["reply"] or "Tura" in res2["reply"])

        # Matrix aç/kapa
        res3 = self.agent.process_input("matrix modunu aç")
        self.assertEqual(res3["status"], "EXECUTED")
        self.assertTrue(self.agent.matrix_mode)

        res4 = self.agent.process_input("matrix modunu kapat")
        self.assertEqual(res4["status"], "EXECUTED")
        self.assertFalse(self.agent.matrix_mode)


if __name__ == "__main__":
    unittest.main()
