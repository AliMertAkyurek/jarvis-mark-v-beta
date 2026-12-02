import base64
import datetime
import json
import os
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from core.guardrails import Guardrails
from tools.daily_debrief_scorer import daily_debrief_scorer
from tools.meeting_scribe import MeetingScribe, meeting_scribe
from tools.messaging_agent import MessagingAgent
from tools.notification_center import notification_center
from tools.screen_time_tracker import ScreenTimeTracker, screen_time_tracker
from tools.voice_security import VoiceIdentityGuard, voice_security_guard
from tools.web_price_watcher import WebPriceWatcher, web_price_watcher
from tools.workspace_orchestrator import WorkspaceOrchestrator, workspace_orchestrator
from voice.audio_bridge import MarkVIIAudioBridge


class _DummyLLM:
    active_backend = "gemini_mock"
    model = "gemini-3-flash-preview"

    def is_configured(self):
        return False

    def get_key_preview(self):
        return ""

    def chat(self, *args, **kwargs):
        return '{"action": "none", "params": {}, "reply": "Tamam efendim."}'


class TestWave8Features(unittest.TestCase):
    """Wave 8 (#3, #5, #6, #7, #8, #9, #10) uçtan uca birim ve entegrasyon testleri."""

    def setUp(self):
        voice_security_guard.set_enabled(False)
        voice_security_guard.set_passphrase("stark onay")
        notification_center.disable_dnd()
        for w in list(web_price_watcher.list_watches()):
            web_price_watcher.remove_watch(w["id"])
        self.agent = JarvisAgent(guardrails=Guardrails(), llm=_DummyLLM())

    def tearDown(self):
        voice_security_guard.set_enabled(False)
        notification_center.disable_dnd()
        for w in list(web_price_watcher.list_watches()):
            web_price_watcher.remove_watch(w["id"])

    def test_01_meeting_scribe_session_summary_and_tasks(self):
        """#3 Ders & Toplantı Yazmanı başlatma, segment ekleme, anahtar kavram/görev çıkarma ve niyet yönlendirme."""
        res_start = self.agent.process_input("toplantı kaydını başlat")
        self.assertEqual(res_start.get("action"), "start_meeting_scribe")
        self.assertTrue(meeting_scribe.get_status()["active"])

        meeting_scribe.add_transcript_segment("Bugün Fourier dönüşümü ve sinyal işleme mimarisi üzerinde durduk.", speaker="Hoca")
        meeting_scribe.add_transcript_segment("Ödev olarak yarın saat 14:00 kadar laboratuvar raporu teslim edilecek.", speaker="Hoca")
        meeting_scribe.add_transcript_segment("Ayrıca sistem entegrasyonu testlerini kontrol etmemiz gerekiyor.", speaker="Ekip")

        res_stop = self.agent.process_input("toplantıyı özetle")
        self.assertEqual(res_stop.get("action"), "stop_meeting_scribe")
        self.assertFalse(meeting_scribe.get_status()["active"])
        summary_data = res_stop.get("meeting_summary")
        self.assertIsNotNone(summary_data)
        self.assertEqual(summary_data["segment_count"], 3)
        self.assertGreaterEqual(len(summary_data["action_items"]), 2)
        self.assertGreaterEqual(len(summary_data["key_concepts"]), 1)
        self.assertGreaterEqual(len(summary_data["created_tasks"]), 1)

        res_list = self.agent.process_input("toplantı notlarım")
        self.assertEqual(res_list.get("action"), "list_meeting_notes")
        self.assertGreaterEqual(len(meeting_scribe.list_sessions()), 1)

    def test_02_barge_in_phrases_and_voice_security_guard(self):
        """#5 Konuşurken söz kesme (Barge-In) ve hassas işlemlerde sesli/parolalı kimlik kilidi."""
        self.assertTrue(MarkVIIAudioBridge.is_barge_in_phrase("dur"))
        self.assertTrue(MarkVIIAudioBridge.is_barge_in_phrase("Jarvis bekle"))
        self.assertTrue(MarkVIIAudioBridge.is_barge_in_phrase("dur saat kaç"))
        self.assertFalse(MarkVIIAudioBridge.is_barge_in_phrase("hava durumu nasıl"))

        dispatched = []
        bridge = MarkVIIAudioBridge(on_voice_command=lambda txt: dispatched.append(txt))
        bridge.tts_enabled = False
        try:
            bridge._is_playing_audio = True
            self.assertTrue(bridge._handle_barge_in_text("dur saat kaç"))
            time.sleep(0.15)
            self.assertFalse(bridge._is_playing_audio)
            self.assertEqual(dispatched, ["saat kaç"])
        finally:
            bridge.cleanup()

        # Ses izi (FFT) + parola kimlik kilidi doğrulaması
        sr = 16000
        t = np.linspace(0, 0.5, int(sr * 0.5), endpoint=False, dtype=np.float32)
        user_sig = (0.4 * np.sin(2 * np.pi * 165.0 * t) + 0.15 * np.sin(2 * np.pi * 330.0 * t)).astype(np.float32)
        other_sig = (0.4 * np.sin(2 * np.pi * 1450.0 * t)).astype(np.float32)

        guard = VoiceIdentityGuard()
        enroll_res = guard.enroll_voiceprint(user_sig, sr=sr)
        self.assertTrue(enroll_res["success"])
        ok_self, sim_self = guard.verify_voiceprint(user_sig, sr=sr)
        ok_other, sim_other = guard.verify_voiceprint(other_sig, sr=sr)
        self.assertTrue(ok_self)
        self.assertFalse(ok_other)
        self.assertGreater(sim_self, sim_other)

        # Agent üzerinden kimlik kilidi kapalıyken standart onay, açıkken parola zorunluluğu
        self.assertEqual(self.agent.process_input("kimlik kilidini aç").get("action"), "toggle_voice_security")
        self.assertTrue(voice_security_guard.is_enabled())
        self.agent.process_input("güvenlik parolamı mavi ışık yap")

        pend = self.agent.process_input("bilgisayarı kilitle")
        self.assertEqual(pend.get("status"), "CONFIRM_REQUIRED")

        denied = self.agent.confirm_pending(approved=True, security_passphrase="yanlış parola")
        self.assertEqual(denied.get("status"), "AUTH_REQUIRED")
        self.assertIsNotNone(self.agent.pending_action)

        # Doğru parolayla onay gerçekleşmeli (test modunda mock power_action ile)
        with patch.object(self.agent.tools, "power_action", return_value="Kilitlendi (Test)"):
            ok_exec = self.agent.process_input("mavi ışık")
        self.assertEqual(ok_exec.get("status"), "EXECUTED")
        self.assertEqual(ok_exec.get("action"), "lock_pc")

    def test_03_workspace_orchestrator_profiles_and_routing(self):
        """#6 Tek komutla Kodlama/Ders/Film çalışma alanı profilleri ve 'çalışma modunu başlat' uyumluluğu."""
        res_code = self.agent.process_input("kodlama moduna geç")
        self.assertEqual(res_code.get("action"), "activate_workspace_profile")
        self.assertEqual(res_code.get("workspace_profile", {}).get("key"), "kodlama")
        self.assertTrue(notification_center.is_dnd_active())

        res_film = self.agent.process_input("film modunu aç")
        self.assertEqual(res_film.get("action"), "activate_workspace_profile")
        self.assertEqual(res_film.get("workspace_profile", {}).get("key"), "film")
        self.assertEqual(self.agent.customization_manager.get_current_theme(), "stealth")

        # Mevcut macro_runner "çalışma modunu başlat" komutu bozulmamalı
        macro_dec = self.agent._fast_detect_intent("çalışma modunu başlat")
        self.assertIsNotNone(macro_dec)
        self.assertEqual(macro_dec.get("action"), "run_macro")

    def test_04_telegram_inline_panel_and_callback_queries(self):
        """#7 Gelişmiş Telegram satır içi kontrol paneli ve güvenli callback_query işleme."""
        panel = MessagingAgent.build_inline_control_panel()
        self.assertIn("inline_keyboard", panel)
        cb_datas = [btn["callback_data"] for row in panel["inline_keyboard"] for btn in row]
        self.assertIn("cb:screen", cb_datas)
        self.assertIn("cb:status", cb_datas)
        self.assertIn("cb:media_toggle", cb_datas)
        self.assertIn("cb:lock_confirm", cb_datas)

        msg_agent = MessagingAgent()
        with patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "999111"}), patch("tools.messaging_agent.requests.post") as mock_post:
            # Yetkisiz chat_id reddedilmeli
            forbid_res = msg_agent.handle_callback_query(
                {"id": "q1", "data": "cb:status", "message": {"chat": {"id": "777000"}}},
                self.agent,
                "fake-token",
            )
            self.assertEqual(forbid_res["status"], "FORBIDDEN")

            # Yetkili chat_id için durum ve medya kontrolü çalışmalı
            ok_status = msg_agent.handle_callback_query(
                {"id": "q2", "data": "cb:status", "message": {"chat": {"id": "999111"}}},
                self.agent,
                "fake-token",
            )
            self.assertEqual(ok_status["status"], "OK")
            self.assertIn("Ekran Süresi", ok_status["reply"])

            with patch.object(self.agent.tools, "control_media", return_value="Medya duraklatıldı"):
                ok_media = msg_agent.handle_callback_query(
                    {"id": "q3", "data": "cb:media_toggle", "message": {"chat": {"id": "999111"}}},
                    self.agent,
                    "fake-token",
                )
            self.assertEqual(ok_media["status"], "OK")
            self.assertIn("Medya", ok_media["reply"])
            self.assertGreaterEqual(mock_post.call_count, 3)

        # Niyet yönlendirme doğrulaması
        tg_res = self.agent.process_input("telegram kontrol panelini gönder")
        self.assertEqual(tg_res.get("action"), "send_telegram_control_panel")

    def test_05_screen_time_tracker_and_debrief_integration(self):
        """#8 Ekran süresi kategorilendirme, özet raporu ve günlük verimlilik karnesi entegrasyonu."""
        today_iso = datetime.date.today().isoformat()
        screen_time_tracker.record_sample("Code.exe", "agent.py - Visual Studio Code", elapsed_sec=1800, date_iso=today_iso)
        screen_time_tracker.record_sample("chrome.exe", "Python Docs - Google Chrome", elapsed_sec=600, date_iso=today_iso)
        screen_time_tracker.record_sample("Spotify.exe", "Spotify Free", elapsed_sec=300, date_iso=today_iso)

        summary = screen_time_tracker.get_daily_summary(today_iso)
        self.assertGreaterEqual(summary["total_minutes"], 45.0)
        self.assertEqual(summary["top_app"], "Code.exe")
        self.assertIn("Kodlama / IDE", summary["categories"])
        self.assertGreater(summary["focus_ratio_pct"], 50.0)

        debrief = daily_debrief_scorer.get_daily_debrief()
        self.assertIn("screen_time", debrief["breakdown"])
        self.assertGreaterEqual(debrief["breakdown"]["screen_time"]["total_minutes"], 45.0)
        self.assertIn("Ekran Süresi", debrief["formatted_summary"])

        res_rep = self.agent.process_input("ekran sürem")
        self.assertEqual(res_rep.get("action"), "get_screen_time_report")
        self.assertIsNotNone(res_rep.get("screen_time_report"))

    def test_06_web_price_watcher_html_price_and_hash_changes(self):
        """#9 Ürün fiyat düşüşü ve sayfa değişimi algılama + niyet yönlendirme."""
        html_json_ld = '<html><head><script type="application/ld+json">{"@type":"Product","offers":{"price":"1499.90"}}</script></head><body><h1>Kulaklık</h1></body></html>'
        html_tr_text = "<html><body><div>Yeni Kampanya Fiyatı: 2.349,50 TL</div></body></html>"
        html_changed = "<html><body><div>Sınav Sonuçları Açıklandı!</div></body></html>"

        self.assertEqual(WebPriceWatcher.extract_price_from_html(html_json_ld), 1499.90)
        self.assertEqual(WebPriceWatcher.extract_price_from_html(html_tr_text), 2349.50)

        w_price = web_price_watcher.add_watch("https://ornek.com/urun", label="Kulaklık", target_price=1600.0)
        chk1 = web_price_watcher.check_single_watch(w_price, html_override=html_json_ld)
        self.assertTrue(chk1["triggered"])
        self.assertIn("Fiyat hedefe düştü", chk1["trigger_reason"])

        w_page = web_price_watcher.add_watch("https://ornek.com/duyuru", label="Duyuru", mode="change")
        first_chk = web_price_watcher.check_single_watch(w_page, html_override=html_tr_text)
        self.assertFalse(first_chk["triggered"])
        second_chk = web_price_watcher.check_single_watch(first_chk, html_override=html_changed)
        self.assertTrue(second_chk["triggered"])
        self.assertIn("Sayfa içeriği değişti", second_chk["trigger_reason"])

        res_add = self.agent.process_input("https://ornek.com/mouse fiyat 950 TL altına düşünce takip et")
        self.assertEqual(res_add.get("action"), "add_web_watch")
        res_list = self.agent.process_input("fiyat takiplerim")
        self.assertEqual(res_list.get("action"), "list_web_watches")

    def test_07_hud_upload_analysis_live_transcript_and_dom_hooks(self):
        """#10 HUD sürükle-bırak dosya analizi uç noktası, canlı mikrofon altyazısı ve DOM bileşenleri."""
        from server import JarvisHUDHandler, audio_bridge

        # Canlı transkript zamanlayıcı & hud_sync veri yapısı
        audio_bridge.set_live_transcript("hava durumu nasıl", status="final")
        upd = audio_bridge.get_updates_since(0, 0)
        self.assertIn("live_transcript", upd)
        self.assertEqual(upd["live_transcript"]["text"], "hava durumu nasıl")
        self.assertIn("barge_in_enabled", upd)

        # /api/analyze_upload ve Wave 8 REST API uç noktaları
        import server as _srv
        test_port = 8799
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(("127.0.0.1", test_port), JarvisHUDHandler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            sample_code = "def fibonacci(n):\n    return n if n < 2 else fibonacci(n-1) + fibonacci(n-2)\n"
            req = urllib.request.Request(
                f"http://127.0.0.1:{test_port}/api/analyze_upload",
                data=json.dumps({
                    "filename": "fib.py",
                    "mime_type": "text/x-python",
                    "content_base64": base64.b64encode(sample_code.encode("utf-8")).decode("ascii"),
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with patch.object(_srv.agent, "llm", _DummyLLM()):
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["status"], "OK")
                    self.assertEqual(data["filename"], "fib.py")
                    self.assertIn("fibonacci", data["reply"])

            with urllib.request.urlopen(f"http://127.0.0.1:{test_port}/api/workspaces", timeout=4) as resp_ws:
                ws_data = json.loads(resp_ws.read().decode("utf-8"))
                self.assertEqual(ws_data["status"], "OK")
                self.assertGreaterEqual(len(ws_data["profiles"]), 4)
        finally:
            httpd.shutdown()
            httpd.server_close()

        # ui/index.html Wave 8 DOM kancaları
        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        for token in (
            "hudDropOverlay",
            "btnAttachFile",
            "hudFileInput",
            "uploadFileForAnalysis",
            "hudLiveMicBar",
            "hudLiveMicText",
            "Ders/Toplantı Yazmanı",
            "Ekran Süresi",
            "Kodlama Modu",
            "Fiyat & Web Takip",
        ):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
