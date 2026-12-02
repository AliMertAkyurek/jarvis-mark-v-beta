"""
J.A.R.V.I.S. v5.0 Sinematik Ses, DSP, Karakter ve Çift Kuyruk Birim Testleri
(tests/test_jarvis_voice_and_dsp.py)
"""

import os
import unittest
import numpy as np

os.environ["JARVIS_TEST_MODE"] = "1"

from voice.tts import (
    TTSEngine,
    JARVIS_VOICE_PROFILES,
    LEGACY_VOICE_MAP,
    enforce_jarvis_plain_text,
)
from voice.dsp_chain import apply_jarvis_intercom_dsp
from voice.voice_cloner import XTTSCloner, RVCConverter, xtts_cloner, rvc_converter
from voice.audio_bridge import MarkVIIAudioBridge, apply_jarvis_dsp
from core.llm import CloudLLMClient


class TestJarvisVoiceAndDSP(unittest.TestCase):
    """J.A.R.V.I.S. v5.0 Ses ve DSP Test Paketi."""

    def test_01_plain_text_enforcement_removes_symbols_and_exclamations(self):
        """Ünlem işaretleri noktaya dönmeli; yıldız, diyez, emoji, kod blokları ve liste imleri silinmeli."""
        raw_text = (
            "Harika bir soru! 🚀 Tabii ki efendim, CPU sıcaklığı 42°C seviyesinde. "
            "*Tüm sistemler* nominal çalışıyor! #güvenlik `kod_aktif`\n"
            "- 1. Madde: Bellek optimizasyonu yapıldı.\n"
            "- 2. Madde: İkinci madde burada."
        )
        cleaned = enforce_jarvis_plain_text(raw_text, max_sentences=2)
        self.assertNotIn("!", cleaned)
        self.assertNotIn("*", cleaned)
        self.assertNotIn("#", cleaned)
        self.assertNotIn("`", cleaned)
        self.assertNotIn("🚀", cleaned)
        self.assertNotIn("- 1. Madde", cleaned)
        self.assertTrue(cleaned.endswith(".") or cleaned.endswith("?"))

    def test_02_plain_text_limits_to_maximum_two_sentences(self):
        """Metin 2 cümleyi aşıyorsa en anlamlı ilk 2 cümlede kesilmeli."""
        long_speech = (
            "Sistem kaynakları stabil Sir. "
            "Ekran kartı ve işlemci yükü nominal seviyede. "
            "Üçüncü cümle kesinlikle kesilmeli. "
            "Dördüncü cümle de asla dahil edilmemeli."
        )
        cleaned = enforce_jarvis_plain_text(long_speech, max_sentences=2)
        # 2 cümle olmalı ve Türkçe'de 'Sir' yerine 'efendim' olmalı
        self.assertIn("Sistem kaynakları stabil efendim.", cleaned)
        self.assertNotIn("Sir", cleaned)
        self.assertIn("Ekran kartı ve işlemci yükü nominal seviyede.", cleaned)
        self.assertNotIn("Üçüncü cümle kesinlikle kesilmeli.", cleaned)
        self.assertNotIn("Dördüncü cümle", cleaned)

    def test_03_plain_text_removes_artificial_polite_fillers(self):
        """'Tabii ki', 'Memnuniyetle', 'Harika bir soru' gibi yapay nezaket kalıpları temizlenmeli."""
        polite_raw = "Tabii ki efendim! Memnuniyetle yardımcı olurum. Sistem teşhisi tamamlandı."
        cleaned = enforce_jarvis_plain_text(polite_raw, max_sentences=2)
        self.assertNotIn("Tabii ki", cleaned)
        self.assertNotIn("Memnuniyetle", cleaned)
        self.assertIn("Sistem teşhisi tamamlandı.", cleaned)

    def test_04_voice_profiles_and_legacy_mappings(self):
        """Yalnızca 2 aktif ses profilinin (J.A.R.V.I.S. & F.R.I.D.A.Y.) tanımlı olduğunu ve eski profillerin eşlendiğini doğrular."""
        self.assertEqual(set(JARVIS_VOICE_PROFILES.keys()), {"jarvis-local-piper", "jarvis-friday"})
        self.assertEqual(TTSEngine.DEFAULT_VOICE, "jarvis-local-piper")

        # Eski ve kaldırılmış profil adları aktif 2 profile güvenle eşlenmeli
        self.assertEqual(TTSEngine.normalize_voice_name("friday"), "jarvis-friday")
        self.assertEqual(TTSEngine.normalize_voice_name("ultron"), "jarvis-local-piper")
        self.assertEqual(TTSEngine.normalize_voice_name("jarvis-ultron"), "jarvis-local-piper")
        self.assertEqual(TTSEngine.normalize_voice_name("jarvis-local-gpu"), "jarvis-local-piper")
        self.assertEqual(TTSEngine.normalize_voice_name("jarvis-film-original"), "jarvis-local-piper")
        self.assertEqual(TTSEngine.normalize_voice_name("jarvis-gemini-charon"), "jarvis-local-piper")
        self.assertEqual(TTSEngine.normalize_voice_name("tr-TR-AhmetNeural"), "jarvis-local-piper")

    def test_05_intercom_dsp_filter_chain(self):
        """DSP zinciri 120Hz highpass, 2.1kHz boost, delay/chorus ve compressor uygulayarak temiz ses üretmeli."""
        sr = 24000
        # 1 saniyelik sentetik ses
        t = np.linspace(0, 1.0, sr, endpoint=False)
        test_audio = (0.4 * np.sin(2 * np.pi * 100 * t) + 0.3 * np.sin(2 * np.pi * 2100 * t)).astype(np.float32)

        filtered = apply_jarvis_intercom_dsp(test_audio, sample_rate=sr)

        self.assertIsInstance(filtered, np.ndarray)
        self.assertEqual(filtered.dtype, np.float32)
        self.assertEqual(len(filtered), sr)
        self.assertFalse(np.isnan(filtered).any())
        self.assertFalse(np.isinf(filtered).any())
        # Soft limiter tepe değerini 0.95 altında tutmalı
        self.assertLessEqual(np.max(np.abs(filtered)), 0.96)

        # Geriye dönük uyumluluk alias testi
        alias_filtered = apply_jarvis_dsp(test_audio, sample_rate=sr)
        self.assertEqual(len(alias_filtered), sr)

    def test_06_dsp_handles_edge_cases_gracefully(self):
        """DSP boş dizi veya stereo 2D girdi aldığında çökmeden mono float32 dönmeli."""
        empty = apply_jarvis_intercom_dsp(np.zeros(0, dtype=np.float32), 24000)
        self.assertEqual(len(empty), 0)

        stereo_audio = np.random.randn(24000, 2).astype(np.float32) * 0.2
        mono_out = apply_jarvis_intercom_dsp(stereo_audio, 24000)
        self.assertEqual(mono_out.ndim, 1)
        self.assertEqual(len(mono_out), 24000)

    def test_07_xtts_and_rvc_cloners_exist_with_fallback(self):
        """XTTS ve RVC nesneleri başlatılabilmeli ve bağımlılık yokken yedek hatta zarifçe geçmeli."""
        self.assertIsNotNone(xtts_cloner)
        self.assertIsNotNone(rvc_converter)

        # Test modunda her ikisi de çökmeden fallback yürütmeli
        dummy_audio = np.random.randn(2400).astype(np.float32) * 0.1
        converted = rvc_converter.convert_audio(dummy_audio, 24000)
        self.assertEqual(len(converted), len(dummy_audio))

    def test_08_dual_queue_pipeline_in_audio_bridge(self):
        """Audio bridge çift kuyruklu boru hattını (text_sentence_queue -> pcm_playback_queue) yönetmeli."""
        bridge = MarkVIIAudioBridge()
        self.assertEqual(bridge.current_state, "STANDBY")

        # Cümleleri kuyruğa ekle
        bridge.speak_text("Birinci cümle test ediliyor efendim. İkinci cümle arka planda sentezleniyor Sir.")
        self.assertGreaterEqual(bridge._text_sentence_queue.qsize(), 1)

        # stop_speaking çağrıldığında tüm kuyruklar sıfırlanmalı
        bridge.stop_speaking()
        self.assertEqual(bridge._text_sentence_queue.qsize(), 0)
        self.assertEqual(bridge._pcm_playback_queue.qsize(), 0)
        self.assertEqual(bridge.current_state, "STANDBY")

        bridge.cleanup()

    def test_09_stream_chat_sentences_splits_properly(self):
        """stream_chat_sentences metodu ilk '.' veya '?' yakaladığında anında temiz cümle döndürmeli."""
        client = CloudLLMClient(api_key="AIzaSyTestMockKeyValidLength1234567")

        # Mock stream generator
        def mock_chat_stream(messages, format_json=False):
            chunks = ['{"action": "none", "params": {}, "reply": "Sistemler hazır Sir! ', "Tüm teşhisler ", 'tamamlandı."}']
            for c in chunks:
                yield c

        client.chat_stream = mock_chat_stream
        sentences = list(client.stream_chat_sentences([], format_json=True))

        self.assertGreaterEqual(len(sentences), 1)
        for s in sentences:
            self.assertNotIn("!", s)
            self.assertTrue(s.endswith(".") or s.endswith("?"))

    def test_10_continuous_follow_up_conversation_and_fast_wake(self):
        """Hey Jarvis sonrasında sohbet hemen kapanmamalı; tekrar Hey Jarvis demeden devam komutları alınabilmeli."""
        import time as _t
        captured = []

        bridge = MarkVIIAudioBridge(on_voice_command=lambda txt: captured.append(txt))
        bridge.tts_enabled = False  # Testte TTS ağına çıkmadan durum geçişini doğrula
        try:
            # 1. İlk tetikleme: "Hey Jarvis hava durumu nasıl"
            bridge._handle_transcribed_utterance("Hey Jarvis hava durumu nasıl")
            _t.sleep(0.15)
            self.assertIn("hava durumu nasıl", captured)
            self.assertTrue(bridge._conversation_active)
            self.assertFalse(bridge._wake_word_enabled)
            self.assertEqual(bridge.current_state, "LISTENING")

            # 2. Konuşma bitimi sonrası follow-up penceresi yenilenmeli
            bridge._command_busy = False
            bridge._synthesizing = False
            bridge._on_audio_queues_empty()
            self.assertEqual(bridge.current_state, "LISTENING")
            self.assertGreater(bridge._wake_active_until, _t.time() + 5.0)

            # 3. İkinci cümle "Hey Jarvis" OLMADAN doğrudan yakalanmalı
            bridge._handle_transcribed_utterance("Peki yarın yağmur var mı")
            _t.sleep(0.15)
            self.assertIn("Peki yarın yağmur var mı", captured)
            self.assertTrue(bridge._conversation_active)

            # 4. Kapanış ifadesi söylenince beklemeye (STANDBY) dönmeli
            bridge._handle_transcribed_utterance("Teşekkürler Jarvis")
            self.assertFalse(bridge._conversation_active)
            self.assertTrue(bridge._wake_word_enabled)
        finally:
            bridge.cleanup()

    def test_11_background_wake_variants_and_nonblocking_stt(self):
        """Arka planda Türkçe STT uyandırma varyasyonlarını tanımalı ve desktop EcoQoS/hide koruması bulunmalı."""
        import time as _t
        captured = []
        bridge = MarkVIIAudioBridge(on_voice_command=lambda txt: captured.append(txt))
        bridge.tts_enabled = False
        try:
            self.assertIsNotNone(bridge._stt_queue)
            # Türkçe STT "hey carvis" veya "hey jarviz" olarak duysa bile yakalamalı
            bridge._handle_transcribed_utterance("hey carvis saat kaç")
            _t.sleep(0.15)
            self.assertIn("saat kaç", captured)
            # Sohbet sıfırlandıktan sonra "hey yavuz" varyasyonunu da uyandırmalı
            bridge._wake_word_enabled = True
            bridge._conversation_active = False
            bridge._handle_transcribed_utterance("hey yavuz müzik aç")
            _t.sleep(0.15)
            self.assertIn("müzik aç", captured)
        finally:
            bridge.cleanup()

        from pathlib import Path
        desk_src = (Path(__file__).resolve().parent.parent / "desktop_app.py").read_text(encoding="utf-8")
        self.assertIn("SetProcessInformation", desk_src)
        self.assertIn("events.closing", desk_src)

    def test_12_three_marvel_voices_theme_sync_and_character_dsp(self):
        """HUD yalnızca 2 ses karakteri (J.A.R.V.I.S. ve F.R.I.D.A.Y.) sunmalı ve ses değişince HUD rengi otomatik güncellenmeli."""
        import re
        from pathlib import Path
        from core.agent import JarvisAgent

        # 1. HTML setVoice seçeneği tam 2 adet olmalı: jarvis, friday
        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        sel_match = re.search(r'<select[^>]*id="setVoice"[^>]*>(.*?)</select>', html, flags=re.DOTALL)
        self.assertIsNotNone(sel_match)
        opts = re.findall(r'<option\s+value="([^"]+)"', sel_match.group(1))
        self.assertEqual(opts, ["jarvis-local-piper", "jarvis-friday"])

        # 2. Karakter <-> HUD renk eşleşmesi
        self.assertEqual(TTSEngine.get_theme_for_voice("jarvis-local-piper"), "classic")
        self.assertEqual(TTSEngine.get_theme_for_voice("jarvis-friday"), "stealth")

        # 3. Karaktere özel DSP filtreleri NaN/clipping olmadan çalışmalı
        sr = 24000
        t = np.linspace(0, 0.3, int(sr * 0.3), endpoint=False)
        wave = (0.35 * np.sin(2 * np.pi * 160 * t)).astype(np.float32)
        for vp in ("jarvis-local-piper", "jarvis-friday"):
            out = apply_jarvis_intercom_dsp(wave, sr, voice_profile=vp)
            self.assertEqual(len(out), len(wave))
            self.assertFalse(np.isnan(out).any())

        # 4. Ses komutuyla ses karakteri değiştiğinde tema otomatik güncellenmeli
        agent = JarvisAgent()
        res_f = agent.process_input("friday sesine geç")
        self.assertEqual(res_f["action"], "set_voice_character")
        self.assertEqual(agent.customization_manager.get_current_theme(), "stealth")

        res_j = agent.process_input("jarvis sesine geç")
        self.assertEqual(res_j["action"], "set_voice_character")
        self.assertEqual(agent.customization_manager.get_current_theme(), "classic")

    def test_13_conversation_closing_guards_and_calm_listening_center(self):
        """Konuşmanın takılı kalmadan kapanmasını ve kullanıcı konuşurken merkez animasyonun durmasını doğrular."""
        import time as _t
        from pathlib import Path

        captured = []
        bridge = MarkVIIAudioBridge(on_voice_command=lambda txt: captured.append(txt))
        bridge.tts_enabled = False
        try:
            # 1. Genişletilmiş kapanış kalıpları TTS kapalıyken bile STANDBY'a dönmeli
            for phrase in ("tamam", "tamam jarvis", "konuşmayı bitir", "dinlemeyi durdur", "yeter", "kapat"):
                bridge.trigger_manual_listen()
                self.assertEqual(bridge.current_state, "LISTENING")
                bridge._handle_transcribed_utterance(phrase)
                self.assertFalse(bridge._conversation_active, f"'{phrase}' oturumu kapatmadı")
                self.assertTrue(bridge._wake_word_enabled, f"'{phrase}' wake_word'ü açmadı")
                self.assertEqual(bridge.current_state, "STANDBY", f"'{phrase}' STANDBY'a dönmedi")

            # 2. Art arda 2 boş/gürültü STT sonucu dinlemeyi kesin sonlandırmalı
            bridge.trigger_manual_listen()
            bridge._handle_transcribed_utterance("")
            self.assertEqual(bridge.current_state, "LISTENING")
            bridge._handle_transcribed_utterance("")
            self.assertEqual(bridge.current_state, "STANDBY")
            self.assertTrue(bridge._wake_word_enabled)
            self.assertFalse(bridge._conversation_active)

            # 3. _on_audio_queues_empty yarış durumunda bile _is_playing_audio bayrağını temizlemeli
            bridge._is_playing_audio = True
            bridge._command_busy = True
            bridge._on_audio_queues_empty()
            self.assertFalse(bridge._is_playing_audio)
            bridge._command_busy = False

            # 4. stop_speaking() komut çalışırken çağrılırsa oturum yeniden LISTENING'e dönememeli
            def _slow_cmd(_txt):
                _t.sleep(0.12)

            bridge.on_voice_command = _slow_cmd
            bridge.trigger_manual_listen()
            bridge._dispatch_voice_command("yavaş komut")
            _t.sleep(0.03)
            bridge.stop_speaking()
            _t.sleep(0.16)
            self.assertEqual(bridge.current_state, "STANDBY")
            self.assertFalse(bridge._conversation_active)
            self.assertTrue(bridge._wake_word_enabled)
        finally:
            bridge.cleanup()

        # 5. ui/index.html: Kullanıcı konuşurken (LISTENING) merkez animasyonu sabit olmalı
        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("const isSpeaking = (currentState === 'SPEAKING');", html)
        self.assertNotIn("currentState === 'SPEAKING' || externalAudioLevel > 0.08", html)
        self.assertIn("animation-play-state: paused;", html)
        self.assertIn("spinSpeed: 0.0", html)

    def test_14_gemini_studio_tts_and_hifi_dsp(self):
        """2 ses seçeneğinin (Jarvis=pocket, Friday=gemini Kore) güncel motorlarını, F.R.I.D.A.Y. nokta temizliğini, PCM->WAV sarmasını ve Hi-Fi DSP şeffaflığını doğrular."""
        import base64
        import io
        import wave
        from unittest.mock import MagicMock, patch

        # 1. Yalnızca 2 ses profili aktif olmalı (Jarvis=gemini Charon, Friday=gemini Kore)
        self.assertEqual(len(JARVIS_VOICE_PROFILES), 2)
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-local-piper"].get("engine"), "gemini")
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-local-piper"].get("gemini_voice"), "Charon")
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-local-piper"].get("gemini_model"), "gemini-3.8-flash-lite-tts")
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-local-piper"].get("gemini_fallback_voice"), "Charon")
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-friday"].get("engine"), "gemini")
        self.assertEqual(JARVIS_VOICE_PROFILES["jarvis-friday"].get("gemini_voice"), "Kore")

        # 1b. F.R.I.D.A.Y. / J.A.R.V.I.S. kısaltma noktaları TTS okuma ve cümle bölmesinde takılmamalı
        plain_fr = enforce_jarvis_plain_text("Ses karakteri F.R.I.D.A.Y. olarak değiştirildi efendim.", max_sentences=1)
        self.assertEqual(plain_fr, "Ses karakteri Friday olarak değiştirildi efendim.")
        eng_clean = TTSEngine()
        spoken_fr = eng_clean._clean_text_for_speech("Merhaba ben F.R.I.D.A.Y. Sistemler çevrimiçi.")
        self.assertIn("Friday.", spoken_fr)
        self.assertNotIn("F.R.I.D.A.Y.", spoken_fr)

        # 2. _wrap_pcm16_to_wav_b64 geçerli 24 kHz mono WAV üretmeli
        raw_pcm = (np.zeros(4800, dtype=np.int16)).tobytes()
        wav_b64 = TTSEngine._wrap_pcm16_to_wav_b64(raw_pcm, sample_rate=24000)
        wav_bytes = base64.b64decode(wav_b64)
        self.assertEqual(wav_bytes[:4], b"RIFF")
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            self.assertEqual(wf.getframerate(), 24000)
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)

        # 3. 3.8 başarısız olunca 2.5 ham PCM yanıtı WAV'a sarılarak dönmeli (mocked ağ)
        eng = TTSEngine()
        resp_fail = MagicMock(status_code=503)
        long_pcm = b"\x01\x02" * 1200
        resp_pcm = MagicMock(status_code=200)
        resp_pcm.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/L16;codec=pcm;rate=24000",
                                    "data": base64.b64encode(long_pcm).decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        }
        with patch.dict(os.environ, {"JARVIS_TEST_MODE": "0", "GEMINI_API_KEY": "fake-key"}), patch(
            "voice.tts.requests.post", side_effect=[resp_fail, resp_pcm]
        ) as mock_post:
            out_b64 = eng._synthesize_with_gemini_studio("Sistemler hazır efendim.", JARVIS_VOICE_PROFILES["jarvis-friday"])
        self.assertIsNotNone(out_b64)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(base64.b64decode(out_b64)[:4], b"RIFF")

        # 4. Hi-Fi DSP & Clean mod doğrulaması: clean modu 0.3 genlikli sinyali 1:1 korur, Ultron comb-filter içermez
        sr = 24000
        t = np.linspace(0, 0.2, int(sr * 0.2), endpoint=False, dtype=np.float32)
        sig = (0.30 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)
        clean_out = apply_jarvis_intercom_dsp(sig, sr, voice_profile="jarvis-local-piper", dsp_mode="clean")
        self.assertTrue(np.allclose(clean_out, sig, atol=1e-5))
        hifi_out = apply_jarvis_intercom_dsp(sig, sr, voice_profile="jarvis-local-piper", dsp_mode="jarvis_cinema")
        self.assertEqual(len(hifi_out), len(sig))
        self.assertFalse(np.isnan(hifi_out).any())
        self.assertGreater(float(np.max(np.abs(hifi_out))), 0.15)
        from voice.dsp_chain import _get_character_dsp_params
        self.assertEqual(_get_character_dsp_params("jarvis-local-piper")["cyber_mix"], 0.0)

    def test_15_briefing_full_read_single_shot_gemini_and_friday_access(self):
        """Günaydın/brifing kesintisiz okumasını, cümle cümle hızlı akışı ve F.R.I.D.A.Y. HUD yerleşimini doğrular."""
        from pathlib import Path
        from unittest.mock import MagicMock
        from core.agent import JarvisAgent
        from tools.adaptive_speech import AdaptiveSpeechController

        # 1. 'Günaydın modu' 2 kelimelik olsa da AdaptiveSpeech tarafından 1 cümleye kesilmemeli
        ctrl = AdaptiveSpeechController()
        day_prof = ctrl.compute_profile("Günaydın modu", hour=9, dnd_active=False)
        self.assertGreaterEqual(day_prof["max_sentences"], 3)
        self.assertEqual(day_prof["mode_label"], "Brifing")
        night_prof = ctrl.compute_profile("Günaydın modu", hour=23, dnd_active=False)
        self.assertGreaterEqual(night_prof["max_sentences"], 3)

        # 2. run_macro ('Günaydın modu') full_read=True dönmeli ve tüm brifing cümle cümle paralel sentez kuyruğuna girmeli
        agent = JarvisAgent()
        full_briefing = (
            "Günaydın efendim. Saat dokuz, Cumartesi. Adana'da hava açık ve yirmi iki derece. "
            "Bugün iki aktif hatırlatıcınız var."
        )
        agent.macro_runner.run_scenario = MagicMock(return_value=full_briefing)
        res = agent._finalize_action_decision({"action": "run_macro", "params": {"scenario": "gunaydin"}, "reply": ""})
        self.assertTrue(res.get("full_read"))
        self.assertIn("Adana'da hava", res.get("reply", ""))

        bridge = MarkVIIAudioBridge()
        try:
            bridge.tts_engine.voice_name = "jarvis-friday"
            bridge.speak_text(res["reply"], full_read=True)
            self.assertGreaterEqual(bridge._text_sentence_queue.qsize(), 3)
            queued_texts = []
            while not bridge._text_sentence_queue.empty():
                queued_texts.append(bridge._text_sentence_queue.get_nowait()[0])
            joined = " ".join(queued_texts)
            self.assertIn("Adana", joined)
            self.assertIn("hatırlatıcınız", joined)

            # 3. 'Hey Friday' uyandırma ve 'friday'e geç' niyet yönlendirmesi çalışmalı
            captured = []
            bridge.on_voice_command = lambda txt: captured.append(txt)
            bridge._wake_word_enabled = True
            bridge._conversation_active = False
            bridge._handle_transcribed_utterance("Hey Friday saat kaç")
            import time as _t
            _t.sleep(0.15)
            self.assertIn("saat kaç", captured)
        finally:
            bridge.cleanup()

        res_fr = agent.process_input("friday'e geç")
        self.assertEqual(res_fr.get("action"), "set_voice_character")
        self.assertEqual(res_fr.get("theme") or agent.customization_manager.get_current_theme(), "stealth")

        # 4. ui/index.html içinde F.R.I.D.A.Y. kartı solda olmamalı, btnVoiceCharacterCycle orta çekirdek çubuğunda olmalı
        html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("btnVoiceCharacterCycle", html)
        self.assertNotIn("F.R.I.D.A.Y. Modu", html)

    def test_16_low_power_game_mode_zero_vram_and_canvas_opt(self):
        """Oyun sırasında sıfır VRAM, NORMAL öncelik, atlanan nvidia-smi/PowerShell ve düşük güç HUD'u doğrular."""
        import time as _t
        from pathlib import Path
        from unittest.mock import patch

        root = Path(__file__).resolve().parent.parent

        # 1. Pocket-TTS CPU modunda çalışmalı (0 VRAM) ve desktop_app NORMAL_PRIORITY_CLASS kullanmalı
        tts_src = (root / "voice" / "tts.py").read_text(encoding="utf-8")
        self.assertIn('device="cpu"', tts_src)
        desk_src = (root / "desktop_app.py").read_text(encoding="utf-8")
        self.assertIn("0x00000020", desk_src)
        self.assertNotIn("SetPriorityClass(h_proc, 0x00008000)", desk_src)

        # 2. Tam ekran oyun kontrolü test modunda güvenli False döner
        from tools.window_manager import is_fullscreen_game_running
        self.assertFalse(is_fullscreen_game_running())

        # 3. Oyun modunda nvidia-smi sorgusu atlanmalı
        from tools.hardware_monitor import HardwareMonitor
        mon = HardwareMonitor(update_interval=60.0, gpu_interval=6.0)
        mon._last_gpu_ts = 0.0
        with patch("tools.window_manager.is_fullscreen_game_running", return_value=True):
            self.assertFalse(mon._should_poll_gpu(_t.time()))

        # 4. MediaInspector normal modda allow_spawn=False ile yeni süreç açmaz
        from tools.media_inspector import MediaInspector
        mi = MediaInspector(cache_ttl_sec=15.0)
        with patch.object(mi, "_query_windows_smtc") as mock_smtc:
            with patch.dict(os.environ, {"JARVIS_TEST_MODE": "0"}):
                mi.get_status(allow_spawn=False)
                mock_smtc.assert_not_called()

        # 5. ui/index.html düşük güç CSS ve koşullu canvas yeniden boyutlandırma içermeli
        html = (root / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("hud-bg-paused", html)
        self.assertIn("isHudLowPower", html)
        self.assertIn("coreCanvas.width !==", html)

    def test_17_mp3_decode_via_soundfile_and_nonblocking_pocket_fallback(self):
        """Edge-TTS MP3 çıktısının soundfile ile çözümlenmesini ve Pocket-TTS yüklenirken bloklanmamasını doğrular."""
        import io
        import time as _t
        import soundfile as sf
        from unittest.mock import patch
        from voice.audio_bridge import decode_audio_bytes

        # 1. Gerçek MP3 baytları decode_audio_bytes ile sıfırdan büyük float32 PCM'e çözümlenmeli
        sr = 24000
        t = np.linspace(0, 0.25, int(sr * 0.25), endpoint=False, dtype=np.float32)
        sig = (0.35 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
        mp3_buf = io.BytesIO()
        sf.write(mp3_buf, sig, sr, format="MP3")
        mp3_bytes = mp3_buf.getvalue()
        self.assertNotEqual(mp3_bytes[:4], b"RIFF")

        decoded, dec_sr = decode_audio_bytes(mp3_bytes)
        self.assertEqual(dec_sr, sr)
        self.assertGreater(len(decoded), 2000)

        # 2. Pocket-TTS henüz hazır değilken 30 saniye beklemek yerine <=2.2s içinde None dönüp yedeğe geçmeli
        eng = TTSEngine()
        eng._pocket_ready_event.clear()
        eng._pocket_tts = None
        t0 = _t.time()
        with patch.dict(os.environ, {"JARVIS_TEST_MODE": "0"}), patch.object(eng, "_start_pocket_loader_once"):
            out = eng._synthesize_with_pocket("Kısa test.", JARVIS_VOICE_PROFILES["jarvis-local-piper"])
        elapsed = _t.time() - t0
        self.assertIsNone(out)
        self.assertLess(elapsed, 2.5)

    def test_18_loudness_equalization_and_pause_hygiene(self):
        """J.A.R.V.I.S. / F.R.I.D.A.Y. aktif ses seviyesi eşitlemesini ve cümle içi uzun duraklama sıkıştırmasını doğrular."""
        from voice.dsp_chain import normalize_speech_loudness
        from voice.audio_bridge import MarkVIIAudioBridge

        sr = 24000
        t = np.linspace(0, 0.35, int(sr * 0.35), endpoint=False, dtype=np.float32)
        quiet_sig = (0.056 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)   # ~ -25 dBFS aktif
        loud_sig = (0.355 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)    # ~ -12 dBFS aktif

        norm_q = normalize_speech_loudness(quiet_sig, target_dbfs=-17.5)
        norm_l = normalize_speech_loudness(loud_sig, target_dbfs=-17.5)
        q_db = 20.0 * float(np.log10(np.sqrt(np.mean(norm_q**2)) + 1e-9))
        l_db = 20.0 * float(np.log10(np.sqrt(np.mean(norm_l**2)) + 1e-9))
        self.assertLess(abs(q_db - l_db), 1.2)

        # 800ms yapay iç sessizlik <= 320ms düzeyine sıkıştırılmalı
        seg = (0.25 * np.sin(2 * np.pi * 300.0 * np.linspace(0, 0.15, int(sr * 0.15), endpoint=False))).astype(np.float32)
        long_gap = np.zeros(int(sr * 0.80), dtype=np.float32)
        with_gap = np.concatenate([seg, long_gap, seg])
        cleaned_audio = MarkVIIAudioBridge._trim_and_pad_speech(with_gap, sr)
        # 2 * 0.15s + <=0.25s iç boşluk + 0.18s son nefes + küçük pay <= 0.78s (ham 1.10s'den bariz kısa)
        self.assertLess(len(cleaned_audio) / sr, 0.78)

        # Çakışan noktalama yığılması temizlenmeli
        eng = TTSEngine()
        cleaned_txt = eng._clean_text_for_speech("Efendim , , sistem hazır. , Devam ediyorum.")
        self.assertNotIn(", ,", cleaned_txt)
        self.assertNotIn(". ,", cleaned_txt)

    def test_19_custom_jarvis_reference_upload_and_restore(self):
        """Seçilen özel ses kaydının 24 kHz mono WAV olarak J.A.R.V.I.S. referansına işlenip geri alınabildiğini doğrular."""
        import base64
        import io
        import json
        import threading
        import urllib.request
        import wave
        from http.server import ThreadingHTTPServer
        from pathlib import Path
        from server import JarvisHUDHandler

        ref_path, bak_path = TTSEngine._get_jarvis_reference_paths()
        try:
            # 1. İlk sahte varsayılan referans dosyası (restore testi için)
            sr_init = 24000
            pcm_init = (np.ones(sr_init * 2, dtype=np.float32) * 0.1 * 32767.0).astype(np.int16).tobytes()
            ref_path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(ref_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr_init)
                wf.writeframes(pcm_init)

            # 2. 44.1 kHz örnek özel yükleme sesi oluştur ve /api/voice/reference ile yükle
            sr_up = 44100
            t = np.linspace(0, 2.2, int(sr_up * 2.2), endpoint=False, dtype=np.float32)
            sig = (0.25 * np.sin(2 * np.pi * 180.0 * t)).astype(np.float32)
            wav_buf = io.BytesIO()
            with wave.open(wav_buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr_up)
                wf.writeframes((sig * 32767.0).astype(np.int16).tobytes())

            test_port = 8796
            ThreadingHTTPServer.allow_reuse_address = True
            httpd = ThreadingHTTPServer(("127.0.0.1", test_port), JarvisHUDHandler)
            th = threading.Thread(target=httpd.serve_forever, daemon=True)
            th.start()
            try:
                req_up = urllib.request.Request(
                    f"http://127.0.0.1:{test_port}/api/voice/reference",
                    data=json.dumps({
                        "action": "upload",
                        "filename": "yeni_jarvis.wav",
                        "content_base64": base64.b64encode(wav_buf.getvalue()).decode("ascii"),
                        "preview": False,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req_up, timeout=5) as resp:
                    up_res = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(up_res["status"], "OK")
                self.assertTrue(up_res["has_backup"])
                with wave.open(str(ref_path), "rb") as wf:
                    self.assertEqual(wf.getframerate(), 24000)
                    self.assertEqual(wf.getnchannels(), 1)

                req_rest = urllib.request.Request(
                    f"http://127.0.0.1:{test_port}/api/voice/reference",
                    data=json.dumps({"action": "restore", "preview": False}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req_rest, timeout=5) as resp2:
                    rest_res = json.loads(resp2.read().decode("utf-8"))
                self.assertEqual(rest_res["status"], "OK")
            finally:
                httpd.shutdown()
                httpd.server_close()

            real_ref = Path(__file__).resolve().parent.parent / "voice" / "reference_samples" / "jarvis_clean.wav"
            self.assertTrue(real_ref.exists())
            with wave.open(str(real_ref), "rb") as wf_real:
                self.assertEqual(wf_real.getframerate(), 24000)
                self.assertEqual(wf_real.getnchannels(), 1)
                self.assertEqual(wf_real.getsampwidth(), 2)
                self.assertGreater(wf_real.getnframes(), 24000 * 2)
        finally:
            for p in (ref_path, bak_path):
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass

    def test_20_jarvis_mark_vii_holographic_dsp_and_no_fallback_cache(self):
        """Mark VII holografik interkom DSP parametrelerini, ses dengesini ve geçici yedek önbellek korumasını doğrular."""
        from unittest.mock import patch
        from voice.dsp_chain import _get_character_dsp_params

        j_cfg = _get_character_dsp_params("jarvis-local-piper")
        self.assertLess(j_cfg["mud_cut_db"], 0.0)
        self.assertGreaterEqual(j_cfg["peak_db"], 3.0)
        self.assertGreater(j_cfg["holo_room_mix"], 0.0)
        self.assertGreater(j_cfg["holo_sheen_mix"], 0.0)
        self.assertEqual(j_cfg["cyber_mix"], 0.0)

        sr = 24000
        t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
        test_sig = (
            0.22 * np.sin(2 * np.pi * 140.0 * t)
            + 0.18 * np.sin(2 * np.pi * 440.0 * t)
            + 0.12 * np.sin(2 * np.pi * 2400.0 * t)
        ).astype(np.float32)

        # Clean modu 1:1 şeffaf korumalı olmalı
        clean_out = apply_jarvis_intercom_dsp(test_sig, sr, voice_profile="jarvis-local-piper", dsp_mode="clean")
        self.assertTrue(np.allclose(clean_out, test_sig, atol=1e-5))

        j_out = apply_jarvis_intercom_dsp(test_sig, sr, voice_profile="jarvis-local-piper", dsp_mode="jarvis_cinema")
        f_out = apply_jarvis_intercom_dsp(test_sig, sr, voice_profile="jarvis-friday", dsp_mode="jarvis_cinema")
        self.assertEqual(len(j_out), len(test_sig))
        self.assertEqual(len(f_out), len(test_sig))
        self.assertTrue(np.all(np.isfinite(j_out)))
        self.assertTrue(np.all(np.isfinite(f_out)))
        self.assertLessEqual(float(np.max(np.abs(j_out))), 0.96)
        self.assertLessEqual(float(np.max(np.abs(f_out))), 0.96)

        j_active = j_out[np.abs(j_out) > 0.012]
        f_active = f_out[np.abs(f_out) > 0.012]
        j_db = 20.0 * np.log10(float(np.sqrt(np.mean(j_active**2))))
        f_db = 20.0 * np.log10(float(np.sqrt(np.mean(f_active**2))))
        self.assertLess(abs(j_db - f_db), 1.0)

        # Gemini motoru None döndüğünde devreye giren geçici Edge yedeği _cache içine yazılmamalı
        eng = TTSEngine(voice_name="jarvis-local-piper")
        eng._cache.clear()
        with patch.object(eng, "_synthesize_with_gemini_studio", return_value=None), patch.object(
            eng, "_synthesize_with_edge_neural", return_value="ZmFrZV9lZGdlX2F1ZGlv"
        ):
            res_b64 = eng.synthesize_base64("Tüm sistemler hazır efendim.", voice_name="jarvis-local-piper")
        self.assertEqual(res_b64, "ZmFrZV9lZGdlX2F1ZGlv")
        self.assertEqual(len(eng._cache), 0)

        # Normal Gemini Stüdyo çıktısı ise önbelleğe yazılmalı
        with patch.object(eng, "_synthesize_with_gemini_studio", return_value="cmVhbF9nZW1pbmlfYXVkaW8="):
            res_real = eng.synthesize_base64("Tüm sistemler hazır efendim.", voice_name="jarvis-local-piper")
        self.assertEqual(res_real, "cmVhbF9nZW1pbmlfYXVkaW8=")
        self.assertEqual(len(eng._cache), 1)

    def test_21_iron_man_jarvis_concise_style_and_no_chatbot_fluff(self):
        """Iron Man J.A.R.V.I.S. kısa/asil konuşma tarzını ve chatbot kapanışlarının temizlenmesini doğrular."""
        from core.agent import JarvisAgent, BASE_SYSTEM_PROMPT

        agent = JarvisAgent()
        for q in ("nasılsın", "teşekkürler", "merhaba", "görüşürüz", "orada mısın"):
            dec = agent._fast_detect_intent(q)
            self.assertIsNotNone(dec, f"Hazır yanıt algılanmadı: {q}")
            rep = dec.get("reply", "")
            self.assertLessEqual(len(rep.split()), 12, f"Yanıt gereksiz uzun ({q}): {rep}")
            self.assertIn("efendim", rep.lower(), f"Hitap eksik ({q}): {rep}")
            low_rep = rep.lower()
            for forbidden in ("nasıl yardımcı olabilirim", "destek olabilirim", "sistem tepsisinden"):
                self.assertNotIn(forbidden, low_rep, f"Chatbot kalıbı bulundu ({q}): {rep}")

        cleaned = enforce_jarvis_plain_text(
            "Özetlemek gerekirse, sistemler normal efendim. Başka bir sorunuz var mı? İyi çalışmalar dilerim.",
            max_sentences=2,
        )
        self.assertEqual(cleaned, "sistemler normal efendim.")

        instr = agent.proactive_advisor.get_persona_prompt_instruction()
        self.assertIn("8–22 kelime", BASE_SYSTEM_PROMPT)
        self.assertIn("Nasılsın?", BASE_SYSTEM_PROMPT)
        self.assertIn("8-22 kelime", instr)


if __name__ == "__main__":
    unittest.main()
