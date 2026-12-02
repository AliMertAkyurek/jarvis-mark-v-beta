"""
Jarvis Özellik 13 - 20 Kapsamlı Doğrulama Test Paketi (tests/test_features_13_to_20.py)
Neden: AGENTS.md kuralı gereği tüm yeni modüllerin (Gmail, Telegram/WhatsApp, Takvim,
Uzun Süreli Hafıza, Sesli Zamanlayıcı, Belge Özetleme, Klasör Düzenleyici ve Makro Senaryolar)
hem Guardrails güvenlik kurallarıyla hem de JarvisAgent orkestrasyonuyla uyumlu çalıştığını doğrular.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["JARVIS_TEST_MODE"] = "1"

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.guardrails import Guardrails, ActionStatus
from core.agent import JarvisAgent
from tools.folder_organizer import FolderOrganizer


class TestFeatures13To20(unittest.TestCase):
    def setUp(self):
        self.guardrails = Guardrails()
        self.agent = JarvisAgent(guardrails=self.guardrails)

    def test_13_gmail_agent_read_and_draft(self):
        """Özellik 13: Gmail okuma (ALLOWED) ve e-posta gönderme (CONFIRM_REQUIRED) kontrolü."""
        res_read = self.agent.process_input("Maillerimi oku")
        self.assertEqual(res_read["status"], "EXECUTED")
        self.assertEqual(res_read["action"], "read_emails")

        res_draft = self.agent.process_input("Ahmet Bey için toplantı mail taslağı hazırla")
        self.assertEqual(res_draft["status"], "EXECUTED")
        self.assertEqual(res_draft["action"], "draft_email")

        # Doğrudan gönderme onay gerektirmeli
        status, _ = self.guardrails.evaluate("send_email", {"to": "test@example.com", "subject": "Test", "body": "Merhaba"})
        self.assertEqual(status, ActionStatus.CONFIRM_REQUIRED)

    def test_14_messaging_telegram_and_whatsapp(self):
        """Özellik 14: Telegram bildirimi (ALLOWED) ve WhatsApp mesajı (CONFIRM_REQUIRED) kontrolü."""
        res_tg = self.agent.process_input("Telegram üzerinden sunucu yedeklemesi tamamlandı diye bildirim gönder")
        self.assertEqual(res_tg["status"], "EXECUTED")
        self.assertEqual(res_tg["action"], "send_telegram")

        res_wa = self.agent.process_input("WhatsApp üzerinden toplantı 15:00'te diye mesaj gönder")
        self.assertEqual(res_wa["status"], "CONFIRM_REQUIRED")
        self.assertEqual(res_wa["action"], "send_whatsapp")

        # WhatsApp masaüstü uygulaması mesaj oluşturma testi
        from tools.messaging_agent import messaging_agent
        wa_res = messaging_agent.send_whatsapp_message("05551234567", "Toplantı 15:00'te")
        self.assertIn("WhatsApp masaüstü", wa_res)
        self.assertIn("905551234567", wa_res)

    def test_14b_whatsapp_direct_recipient_and_phone_extraction(self):
        """WhatsApp mesajlarında kişi adı, yakınlık adı veya numara doğrudan ayrıştırılıp hedeflenmeli."""
        from tools.messaging_agent import messaging_agent

        p1 = self.agent._fast_detect_intent("whatsapp'tan Ahmet'e merhaba nasılsın diye mesaj gönder")
        self.assertEqual(p1["action"], "send_whatsapp")
        self.assertEqual(p1["params"]["recipient"], "Ahmet")
        self.assertEqual(p1["params"]["message"], "merhaba nasılsın")

        p2 = self.agent._fast_detect_intent("whatsapptan anneme akşam eve geliyorum yaz")
        self.assertEqual(p2["params"]["recipient"].lower(), "annem")
        self.assertEqual(p2["params"]["message"], "akşam eve geliyorum")

        p3 = self.agent._fast_detect_intent("Kaan Yılmaz'a whatsapp üzerinden yarın ara at")
        self.assertEqual(p3["params"]["recipient"], "Kaan Yılmaz")
        self.assertEqual(p3["params"]["message"], "yarın ara")

        p4 = self.agent._fast_detect_intent("whatsapptan 0532 123 45 67 numarasına yarın görüşürüz at")
        self.assertEqual(p4["params"]["phone"], "05321234567")
        self.assertEqual(p4["params"]["message"], "yarın görüşürüz")

        # Rehber kaydı + otomatik numara çözümleme testi
        messaging_agent.save_whatsapp_contact("Ahmet", "05329998877")
        wa_direct = messaging_agent.send_whatsapp_message("", "Selam Ahmet", recipient="Ahmet")
        self.assertIn("Ahmet", wa_direct)
        self.assertIn("Selam Ahmet", wa_direct)

    def test_15_calendar_add_and_list(self):
        """Özellik 15: Takvime etkinlik ekleme ve ajanda sorgulama."""
        res_add = self.agent.process_input("Yarın saat 14:00'e Mimari Değerlendirme Toplantısı ekle")
        self.assertEqual(res_add["status"], "EXECUTED")
        self.assertEqual(res_add["action"], "add_calendar_event")
        self.assertIn("Mimari Değerlendirme Toplantısı", res_add["reply"])

        res_list = self.agent.process_input("Yarın takvimimde ne var?")
        self.assertEqual(res_list["status"], "EXECUTED")
        self.assertEqual(res_list["action"], "list_calendar_events")
        self.assertIn("Mimari Değerlendirme Toplantısı", res_list["reply"])

    def test_16_long_term_memory(self):
        """Özellik 16: Uzun süreli hafızaya bilgi kaydetme ve geri çağırma."""
        res_save = self.agent.process_input("Bunu unutma: Kahvemi şekersiz ve sade severim")
        self.assertEqual(res_save["status"], "EXECUTED")
        self.assertEqual(res_save["action"], "save_memory")

        res_recall = self.agent.process_input("Hafızanda ne var?")
        self.assertEqual(res_recall["status"], "EXECUTED")
        self.assertEqual(res_recall["action"], "recall_memory")
        self.assertIn("Kahvemi şekersiz", res_recall["reply"])

    def test_17_voice_reminder_and_timer(self):
        """Özellik 17: Sesli zamanlayıcı kurma ve aktif zamanlayıcıları listeleme."""
        res_timer = self.agent.process_input("10 dakika sonra fırını kapatmamı hatırlat")
        self.assertEqual(res_timer["status"], "EXECUTED")
        self.assertEqual(res_timer["action"], "set_reminder")
        self.assertIn("10 dakika", res_timer["reply"])

        res_list = self.agent.process_input("Aktif hatırlatıcıları listele")
        self.assertEqual(res_list["status"], "EXECUTED")
        self.assertEqual(res_list["action"], "list_reminders")
        self.assertIn("fırını kapatmamı", res_list["reply"])

    def test_18_document_reader_and_security(self):
        """Özellik 18: Belge özetleme (izinli dizinde serbest, izinsiz dizinde yasak)."""
        res_doc = self.agent.process_input("AGENTS.md dosyasını özetle")
        self.assertEqual(res_doc["status"], "EXECUTED")
        self.assertEqual(res_doc["action"], "summarize_document")
        self.assertIn("AGENTS.md", res_doc["reply"])

        # Sistem dizinine erişim Guardrails tarafından engellenmeli
        status, _ = self.guardrails.evaluate("summarize_document", {"path": "C:\\Windows\\System32\\drivers\\etc\\hosts"})
        self.assertEqual(status, ActionStatus.FORBIDDEN)

    def test_19_folder_organizer_confirmation_and_sorting(self):
        """Özellik 19: Klasör düzenleyicinin onay istemesi ve dosyaları silmeden kategorize etmesi."""
        res_org = self.agent.process_input("İndirilenler klasörümü düzenle")
        self.assertEqual(res_org["status"], "CONFIRM_REQUIRED")
        self.assertEqual(res_org["action"], "organize_folder")

        # Geçici klasörde gerçek dosya taşıma testi
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / "fatura.pdf").write_text("pdf test", encoding="utf-8")
            (tmp_path / "foto.png").write_text("png test", encoding="utf-8")
            (tmp_path / "arsiv.zip").write_text("zip test", encoding="utf-8")

            organizer = FolderOrganizer()
            result_msg = organizer.organize_folder(str(tmp_path))
            self.assertIn("Toplam 3 dosya", result_msg)
            self.assertTrue((tmp_path / "Belgeler" / "fatura.pdf").exists())
            self.assertTrue((tmp_path / "Gorseller" / "foto.png").exists())
            self.assertTrue((tmp_path / "Arsivler" / "arsiv.zip").exists())

    def test_20_macro_scenarios(self):
        """Özellik 20: Günaydın ve Çalışma Modu makro senaryolarının çalışması."""
        res_work = self.agent.process_input("Çalışma modunu başlat")
        self.assertEqual(res_work["status"], "EXECUTED")
        self.assertEqual(res_work["action"], "run_macro")
        self.assertIn("Çalışma modu aktif edildi", res_work["reply"])

    def test_21_telemetry_and_spoken_error_summary(self):
        """Canlı CPU/RAM/GPU telemetrisinin ve kısa sesli hata kodu özetleyicisinin doğrulanması."""
        from tools.hardware_monitor import hardware_monitor
        from voice.tts import TTSEngine

        snap = hardware_monitor.get_snapshot()
        self.assertIn("cpu_percent", snap)
        self.assertIn("ram_percent", snap)
        self.assertIn("gpu_percent", snap)
        self.assertGreaterEqual(snap["ram_percent"], 0.0)

        long_err = "HATA: Bulut AI (Gemini) HTTP 429 döndürdü: { 'error': { 'code': 429, 'message': 'Resource has been exhausted' } }"
        spoken = TTSEngine.summarize_for_speech(long_err, status="ERROR")
        self.assertIn("429", spoken)
        self.assertIn("sağ panele", spoken)
        self.assertLess(len(spoken), len(long_err))


if __name__ == "__main__":
    unittest.main()

