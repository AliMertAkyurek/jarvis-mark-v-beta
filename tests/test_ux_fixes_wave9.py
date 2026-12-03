"""
tests/test_ux_fixes_wave9.py - Haber Akışı, Yapay Zeka Konseyi, 429 Cooldown ve Özlü Konuşma Regresyon Testleri
"""

import base64
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["JARVIS_TEST_MODE"] = "1"

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))


class TestUxFixesWave9(unittest.TestCase):
    """Kullanıcı geri bildirimleriyle tespit edilen 4 temel sorunun kalıcı regresyon testleri."""

    def test_01_all_intent_router_actions_exist_in_policy_and_news_ticker_works(self):
        import yaml
        from core.agent import JarvisAgent

        policy = yaml.safe_load((BASE_DIR / "config" / "policy.yaml").read_text(encoding="utf-8"))
        acts = policy.get("actions", {})
        all_policy = set()
        for grp in ("allowed", "confirm_required", "forbidden"):
            for item in acts.get(grp, []) or []:
                if isinstance(item, dict) and item.get("name"):
                    all_policy.add(item["name"])

        ir_text = (BASE_DIR / "core" / "intent_router.py").read_text(encoding="utf-8")
        ir_actions = set(re.findall(r'_result\(\s*"([a-z0-9_]+)"', ir_text)) | set(
            re.findall(r'"action"\s*:\s*"([a-z0-9_]+)"', ir_text)
        )
        missing = sorted(ir_actions - all_policy - {"none"})
        self.assertEqual(missing, [], f"policy.yaml içinde eksik eylemler var: {missing}")

        agent = JarvisAgent()
        res = agent.process_input("Haberleri oku")
        self.assertEqual(res.get("status"), "EXECUTED")
        self.assertEqual(res.get("action"), "read_news_ticker")
        self.assertTrue(res.get("full_read"))
        self.assertIn("Son gündem başlıkları", res.get("reply", ""))
        self.assertNotIn("[STARK LABS]", res.get("reply", ""))
        self.assertNotIn("|", res.get("reply", ""))

    def test_02_ai_council_topic_llm_chat_and_full_dialogue(self):
        from core.agent import JarvisAgent
        from tools.agent_council import AgentCouncil

        agent = JarvisAgent()
        intent_default = agent._fast_detect_intent("Yapay zeka konseyini topla")
        self.assertIsNotNone(intent_default)
        self.assertEqual(intent_default["action"], "convene_agent_council")
        self.assertEqual(intent_default["params"]["topic"], "")

        intent_custom = agent._fast_detect_intent("Konseyi topla: Python mı Rust mı?")
        self.assertIsNotNone(intent_custom)
        self.assertEqual(intent_custom["action"], "convene_agent_council")
        self.assertEqual(intent_custom["params"]["topic"], "Python mı Rust mı")

        class _ChatOnlyLLM:
            def __init__(self):
                self.called_with = None

            def is_configured(self):
                return True

            def chat(self, messages, format_json=False):
                self.called_with = (messages, format_json)
                return json.dumps({
                    "jarvis": "Efendim, veriler ışığında mevcut mimari en dengeli seçenektir.",
                    "friday": "Patron, hızlı geliştirme için Python açık ara daha pratik.",
                    "ultron": "Performans darboğazı kapıda, bedelini sonradan ödersiniz.",
                    "consensus": "Prototipi Python ile kurup kritik modülleri hızlandırmak en doğrusu efendim.",
                })

        mock_llm = _ChatOnlyLLM()
        council = AgentCouncil()
        out = council.convene_council("Dil seçimi", llm_client=mock_llm, audio_bridge=None)
        self.assertIsNotNone(mock_llm.called_with)
        self.assertTrue(mock_llm.called_with[1])
        self.assertIn("mimari en dengeli", out["jarvis"])
        self.assertIn("Python açık ara", out["friday"])
        self.assertIn("darboğazı kapıda", out["ultron"])
        self.assertIn("Prototipi Python", out["consensus"])

        agent.llm = mock_llm
        res = agent.process_input("Yapay zeka konseyini topla")
        self.assertEqual(res.get("status"), "EXECUTED")
        self.assertEqual(res.get("action"), "convene_agent_council")
        self.assertTrue(res.get("full_read"))
        reply = res.get("reply", "")
        self.assertIn("J.A.R.V.I.S.:", reply)
        self.assertIn("F.R.I.D.A.Y.:", reply)
        self.assertIn("ULTRON:", reply)
        self.assertIn("ORTAK KARAR:", reply)
        self.assertNotIn("**", reply)
        self.assertNotEqual(reply.strip(), "Konsey toplandı efendim. Konsey değerlendirmesi tamamlandı efendim.")

    def test_03_gemini_tts_429_cooldown_and_single_shot_queue(self):
        from voice.tts import TTSEngine
        from voice.audio_bridge import MarkVIIAudioBridge

        eng = TTSEngine(voice_name="jarvis-local-piper")
        profile = {
            "gemini_model": "gemini-3.8-flash-lite-tts",
            "gemini_voice": "Charon",
            "gemini_fallback_model": "gemini-3.8-flash-tts",
            "gemini_fallback_voice": "Charon",
        }

        calls = []
        valid_b64 = base64.b64encode(b"RIFF" + b"\x00" * 700).decode("ascii")

        def _fake_post(url, json=None, timeout=None):
            calls.append(url)
            resp = MagicMock()
            if "gemini-3.8-flash-lite-tts" in url:
                resp.status_code = 429
                resp.headers = {"Retry-After": "30"}
                return resp
            resp.status_code = 200
            resp.headers = {}
            resp.json.return_value = {
                "candidates": [{
                    "content": {
                        "parts": [{"inlineData": {"data": valid_b64, "mimeType": "audio/wav"}}]
                    }
                }]
            }
            return resp

        old_test_mode = os.environ.get("JARVIS_TEST_MODE")
        old_key = os.environ.get("GEMINI_API_KEY")
        try:
            os.environ["JARVIS_TEST_MODE"] = "0"
            os.environ["GEMINI_API_KEY"] = "AIzaSyTestFakeKeyForCooldownCheck123"
            with patch("voice.tts.requests.post", side_effect=_fake_post):
                out1 = eng._synthesize_with_gemini_studio("Sistem hazır efendim.", profile)
                self.assertEqual(out1, valid_b64)
                # Birincil 429 döndüğünde aynı modele hemen ikinci retry yapılmamalı, doğrudan yedeğe geçilmeli
                self.assertEqual(len(calls), 2)
                self.assertIn("gemini-3.8-flash-lite-tts", calls[0])
                self.assertIn("gemini-3.8-flash-tts", calls[1])

                calls.clear()
                out2 = eng._synthesize_with_gemini_studio("Saat dokuz efendim.", profile)
                self.assertEqual(out2, valid_b64)
                # İkinci çağrıda cooldown içindeki model hiç aranmamalı
                self.assertEqual(len(calls), 1)
                self.assertIn("gemini-3.8-flash-tts", calls[0])
        finally:
            if old_test_mode is None:
                os.environ.pop("JARVIS_TEST_MODE", None)
            else:
                os.environ["JARVIS_TEST_MODE"] = old_test_mode
            if old_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old_key

        bridge = MarkVIIAudioBridge()
        try:
            bridge.tts_engine.voice_name = "jarvis-local-piper"
            bridge.speak_text("Birinci cümle efendim. İkinci cümle efendim.", full_read=False)
            self.assertEqual(bridge._text_sentence_queue.qsize(), 1)
        finally:
            bridge.cleanup()

    def test_04_adaptive_speech_short_questions_vs_summaries(self):
        from core.agent import JarvisAgent
        from tools.adaptive_speech import AdaptiveSpeechController, adaptive_speech

        ctrl = AdaptiveSpeechController()
        for short_q in ("gökyüzü neden mavi", "ışık hızı kaç", "bu nasıl çalışır", "saat kaç"):
            prof = ctrl.compute_profile(short_q, hour=14, dnd_active=False)
            self.assertEqual(prof["max_sentences"], 1, f"Kısa soru tek cümle olmalı: {short_q}")
            self.assertEqual(prof["mode_label"], "Hızlı & Öz")

        for long_q in (
            "bu makaleyi özetle",
            "ödev özeti çıkar",
            "kuantum bilgisayarların çalışma prensibini adım adım detaylı açıkla",
        ):
            prof = ctrl.compute_profile(long_q, hour=14, dnd_active=False)
            self.assertEqual(prof["max_sentences"], 4, f"Uzun/özet isteği 4 cümle olmalı: {long_q}")
            self.assertEqual(prof["mode_label"], "Detaylı Analiz")

        agent = JarvisAgent()
        try:
            adaptive_speech.set_enabled(True)
            adaptive_speech.record_user_utterance("gökyüzü neden mavi", hour=14, dnd_active=False)
            res_short = agent._record_none_reply(
                "Rayleigh saçılması nedeniyle mavi görünür efendim. İkinci cümle burada. Üçüncü cümle de var."
            )
            self.assertFalse(res_short.get("full_read"))
            self.assertEqual(
                res_short["reply"],
                "Rayleigh saçılması nedeniyle mavi görünür efendim.",
            )

            adaptive_speech.record_user_utterance("bu makaleyi özetle", hour=14, dnd_active=False)
            res_long = agent._record_none_reply(
                "Birinci cümle efendim. İkinci cümle önemli bulgudur. Üçüncü cümle yöntemdir. Dördüncü cümle sonuçtur."
            )
            self.assertTrue(res_long.get("full_read"))
            self.assertIn("Dördüncü cümle sonuçtur.", res_long["reply"])
        finally:
            adaptive_speech.set_enabled(True)

    def test_05_false_wake_word_side_chatter_and_discord_guard(self):
        import time as _t
        from voice.audio_bridge import MarkVIIAudioBridge
        from tools.snooping_detector import snooping_detector

        captured = []
        bridge = MarkVIIAudioBridge(on_voice_command=lambda txt: captured.append(txt))
        bridge.tts_enabled = False
        try:
            # 1. Yanlış uyandırma adayları ('servis', cümle ortası geçiş, 'he kanka') reddedilmeli
            for false_line in (
                "oyun servisi çöktü",
                "müşteri servisi aradı",
                "kanka dün jarvis sistemini kurdum çok iyi",
                "he kanka geliyorum",
            ):
                bridge._wake_word_enabled = True
                bridge._conversation_active = False
                bridge._handle_transcribed_utterance(false_line)
                self.assertEqual(captured, [], f"Yanlış uyandırma oluştu: {false_line}")
                self.assertTrue(bridge._wake_word_enabled)
                self.assertEqual(bridge.current_state, "STANDBY")

            # 2. Doğrudan başlangıç/son hitapları ve Türkçe STT varyasyonları çalışmalı
            for ok_line, expected_cmd in (
                ("Hey Jarvis saat kaç", "saat kaç"),
                ("Saat kaç Jarvis", "Saat kaç"),
                ("hey carvis saat kaç", "saat kaç"),
                ("hey yavuz müzik aç", "müzik aç"),
            ):
                captured.clear()
                bridge._wake_word_enabled = True
                bridge._conversation_active = False
                bridge._handle_transcribed_utterance(ok_line)
                _t.sleep(0.12)
                self.assertEqual(captured, [expected_cmd], f"Geçerli hitap kaçırıldı: {ok_line}")

            # 3. Devam dinleme penceresinde mırıltı/ünlem komut sayılmamalı; yan konuşma pencereyi kapatmalı
            captured.clear()
            bridge.trigger_manual_listen()
            for filler in ("hmm", "aynen"):
                bridge._handle_transcribed_utterance(filler)
                self.assertEqual(captured, [], f"Mırıltı komut sayıldı: {filler}")
                self.assertEqual(bridge.current_state, "LISTENING")

            for side_msg in ("kanka şuradan git", "sesim geliyor mu"):
                bridge.trigger_manual_listen()
                bridge._handle_transcribed_utterance(side_msg)
                self.assertEqual(captured, [], f"Yan konuşma komut sayıldı: {side_msg}")
                self.assertTrue(bridge._wake_word_enabled)
                self.assertFalse(bridge._conversation_active)
                self.assertEqual(bridge.current_state, "STANDBY")

            # 4. Discord / sesli arama açıkken devam penceresi kapanmalı; bekleyen onay varsa açık kalmalı
            old_test_mode = os.environ.get("JARVIS_TEST_MODE")
            old_mic_apps = set(getattr(snooping_detector, "_last_active_mic", set()))
            try:
                os.environ["JARVIS_TEST_MODE"] = "0"
                snooping_detector._last_active_mic = {"Discord.exe"}
                bridge._conversation_active = True
                bridge._wake_word_enabled = False
                bridge._last_spoken_was_question = False
                bridge.has_pending_prompt_cb = lambda: False
                bridge._on_audio_queues_empty()
                self.assertEqual(bridge.current_state, "STANDBY")
                self.assertTrue(bridge._wake_word_enabled)
                self.assertFalse(bridge._conversation_active)

                # Onay veya slot bekleniyorsa Discord açık olsa bile dinleme sürmeli
                bridge._conversation_active = True
                bridge._wake_word_enabled = False
                bridge.has_pending_prompt_cb = lambda: True
                bridge._on_audio_queues_empty()
                self.assertEqual(bridge.current_state, "LISTENING")
                self.assertFalse(bridge._wake_word_enabled)
            finally:
                snooping_detector._last_active_mic = old_mic_apps
                if old_test_mode is None:
                    os.environ.pop("JARVIS_TEST_MODE", None)
                else:
                    os.environ["JARVIS_TEST_MODE"] = old_test_mode
        finally:
            bridge.cleanup()

    def test_06_server_blocks_cross_origin_csrf_and_dns_rebinding(self):
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        from server import JarvisHUDHandler

        test_port = 8794
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(("127.0.0.1", test_port), JarvisHUDHandler)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{test_port}"
        try:
            # 1. Yerel istek (Origin yok / localhost) 200 dönmeli
            with urllib.request.urlopen(f"{base}/api/ping", timeout=3) as resp:
                self.assertEqual(resp.status, 200)

            req_local_post = urllib.request.Request(
                f"{base}/api/ping",
                data=b"{}",
                headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{test_port}"},
            )
            with urllib.request.urlopen(req_local_post, timeout=3) as resp:
                self.assertEqual(resp.status, 200)

            # 2. Harici site Origin başlığı ile POST -> 403 engellenmeli (CSRF koruması)
            req_evil_origin = urllib.request.Request(
                f"{base}/api/command",
                data=json.dumps({"text": "saat kaç"}).encode("utf-8"),
                headers={"Content-Type": "text/plain", "Origin": "https://evil.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx1:
                urllib.request.urlopen(req_evil_origin, timeout=3)
            self.assertEqual(ctx1.exception.code, 403)

            # 3. Sec-Fetch-Site: cross-site ile POST -> 403 engellenmeli
            req_cross_site = urllib.request.Request(
                f"{base}/api/command",
                data=json.dumps({"text": "saat kaç"}).encode("utf-8"),
                headers={"Content-Type": "text/plain", "Sec-Fetch-Site": "cross-site"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(req_cross_site, timeout=3)
            self.assertEqual(ctx2.exception.code, 403)

            # 4. Sahte Host başlığı (DNS rebinding) -> 403 engellenmeli
            req_rebind = urllib.request.Request(
                f"{base}/api/ping",
                headers={"Host": "evil.example:8765"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx3:
                urllib.request.urlopen(req_rebind, timeout=3)
            self.assertEqual(ctx3.exception.code, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
