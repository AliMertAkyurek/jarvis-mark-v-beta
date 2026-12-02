"""
Jarvis Özellik 1 - 12 ve "Hey Jarvis" Uyandırma Kelimesi Doğrulama Test Paketi
(tests/test_features_1_to_12.py)
Neden: AGENTS.md yerel doğrulama kuralı gereği 1'den 12'ye kadar tüm özelliklerin
ve "Hey Jarvis" önek temizleyicisinin Guardrails ve JarvisAgent ile hatasız çalıştığını doğrular.
"""

import os
import sys
import unittest
from pathlib import Path

# Donanım yan etkilerini (gerçek oturum kilitleme, tarayıcı penceresi açma vb.) test sırasında izole et
os.environ["JARVIS_TEST_MODE"] = "1"

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.guardrails import Guardrails, ActionStatus
from core.agent import JarvisAgent


class TestFeatures1To12(unittest.TestCase):
    def setUp(self):
        self.guardrails = Guardrails()
        self.agent = JarvisAgent(guardrails=self.guardrails)

    def test_01_volume_and_brightness(self):
        """Özellik 1: Ses seviyesi ve ekran parlaklığı kontrolü."""
        res_vol = self.agent.process_input("Hey Jarvis sesi %40 yap")
        self.assertEqual(res_vol["status"], "EXECUTED")
        self.assertEqual(res_vol["action"], "set_volume")
        self.assertIn("40", res_vol["reply"])

        res_bri = self.agent.process_input("Ekran parlaklığını %75 yap")
        self.assertEqual(res_bri["status"], "EXECUTED")
        self.assertEqual(res_bri["action"], "set_brightness")
        self.assertIn("75", res_bri["reply"])

    def test_02_window_and_app_management(self):
        """Özellik 2: Gelişmiş uygulama ve pencere yönetimi."""
        res_min = self.agent.process_input("Tüm pencereleri küçült")
        self.assertEqual(res_min["status"], "EXECUTED")
        self.assertEqual(res_min["action"], "manage_windows")

        res_list = self.agent.process_input("Açık pencereleri listele")
        self.assertEqual(res_list["status"], "EXECUTED")
        self.assertEqual(res_list["action"], "manage_windows")

        res_app = self.agent.process_input("VS Code başlat")
        self.assertEqual(res_app["status"], "EXECUTED")
        self.assertEqual(res_app["action"], "open_app")

    def test_03_media_player_control(self):
        """Özellik 3: Medya oynatıcı kontrolleri (Durdur / Sonraki / Önceki)."""
        res_pause = self.agent.process_input("Müziği durdur")
        self.assertEqual(res_pause["status"], "EXECUTED")
        self.assertEqual(res_pause["action"], "control_media")

        res_next = self.agent.process_input("Sonraki şarkıya geç")
        self.assertEqual(res_next["status"], "EXECUTED")
        self.assertEqual(res_next["action"], "control_media")
        self.assertIn("Sonraki", res_next["reply"])

    def test_04_power_and_session_management_confirm_required(self):
        """Özellik 4: Güç ve oturum yönetiminin onay gerektirmesi (CONFIRM_REQUIRED)."""
        res_lock = self.agent.process_input("Bilgisayarı kilitle")
        self.assertEqual(res_lock["status"], "CONFIRM_REQUIRED")
        self.assertEqual(res_lock["action"], "lock_pc")

        # Kullanıcı onayladığında çalışmalı
        res_confirmed = self.agent.confirm_pending(True)
        self.assertEqual(res_confirmed["status"], "EXECUTED")
        self.assertIn("kilitlendi", res_confirmed["reply"])

        res_sleep = self.agent.process_input("Bilgisayarı uyku moduna al")
        self.assertEqual(res_sleep["status"], "CONFIRM_REQUIRED")
        self.assertEqual(res_sleep["action"], "sleep_pc")

    def test_05_system_performance_top_processes(self):
        """Özellik 5: Bilgisayarı en çok yoran uygulamaların raporlanması."""
        res_top = self.agent.process_input("Bilgisayarı şu an en çok hangi uygulama yoruyor?")
        self.assertEqual(res_top["status"], "EXECUTED")
        self.assertEqual(res_top["action"], "get_top_processes")
        self.assertIn("megabayt", res_top["reply"])

    def test_06_screen_capture_and_vision_analysis(self):
        """Özellik 6: Ekran görüntüsü alıp analiz etme ('Ekrana Bak')."""
        res_scr = self.agent.process_input("Jarvis ekranımda ne görüyorsun?")
        self.assertEqual(res_scr["status"], "EXECUTED")
        self.assertEqual(res_scr["action"], "analyze_screen")

    def test_07_webcam_vision_assistant(self):
        """Özellik 7: Web kamerası ile görsel asistan."""
        res_cam = self.agent.process_input("Kameradan bak elimdeki nesne ne?")
        self.assertEqual(res_cam["status"], "EXECUTED")
        self.assertEqual(res_cam["action"], "analyze_webcam")

    def test_08_smart_clipboard_assistant(self):
        """Özellik 8: Akıllı Pano (Clipboard) asistanı."""
        res_clip = self.agent.process_input("Kopyaladığım metni özetle")
        self.assertEqual(res_clip["status"], "EXECUTED")
        self.assertEqual(res_clip["action"], "analyze_clipboard")

    def test_09_youtube_and_google_auto_search(self):
        """Özellik 9: YouTube ve Google üzerinde otomatik arama ve oynatma."""
        res_yt = self.agent.process_input("YouTube'da Barış Özcan aç")
        self.assertEqual(res_yt["status"], "EXECUTED")
        self.assertEqual(res_yt["action"], "play_or_search_web")
        self.assertIn("YouTube", res_yt["reply"])

        res_gg = self.agent.process_input("Google'da Python dokümantasyonu ara")
        self.assertEqual(res_gg["status"], "EXECUTED")
        self.assertEqual(res_gg["action"], "play_or_search_web")
        self.assertIn("Google", res_gg["reply"])

    def test_10_live_market_rates(self):
        """Özellik 10: Canlı döviz, altın ve kripto takibi."""
        res_fx = self.agent.process_input("Hey Jarvis dolar kaç TL?")
        self.assertEqual(res_fx["status"], "EXECUTED")
        self.assertEqual(res_fx["action"], "get_market_rates")
        self.assertIn("Dolar", res_fx["reply"])

    def test_11_news_briefing_rss(self):
        """Özellik 11: Güncel haber brifingi."""
        res_news = self.agent.process_input("Gündemde neler var?")
        self.assertEqual(res_news["status"], "EXECUTED")
        self.assertEqual(res_news["action"], "get_news_briefing")

    def test_12_wikipedia_research_agent(self):
        """Özellik 12: Wikipedia ve canlı web araştırma ajanı."""
        res_wiki = self.agent.process_input("Mustafa Kemal Atatürk kimdir?")
        self.assertEqual(res_wiki["status"], "EXECUTED")
        self.assertEqual(res_wiki["action"], "research_topic")


if __name__ == "__main__":
    unittest.main()
