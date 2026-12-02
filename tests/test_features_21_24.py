import json
import os
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from core.guardrails import Guardrails
from tools.adaptive_speech import AdaptiveSpeechController, adaptive_speech
from tools.alert_bus import alert_bus
from tools.notification_center import NotificationCenter, notification_center


class _DummyLLM:
    active_backend = "gemini_mock"
    model = "gemini-3-flash-preview"

    def is_configured(self):
        return True

    def get_key_preview(self):
        return "AIza***"

    def chat(self, *args, **kwargs):
        return '{"action": "none", "params": {}, "reply": "Tamam efendim."}'


class TestFeatures21And24(unittest.TestCase):
    """Özellik #21 (Adaptif Konuşma) ve #24 (Bildirim Çekmecesi & Rahatsız Etme) testleri."""

    def setUp(self):
        notification_center.clear_all()
        notification_center.disable_dnd()
        notification_center.clear_all()
        adaptive_speech.set_enabled(True)
        self.agent = JarvisAgent(guardrails=Guardrails(), llm=_DummyLLM())

    def tearDown(self):
        notification_center.disable_dnd()
        notification_center.clear_all()
        adaptive_speech.set_enabled(True)

    def test_24_dnd_voice_activation_and_parsing(self):
        self.assertEqual(NotificationCenter.parse_dnd_command("rahatsız etme"), ("enable", None))
        self.assertEqual(NotificationCenter.parse_dnd_command("30 dakika rahatsız etme"), ("enable", 30))
        self.assertEqual(NotificationCenter.parse_dnd_command("2 saat rahatsız etme modunu aç"), ("enable", 120))
        self.assertEqual(NotificationCenter.parse_dnd_command("rahatsız etmeyi kapat"), ("disable", None))

        # Doğrudan "rahatsız etme" komutuyla otomatik aktifleşme
        res_on = self.agent.process_input("rahatsız etme")
        self.assertEqual(res_on.get("action"), "enable_dnd")
        self.assertTrue(notification_center.is_dnd_active())

        # Kapatma komutu
        res_off = self.agent.process_input("rahatsız etmeyi kapat")
        self.assertEqual(res_off.get("action"), "disable_dnd")
        self.assertFalse(notification_center.is_dnd_active())

        # Süreli DND
        res_timed = self.agent.process_input("15 dk rahatsız etme")
        self.assertEqual(res_timed.get("action"), "enable_dnd")
        snap = notification_center.get_snapshot()
        self.assertTrue(snap["dnd_enabled"])
        self.assertGreater(snap["dnd_remaining_sec"], 800)

    def test_24_alert_bus_to_drawer_and_proactive_dnd_suppression(self):
        from voice.audio_bridge import MarkVIIAudioBridge

        alert_bus.push(title="Test Alarmı", message="USB bellek takıldı.", level="warning", source="usb")
        alert_bus.pop_all()
        snap = notification_center.get_snapshot()
        self.assertGreaterEqual(snap["unread_count"], 1)
        self.assertTrue(any("USB bellek takıldı" in it["message"] for it in snap["items"]))

        notification_center.mark_all_read()
        self.assertEqual(notification_center.get_snapshot()["unread_count"], 0)

        bridge = MarkVIIAudioBridge()
        try:
            notification_center.enable_dnd()
            # DND açıkken proaktif uyarı konuşma kuyruğuna düşmemeli, çekmeceye gitmeli
            bridge.speak_text("Arka plan fiyat alarmı tetiklendi.", is_proactive=True)
            self.assertTrue(bridge._text_sentence_queue.empty())
            snap_after = notification_center.get_snapshot()
            self.assertTrue(any(it.get("source") == "dnd_suppressed" for it in snap_after["items"]))
        finally:
            bridge.cleanup()

    def test_21_adaptive_speech_context_and_queue_forwarding(self):
        ctrl = AdaptiveSpeechController()
        night_prof = ctrl.compute_profile("hava nasıl", hour=2, dnd_active=False)
        self.assertLess(night_prof["speed_multiplier"], 1.0)
        self.assertEqual(night_prof["mode_label"], "Gece Sakin")

        fast_prof = ctrl.compute_profile("saat kaç", hour=14, dnd_active=False)
        self.assertGreater(fast_prof["speed_multiplier"], 1.0)
        self.assertEqual(fast_prof["max_sentences"], 1)
        self.assertEqual(fast_prof["mode_label"], "Hızlı & Öz")

        detail_prof = ctrl.compute_profile(
            "kuantum bilgisayarların çalışma prensibini adım adım detaylı açıkla", hour=14, dnd_active=False
        )
        self.assertGreater(fast_prof["speed_multiplier"], 1.0)
        self.assertEqual(detail_prof["speed_multiplier"], 1.0)
        self.assertEqual(detail_prof["max_sentences"], 4)
        self.assertEqual(detail_prof["mode_label"], "Detaylı Analiz")

        # Agent + AudioBridge kuyruk aktarımı (gece saatlerinden bağımsız gündüz profiliyle doğrula)
        adaptive_speech.record_user_utterance("saat kaç", hour=14, dnd_active=False)
        from voice.audio_bridge import MarkVIIAudioBridge
        bridge = MarkVIIAudioBridge()
        try:
            bridge.speak_text("Saat on bir. Hava açık efendim.")
            item = bridge._text_sentence_queue.get_nowait()
            self.assertEqual(len(item), 4)
            self.assertGreater(item[3], 1.0)
        finally:
            bridge.cleanup()

        res_toggle = self.agent.process_input("adaptif konuşmayı kapat")
        self.assertEqual(res_toggle.get("action"), "toggle_adaptive_speech")
        self.assertFalse(adaptive_speech.get_status()["enabled"])

    def test_server_and_ui_endpoints(self):
        from http.server import ThreadingHTTPServer
        from server import JarvisHUDHandler

        test_port = 8799
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(("127.0.0.1", test_port), JarvisHUDHandler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{test_port}"
        try:
            # POST /api/notifications enable_dnd
            req = urllib.request.Request(
                f"{base}/api/notifications",
                data=json.dumps({"action": "enable_dnd", "duration_minutes": 20}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                d = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(d.get("dnd_enabled"))

            # GET /api/hud_sync
            with urllib.request.urlopen(f"{base}/api/hud_sync?last_event_id=0&last_msg_id=0", timeout=3) as resp:
                sync_d = json.loads(resp.read().decode("utf-8"))
                self.assertIn("notifications", sync_d)
                self.assertIn("adaptive_speech", sync_d)
                self.assertTrue(sync_d["notifications"]["dnd_enabled"])

            # POST /api/adaptive_speech
            req2 = urllib.request.Request(
                f"{base}/api/adaptive_speech",
                data=json.dumps({"enabled": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req2, timeout=3) as resp:
                d2 = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(d2["adaptive_speech"]["enabled"])
        finally:
            httpd.shutdown()
            httpd.server_close()

        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("notificationDrawer", html)
        self.assertIn("btnDndToggle", html)
        self.assertIn("hudAdaptiveSpeechBadge", html)
        self.assertNotIn("opacity-60 border-slate-500/40", html)

    def test_vision_full_read_hud_title_match_and_prefix_dedup(self):
        """Ekran analizinin tam okunmasını, MARK VII HUD başlığının tanınmasını ve çift önekin engellenmesini doğrular."""
        from tools.vision_and_clipboard import VisionAndClipboardAgent
        from voice.tts import TTSEngine

        vt = VisionAndClipboardAgent()
        # _find_jarvis_hud_hwnd helper'ı MARK VII HUD başlığını yakalamalı
        src_vc = (Path(__file__).resolve().parent.parent / "tools" / "vision_and_clipboard.py").read_text(encoding="utf-8")
        self.assertIn("J.A.R.V.I.S", src_vc)
        self.assertIn("find_hud_hwnd", src_vc)

        # Gemini metni zaten 'Ekranınızı inceledim' ile başlıyorsa ikinci kez eklenmemeli
        dummy_llm = MagicMock()
        dummy_llm.is_configured.return_value = True
        dummy_llm.analyze_image.return_value = (
            "Ekranınızı inceledim efendim, şu anda bir kod editörü açık. Üçüncü cümle de mevcuttur. Dördüncü cümle de var."
        )
        with patch.object(vt, "capture_screen_base64", return_value="fakeb64"):
            out = vt.analyze_screen("ekranıma bak", llm_client=dummy_llm)
        self.assertEqual(out.lower().count("ekranınızı inceledim"), 1)

        # TTSEngine.summarize_for_speech(full_read=True) tüm cümleleri okumalı
        summary_full = TTSEngine.summarize_for_speech(out, full_read=True)
        self.assertIn("Dördüncü cümle", summary_full)

        # agent.py artık ekran analizini '...detaylı analiz iletişim panelindedir' diye kesmemeli
        agent = JarvisAgent()
        agent.llm = _DummyLLM()
        agent.vision_clipboard.analyze_screen = MagicMock(return_value=out)
        res = agent._finalize_action_decision({"action": "analyze_screen", "params": {"prompt": "ekranıma bak"}, "reply": ""})
        self.assertTrue(res.get("full_read"))
        self.assertIn("Dördüncü cümle", res.get("reply", ""))
        self.assertNotIn("iletişim panelindedir", res.get("reply", ""))


if __name__ == "__main__":
    unittest.main()
