"""
tests/test_packages_1_to_4.py
Yol Haritası Kapsamındaki 4 Büyük Özellik Paketinin Kapsamlı Birim Testleri:
Paket 1: Proaktif Zeka, Kişilik Modları ve Sistem/Çalışma Bekçisi
Paket 2: Çift Yönlü Telegram Uzaktan Kontrol & Fotoğraf Köprüsü
Paket 3: Akademik STEM & KaTeX Matematik / Grafik Çözücü
Paket 4: Kripto Teknik Analiz (RSI-14, SMA-20, Sparkline)
"""

import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from tools.proactive_advisor import ProactiveAdvisor, proactive_advisor
from tools.messaging_agent import MessagingAgent
from tools.stem_solver import StemSolver, stem_solver
from tools.finance_manager import FinanceManager, finance_manager
from tools.alert_bus import alert_bus


class TestPackages1To4(unittest.TestCase):
    def setUp(self):
        alert_bus.pop_all()
        self.agent = JarvisAgent()

    # ==============================================================
    # PAKET 1: Proaktif Zeka & Kişilik Modları
    # ==============================================================
    def test_paket1_persona_modes_switching(self):
        """Kişilik modlarının başarıyla değiştirildiğini ve talimatların güncellendiğini doğrular."""
        advisor = ProactiveAdvisor()
        
        # 1. Askeri Mod
        res_askeri = advisor.set_persona("askeri")
        self.assertEqual(advisor.persona_mode, "askeri")
        self.assertIn("askeri", res_askeri.lower())
        prompt_askeri = advisor.get_persona_prompt_instruction()
        self.assertIn("ASKERİ", prompt_askeri)

        # 2. Gece Modu
        advisor.set_persona("gece")
        self.assertEqual(advisor.persona_mode, "gece")
        prompt_gece = advisor.get_persona_prompt_instruction()
        self.assertIn("GECE", prompt_gece)

        # 3. Akademik Mod
        advisor.set_persona("akademik")
        self.assertEqual(advisor.persona_mode, "akademik")
        prompt_akademik = advisor.get_persona_prompt_instruction()
        self.assertIn("AKADEMİK", prompt_akademik)
        self.assertIn("KaTeX", prompt_akademik)

        # 4. Centilmen Mod (Varsayılan)
        advisor.set_persona("centilmen")
        self.assertEqual(advisor.persona_mode, "centilmen")

    def test_paket1_proactive_hardware_triggers(self):
        """Aşırı donanım yükünde alert_bus'a proaktif uyarı itildiğini test eder."""
        mock_hw = MagicMock()
        mock_hw.get_snapshot.return_value = {
            "ram_percent": 94.0,
            "ram_used_gb": 30.0,
            "ram_total_gb": 32.0,
            "cpu_percent": 70.0,
            "gpu_temp_c": 86,
        }
        advisor = ProactiveAdvisor(hardware_monitor=mock_hw)
        advisor.proactive_enabled = True

        trigger = advisor.check_proactive_triggers()
        self.assertIsNotNone(trigger)
        self.assertEqual(trigger.get("type"), "hardware")

        alerts = alert_bus.pop_all()
        self.assertTrue(len(alerts) > 0)
        full_alert = (alerts[0].get("text", "") + alerts[0].get("title", "")).lower()
        self.assertTrue("ram" in full_alert or "bellek" in full_alert)

    def test_paket1_agent_persona_integration(self):
        """JarvisAgent komut çözümleyicisinin kişilik modu komutlarını çalıştırdığını doğrular."""
        res = self.agent.process_input("askeri moda geç")
        self.assertEqual(res["action"], "set_persona_mode")
        self.assertEqual(res["status"], "EXECUTED")
        self.assertEqual(self.agent.proactive_advisor.persona_mode, "askeri")

        res_stat = self.agent.process_input("kişilik durumu")
        self.assertEqual(res_stat["action"], "get_persona_mode")
        self.assertIn("askeri", res_stat["reply"].lower())

    # ==============================================================
    # PAKET 2: Çift Yönlü Telegram & Multimedya Köprüsü
    # ==============================================================
    def test_paket2_telegram_authorization(self):
        """Yetkisiz sohbetlerin filtrelendiğini doğrular."""
        msg_agent = MessagingAgent()
        with patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "12345678"}):
            self.assertTrue(msg_agent._is_authorized_chat("12345678"))
            self.assertFalse(msg_agent._is_authorized_chat("99999999"))

    def test_paket2_send_telegram_photo_validation(self):
        """send_telegram_photo fonksiyonunun geçersiz veri ve token durumunda güvenle False döndüğünü doğrular."""
        msg_agent = MessagingAgent()
        # Token tanımlı olmadığında doğrudan False dönmeli
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": ""}):
            self.assertFalse(msg_agent.send_telegram_photo(b"testbytes"))
            self.assertFalse(msg_agent.send_telegram_photo("non_existent_file.png"))

    def test_paket2_screen_and_webcam_base64_capture(self):
        """Ekran ve kamera yakalama fonksiyonlarının Base64 formatında geçerli veri ürettiğini test eder."""
        b64_screen = self.agent.vision_clipboard.capture_screen_base64()
        self.assertIsNotNone(b64_screen)
        self.assertTrue(len(b64_screen) > 10)

        b64_cam = self.agent.vision_clipboard.capture_webcam_base64()
        self.assertIsNotNone(b64_cam)
        self.assertTrue(len(b64_cam) > 10)

    # ==============================================================
    # PAKET 3: STEM & Akademik Matematik / KaTeX Çözücü
    # ==============================================================
    def test_paket3_math_derivative(self):
        """SymPy türev çözümünü, KaTeX çıktısını ve Türkçe fonetik okunuşunu test eder."""
        res = stem_solver.solve_math_expression("3x^2 + 5x türevi")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["operation"], "derivative")
        self.assertIn("6*x + 5", res["result_text"])
        self.assertIn("$$", res["reply"])
        self.assertIn("türevi", res["spoken_reply"].lower())
        self.assertIsNotNone(res["plot_data"])
        self.assertTrue(len(res["plot_data"]["points"]) > 10)

    def test_paket3_math_integral(self):
        """SymPy integral çözümünü ve KaTeX entegrasyon sabitini test eder."""
        res = stem_solver.solve_math_expression("sin(x) integrali")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["operation"], "integral")
        self.assertIn("cos", res["result_text"])
        self.assertIn("+ C", res["reply"])

    def test_paket3_math_equation_solve(self):
        """İkinci dereceden denklem kök bulma işlemini test eder."""
        res = stem_solver.solve_math_expression("x^2 - 9 = 0 denklemini çöz")
        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["operation"], "solve")
        self.assertIn("-3", res["result_text"])
        self.assertIn("3", res["result_text"])

    def test_paket3_plot_data_generation(self):
        """2B fonksiyon grafik noktalarının aralık ve sınır değerlerini doğrular."""
        plot = stem_solver.generate_function_plot_data("x**2", x_min=-5, x_max=5, points_count=20)
        self.assertIsNotNone(plot)
        self.assertEqual(plot["min_x"], -5)
        self.assertEqual(plot["max_x"], 5)
        self.assertEqual(len(plot["points"]), 20)
        # x = 0 noktasında y yaklaşık 0 olmalı
        mid_point = min(plot["points"], key=lambda p: abs(p["x"]))
        self.assertAlmostEqual(mid_point["y"], 0.0, delta=0.5)

    def test_paket3_agent_math_fast_intent(self):
        """JarvisAgent'ın matematik komutunu doğrudan yakalayıp grafik verisiyle birlikte döndüğünü doğrular."""
        res = self.agent.process_input("4x^3 türevi nedir")
        self.assertEqual(res["action"], "solve_math")
        self.assertEqual(res["status"], "EXECUTED")
        self.assertIn("12", res["reply"])
        self.assertIn("plot_data", res)

    # ==============================================================
    # PAKET 4: Kripto Teknik Analiz & Göstergeler
    # ==============================================================
    def test_paket4_technical_indicators_rsi_calculation(self):
        """Wilder's Smoothing RSI-14 hesaplama doğruluğunu test eder."""
        fm = FinanceManager()
        # Sürekli artan fiyat serisi (Aşırı Alım / RSI yüksek olmalı)
        uptrend = [100.0 + i * 2.0 for i in range(25)]
        ind_up = fm.calculate_technical_indicators(uptrend)
        self.assertTrue(ind_up["rsi_14"] > 70.0)
        self.assertIn("AŞIRI ALIM", ind_up["signal"])

        # Sürekli düşen fiyat serisi (Aşırı Satım / RSI düşük olmalı)
        downtrend = [200.0 - i * 3.0 for i in range(25)]
        ind_down = fm.calculate_technical_indicators(downtrend)
        self.assertTrue(ind_down["rsi_14"] < 30.0)
        self.assertIn("AŞIRI SATIM", ind_down["signal"])

    def test_paket4_sparkline_generation(self):
        """Mini sparkline koordinatlarının SVG aralığında (0-100) üretildiğini doğrular."""
        fm = FinanceManager()
        prices = [100.0, 105.0, 102.0, 110.0, 108.0, 115.0, 112.0, 120.0, 118.0, 125.0] * 3
        ind = fm.calculate_technical_indicators(prices)
        spark = ind["sparkline"]
        self.assertTrue(len(spark) >= 10)
        for pt in spark:
            self.assertTrue(0 <= pt["x"] <= 100)
            self.assertTrue(0 <= pt["y"] <= 100)

    def test_paket4_technical_analysis_report(self):
        """Teknik analiz raporunun eksiksiz veri döndürdüğünü test eder."""
        fm = FinanceManager()
        rep = fm.get_technical_analysis_report("BTC")
        self.assertEqual(rep["status"], "SUCCESS")
        self.assertEqual(rep["symbol"], "BTC")
        self.assertIn("indicators", rep)
        self.assertIn("rsi_14", rep["indicators"])
        self.assertIn("sma_20", rep["indicators"])
        self.assertIn("reply", rep)
        self.assertIn("spoken_reply", rep)

    def test_paket4_agent_technical_analysis_intent(self):
        """JarvisAgent'ın teknik analiz komutunu ve sesli çıktıyı başarıyla ürettiğini doğrular."""
        res = self.agent.process_input("BTC teknik analiz yap")
        self.assertEqual(res["action"], "get_technical_analysis")
        self.assertEqual(res["status"], "EXECUTED")
        self.assertIn("RSI", res["reply"])
        self.assertIn("technical_data", res)


if __name__ == "__main__":
    unittest.main()
