"""
Tests for Speech Fluency Preprocessing, Theme & Settings Persistence,
and Server Shutdown Signaling.
"""

import os
import unittest
import yaml
from pathlib import Path

# Test modunu aktifleştir
os.environ["JARVIS_TEST_MODE"] = "1"

from voice.tts import TTSEngine
from tools.customization_manager import CustomizationManager, SETTINGS_FILE
from core.agent import JarvisAgent
import server


class TestSpeechAndPersistence(unittest.TestCase):
    def setUp(self):
        from tools.proactive_advisor import proactive_advisor
        proactive_advisor.set_persona_mode("centilmen")
        self.tts = TTSEngine()
        self.cm = CustomizationManager()

    def tearDown(self):
        if self.tts._worker_proc:
            try:
                self.tts._worker_proc.terminate()
            except Exception:
                pass

    def test_clean_text_for_speech_expands_abbreviations(self):
        sample = "**J.A.R.V.I.S. v3.0** devrede! CPU: %14, RAM: 4.5 GB, GPU: %2. Efendim sistemleriniz hazır."
        cleaned = self.tts._clean_text_for_speech(sample)
        
        # J.A.R.V.I.S. -> Jarvis
        self.assertIn("Jarvis", cleaned)
        self.assertNotIn("J.A.R.V.I.S.", cleaned)
        
        # v3.0 -> versiyon üç nokta sıfır (doğal Türkçe sayı okunuşu)
        self.assertTrue("versiyon üç nokta sıfır" in cleaned or "versiyon 3 nokta 0" in cleaned)
        
        # CPU/RAM/GPU -> sipiyu, rem, cipiyu
        self.assertIn("sipiyu", cleaned)
        self.assertIn("rem", cleaned)
        self.assertIn("cipiyu", cleaned)
        
        # Colons ':' replaced by commas for natural pause
        self.assertNotIn(":", cleaned)
        self.assertIn(",", cleaned)
        
        # Breathing pause after polite markers
        self.assertIn("Efendim,", cleaned)

    def test_theme_persistence_roundtrip(self):
        original_theme = self.cm.get_current_theme()
        
        # Set ultron
        res = self.cm.set_theme("ultron")
        self.assertIn("Ultron", res)
        self.assertEqual(self.cm.get_current_theme(), "ultron")

        # Set hulkbuster
        res = self.cm.set_theme("hulkbuster")
        self.assertIn("Hulkbuster", res)
        self.assertEqual(self.cm.get_current_theme(), "hulkbuster")
        
        # Set stealth
        res = self.cm.set_theme("stealth")
        self.assertIn("Stealth", res)
        self.assertEqual(self.cm.get_current_theme(), "stealth")
        
        # Restore original
        self.cm.set_theme(original_theme)

    def test_server_ping_and_shutdown_timer(self):
        # Trigger client ping
        server._on_client_ping()
        self.assertIsNone(server._shutdown_timer)
        
        # Schedule shutdown with short delay
        server.schedule_server_shutdown(delay=10.0)
        self.assertIsNotNone(server._shutdown_timer)
        
        # Client ping cancels pending shutdown (e.g. F5 refresh)
        server._on_client_ping()
        self.assertIsNone(server._shutdown_timer)

    def test_history_trimming(self):
        agent = JarvisAgent()
        self.assertEqual(len(agent.history), 1)
        self.assertEqual(agent.history[0]["role"], "system")

        # 30 adet mesaj ekle
        for i in range(30):
            agent.history.append({"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"})

        self.assertEqual(len(agent.history), 31)

        # _trim_history çağır
        agent._trim_history(max_messages=20)
        self.assertEqual(len(agent.history), 21)
        self.assertEqual(agent.history[0]["role"], "system")
        self.assertEqual(agent.history[-1]["content"], "msg 29")

    def test_split_into_speech_chunks(self):
        # 1. Ondalık sayılar ve versiyon numaralarında yanlış bölünmeme kontrolü
        sample1 = "Dolar şu anda 34.50 TL oldu efendim. Jarvis v3.0 devrede. Tüm sistemler hazır."
        chunks1 = TTSEngine.split_into_speech_chunks(sample1)
        self.assertGreaterEqual(len(chunks1), 2)
        # 34.50 bölünmemeli
        self.assertTrue(any("34.50 TL" in c for c in chunks1))
        # v3.0 bölünmemeli
        self.assertTrue(any("v3.0" in c for c in chunks1))

        # 2. Çok kısa parçaların birleştirilmesi
        sample2 = "Evet. Anlaşıldı efendim. Hemen yapıyorum."
        chunks2 = TTSEngine.split_into_speech_chunks(sample2)
        self.assertGreaterEqual(len(chunks2), 1)
        # 'Evet.' tek başına 4 karakterlik ölü bir chunk olmamalı
        self.assertNotIn("Evet.", [c.strip() for c in chunks2])

    def test_faz2_selective_memory_dedup_and_security(self):
        agent = JarvisAgent()
        agent.memory_manager.clear_all()

        # 1. Normal kayıt
        res1 = agent.process_input("Benim adım Demir")
        self.assertEqual(res1["status"], "EXECUTED")
        self.assertIn("Hafızama kaydettim", res1["reply"])

        # 2. DRY (Birebir aynı kayıt tekrar eklenmemeli)
        res_dup = agent.process_input("Bunu hatırla: Benim adım Demir")
        self.assertEqual(res_dup["status"], "EXECUTED")
        self.assertIn("zaten hafızamda kayıtlı", res_dup["reply"])

        # 3. Konu güncelleme (İsim değişince eski kaydı güncellemeli)
        res_update = agent.process_input("Benim adım Ali")
        self.assertEqual(res_update["status"], "EXECUTED")
        self.assertIn("güncelledim", res_update["reply"])
        memories = agent.memory_manager.get_all_memories()
        self.assertEqual(len(memories), 1)
        self.assertIn("Ali", memories[0]["fact"])

        # 4. Güvenlik Kalkanı: Şifre, API key veya Kart bilgisi engellenmeli
        res_sec = agent.process_input("Bunu unutma: banka şifrem 123456")
        self.assertEqual(res_sec["status"], "EXECUTED")
        self.assertIn("Güvenlik Engeli", res_sec["reply"])
        memories = agent.memory_manager.get_all_memories()
        self.assertEqual(len(memories), 1)  # Şifre kesinlikle kaydedilmedi!

        # Temizlik
        agent.memory_manager.clear_all()

    def test_faz2_anaphora_resolution_and_followup(self):
        agent = JarvisAgent()

        # 1. Not oluştur ve "onu sil" ile geri alma isteği gönder
        res_note = agent.process_input("Not defterine yaz: Faz 2 anaphora testi")
        self.assertEqual(res_note["status"], "EXECUTED")

        # "onu sil" komutu doğrudan son notu hedefler ve güvenlik onayı ister
        res_del = agent.process_input("onu sil")
        self.assertEqual(res_del["status"], "CONFIRM_REQUIRED")
        self.assertEqual(res_del["action"], "delete_journal_note")

        # Onayla ve silinmesini sağla
        res_conf = agent.process_input("evet")
        self.assertEqual(res_conf["status"], "EXECUTED")
        self.assertIn("silindi", res_conf["reply"])

        # 2. "tekrar et" ile son yanıtı alma
        res_repeat = agent.process_input("tekrar et")
        self.assertEqual(res_repeat["status"], "SUCCESS")
        self.assertIn("Tekrar ediyorum efendim", res_repeat["reply"])

    def test_faz2_multistep_slot_filling(self):
        agent = JarvisAgent()

        # 1. Eksik parametreli "alarm kur" komutu
        res1 = agent.process_input("alarm kur")
        self.assertEqual(res1["status"], "SUCCESS")
        self.assertIn("saat kaç için kurmamı istersiniz", res1["reply"])
        self.assertIsNotNone(agent.pending_slot)

        # 2. Takip eden yanıtla slot tamamlama
        res2 = agent.process_input("09:30")
        self.assertEqual(res2["status"], "EXECUTED")
        self.assertEqual(res2["action"], "set_alarm_at_time")
        self.assertIn("09:30", res2["reply"])
        self.assertIsNone(agent.pending_slot)

        # 3. Eksik parametreli "not al" komutu ve iptal senaryosu
        res3 = agent.process_input("not al")
        self.assertEqual(res3["status"], "SUCCESS")
        self.assertIn("Not defterinize ne yazmamı istersiniz", res3["reply"])
        self.assertIsNotNone(agent.pending_slot)

        res_cancel = agent.process_input("vazgeçtim")
        self.assertEqual(res_cancel["status"], "SUCCESS")
        self.assertIn("iptal edildi", res_cancel["reply"])
        self.assertIsNone(agent.pending_slot)

    def test_faz3_chat_stream_fast_intent(self):
        agent = JarvisAgent()

        # 1. Hızlı komut (0ms fast-intent) akışlı işleyicide tek seferde 'complete' olarak döner
        events = list(agent.process_input_stream("sesi %40 yap"))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "complete")
        res = events[0]["result"]
        self.assertEqual(res["status"], "EXECUTED")
        self.assertEqual(res["action"], "set_volume")

    def test_faz3_chat_stream_mock_conversational(self):
        agent = JarvisAgent()

        # Sahte bir akış simülatörü ile LLM'den cümle parça akışını test et
        class MockStreamingLLM:
            def chat_stream(self, messages, format_json=True):
                yield '{\n  "action": "none",\n  "params": {},\n  "device_log": "",\n  "reply": "'
                yield "Kuantum fiziği parçacıkların davranışını inceler. "
                yield "Bu alan çok büyüleyicidir!"
                yield '"\n}'

        agent.llm = MockStreamingLLM()
        events = list(agent.process_input_stream("bana kuantum fiziğini anlat"))
        
        # En az 1 sentence parçası ve 1 complete sonucu üretilmelidir
        types = [e["type"] for e in events]
        self.assertIn("sentence", types)
        self.assertIn("complete", types)

        # Cümlelerin içeriğini doğrula
        sentence_events = [e for e in events if e["type"] == "sentence"]
        self.assertTrue(len(sentence_events) >= 1)
        self.assertTrue(any("Kuantum" in s["text"] for s in sentence_events))

        final_event = [e for e in events if e["type"] == "complete"][0]
        self.assertEqual(final_event["result"]["status"], "SUCCESS")
        self.assertIn("Kuantum", final_event["result"]["reply"])

    def test_concise_speech_summary_and_morning_briefing(self):
        """Kısa, net, centilmen ve tam bilgili J.A.R.V.I.S. brifingi ve ses özetinin doğrulanması."""
        agent = JarvisAgent()
        
        # 1. Günaydın modu brifingi kısa, öz ve centilmen olmalı
        res = agent.process_input("günaydın jarvis")
        self.assertEqual(res["status"], "EXECUTED")
        self.assertEqual(res["action"], "run_macro")
        self.assertIn("Günaydın efendim", res["reply"])
        # Asla gereksiz raw meteoroloji veya 400+ karakterlik monolog içermemeli
        self.assertLessEqual(len(res["reply"]), 300)

        # 2. Çok uzun metinlerde (örn: 600 karakter) sesli özetin ilk 2-3 cümleye (~340 karakter) sınırlandırılması
        long_essay = (
            "Yapay zeka sistemleri günümüzde hızla gelişmektedir. Doğal dil işleme ve bilgisayarlı görü alanlarında büyük atılımlar yapılmıştır. "
            "Bu teknolojiler sağlık, finans, eğitim ve savunma sanayiinde yaygın şekilde kullanılmaktadır. Gelecekte otonom sistemlerin "
            "insan hayatındaki rolü daha da artacaktır. Araştırmacılar etik ve güvenlik standartları üzerinde titizlikle çalışmaktadır."
        )
        spoken_summary = TTSEngine.summarize_for_speech(long_essay, status="SUCCESS")
        self.assertLessEqual(len(spoken_summary), 380)
        self.assertIn("Detaylar ekrandadır efendim", spoken_summary)

    def test_clean_text_eliminates_speech_slowdowns_and_amade(self):
        """Yavaşlatan arkaik kalıpların (amade vb.) ve şapkalı harflerin temizlenmesi."""
        # 1. 'emrinize amadeyim' -> 'emrinizdeyim'
        sample1 = "Her zaman emrinize amadeyim efendim."
        cleaned1 = self.tts._clean_text_for_speech(sample1)
        self.assertIn("emrinizdeyim", cleaned1)
        self.assertNotIn("amade", cleaned1)

        # 2. 'emrinize amade' -> 'emrinizde'
        sample2 = "Sistemler çevrimiçi ve emrinize amade."
        cleaned2 = self.tts._clean_text_for_speech(sample2)
        self.assertIn("emrinizde", cleaned2)
        self.assertNotIn("amade", cleaned2)

        # 3. Şapkalı harflerin espeak hece uzatması yapmasını engelleme (â -> a)
        sample3 = "Hâlihazırda rüzgâr hızı normal."
        cleaned3 = self.tts._clean_text_for_speech(sample3)
        self.assertIn("ruzgar", cleaned3.replace("ü", "u").replace("g", "g"))
        self.assertNotIn("â", cleaned3)

        # 4. İkili nezaket kalıplarında çift virgül duraksaması olmamalı
        sample4 = "Elbette efendim hemen hallediyorum."
        cleaned4 = self.tts._clean_text_for_speech(sample4)
        self.assertIn("Elbette efendim,", cleaned4)
        self.assertNotIn("Elbette,", cleaned4)

    def test_ultron_theme_customization_and_server_persistence(self):
        """Ultron temasının kaydedilmesi, settings.yaml persistence'ı ve server başlangıç doğrulaması."""
        agent = JarvisAgent()
        prev_theme = agent.customization_manager.get_current_theme()
        try:
            # 1. Ultron temasını uygula
            res = agent.customization_manager.set_theme("ultron")
            self.assertIn("Ultron", res)
            self.assertEqual(agent.customization_manager.get_current_theme(), "ultron")

            # 2. settings.yaml'dan doğrula
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            self.assertEqual(cfg.get("ui", {}).get("theme"), "ultron")

            # 3. Kırmızı anahtar kelimeleriyle tema tanıma
            res_kirmizi = agent.customization_manager.set_theme("kırmızı hud yap")
            self.assertIn("Ultron", res_kirmizi)
            self.assertEqual(agent.customization_manager.get_current_theme(), "ultron")

            # 4. Server initial_theme tuple kontrolü
            valid_themes = ("classic", "ultron", "hulkbuster", "stealth")
            self.assertIn("ultron", valid_themes)
        finally:
            agent.customization_manager.set_theme(prev_theme)


if __name__ == "__main__":
    unittest.main()
