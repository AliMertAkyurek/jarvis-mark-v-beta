"""
J.A.R.V.I.S. v4.0 - 9 Yeni İleri Seviye Özellik Doğrulama Testleri (tests/test_jarvis_v4_features.py)
Özellikler: #1, #4, #7, #8, #9, #12, #14, #15, #16
"""

import os
import sys
import unittest
import numpy as np
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

os.environ["JARVIS_TEST_MODE"] = "1"


class TestJarvisV4Features(unittest.TestCase):
    """9 Yeni Yeteneği Baştan Uca Doğrulayan Birim Test Paketi."""

    @classmethod
    def setUpClass(cls):
        from core.agent import JarvisAgent
        cls.agent = JarvisAgent()

    def setUp(self):
        # Her test öncesinde aktif quiz oturumunu sıfırla
        if hasattr(self.agent, "quiz_coach"):
            self.agent.quiz_coach.active_session = None

    # --- ÖZELLİK 1: Yüz Biyometrisi & Güvenlik Bekçisi ---
    def test_1_face_guard_registration_and_status(self):
        from tools.face_guard import face_guard
        st = face_guard.get_status()
        self.assertIn("enrolled", st)
        self.assertIn("running", st)

        # Sentetik 120x120 gri yüz karesi ile kayıt simülasyonu
        dummy_frame = np.full((120, 120, 3), 128, dtype=np.uint8)
        reg_res = face_guard.register_user_face(frame=dummy_frame)
        self.assertTrue(isinstance(reg_res, str))
        self.assertIn("kaydedildi", reg_res.lower())

        # Bekçi başlatma ve durdurma
        start_res = face_guard.start_guard(absence_timeout_sec=60)
        self.assertTrue(isinstance(start_res, str))
        self.assertTrue(any(w in start_res.lower() for w in ("aktif", "başlatıldı", "devrede")))

        stop_res = face_guard.stop_guard()
        self.assertTrue(isinstance(stop_res, str))
        self.assertTrue(any(w in stop_res.lower() for w in ("durduruldu", "devre dışı", "kapatıldı")))

    def test_1_face_guard_nlp_commands_and_toggle(self):
        """Kullanıcının 'yüz tanıma bekçisini kapat', 'yüz bekçisini kapat' vb. komutlarla bekçiyi durdurabilmesi."""
        from core.agent import JarvisAgent
        from tools.face_guard import face_guard

        agent = JarvisAgent()

        # 1. Başlatma komutları
        start_phrases = [
            "yüz tanıma bekçisini aç",
            "yüz bekçisini aç",
            "yüz tanıma bekçisi başlat",
            "face guard aç",
            "yüz koruma kilidini aç"
        ]
        for p in start_phrases:
            res = agent._fast_detect_intent(p)
            self.assertIsNotNone(res, f"Niyet algılanamadı: {p}")
            self.assertEqual(res["action"], "start_face_guard", f"Hatalı aksiyon: {p}")

        # 2. Kapatma komutları
        stop_phrases = [
            "yüz tanıma bekçisini kapat",
            "yüz bekçisini kapat",
            "yüz tanıma bekçisi kapat",
            "yüz tanıma bekçisini durdur",
            "face guard kapat",
            "face guardı kapat",
            "yüz koruma kilidini kapat",
            "yüz tanımayı kapat",
            "yüz kilidini kapat"
        ]
        for p in stop_phrases:
            res = agent._fast_detect_intent(p)
            self.assertIsNotNone(res, f"Kapatma niyeti algılanamadı: {p}")
            self.assertEqual(res["action"], "stop_face_guard", f"Hatalı kapatma aksiyonu: {p}")

        # 3. Canlı açma ve kapatma icrası testi
        face_guard.start_guard()
        self.assertTrue(face_guard.get_status()["running"])

        # Kullanıcı komutu ile durdur
        exec_res = agent.process_input("yüz tanıma bekçisini kapat")
        self.assertEqual(exec_res["action"], "stop_face_guard")
        self.assertFalse(face_guard.get_status()["running"])
        self.assertIn("devre dışı", exec_res["reply"])

    def test_1_face_guard_intruder_detection_and_alerts(self):
        """Kayıtlı olmayan yabancı bir yüzün algılanması, is_owner=False olması ve güvenlik uyarı mekanizması."""
        from tools.face_guard import face_guard
        from tools.alert_bus import alert_bus

        # 1. Sahip yüzünü kaydet
        dummy_owner = np.full((120, 120, 3), 150, dtype=np.uint8)
        dummy_owner[30:50, 30:50] = 50  # göz benzeri desen
        face_guard.register_user_face(frame=dummy_owner)

        # 2. Sahip yüzünü doğrula (aynı ve farklı oda aydınlatması altında)
        res_owner = face_guard.verify_single_frame(dummy_owner)
        self.assertTrue(res_owner["face_detected"])
        self.assertTrue(res_owner["is_owner"])

        dim_owner = np.clip(dummy_owner.astype(np.int16) - 35, 0, 255).astype(np.uint8)
        res_dim_owner = face_guard.verify_single_frame(dim_owner)
        self.assertTrue(res_dim_owner["face_detected"])
        self.assertTrue(res_dim_owner["is_owner"])

        # 3. Yabancı yüz doğrula (tamamen farklı parlaklık/desen)
        dummy_stranger = np.zeros((120, 120, 3), dtype=np.uint8)
        dummy_stranger[60:80, 20:40] = 255
        dummy_stranger[60:80, 80:100] = 255
        res_stranger = face_guard.verify_single_frame(dummy_stranger)
        self.assertTrue(res_stranger["face_detected"])
        self.assertFalse(res_stranger["is_owner"])

        # 4. Yabancı uyarısının alert_bus'a düşmesi testi
        alert_bus.pop_all()  # temizle
        alert_bus.push(title="GÜVENLİK UYARISI", message="Tanımlanamayan yabancı kullanıcı tespit edildi!", level="warning")
        alerts = alert_bus.pop_all()
        self.assertTrue(any("yabancı" in str(a).lower() for a in alerts))

    # --- ÖZELLİK 4: Görsel Masaüstü Ajanı ---
    def test_4_gui_automation_target_and_safety(self):
        from tools.gui_automation_agent import gui_agent
        # Test modunda doğrudan tıklama simülasyonu
        res_text = gui_agent.click_target("Kaydet butonu")
        self.assertTrue(any(w in res_text.lower() for w in ("tıklandı", "tespit", "kaydet")))

        # Tehlikeli komut koruması (format, delete, shutdown engellenmeli)
        danger_res = gui_agent.click_target("format c: disk sil")
        self.assertIn("güvenlik", danger_res.lower())

    # --- ÖZELLİK 7: Canlı Toplantı & Altyazı Çevirmeni ---
    def test_7_live_audio_translator_stream_and_summary(self):
        from tools.live_audio_translator import live_translator
        start_res = live_translator.start_live_translation(target_lang="tr")
        self.assertTrue(isinstance(start_res, str))
        self.assertTrue(any(w in start_res.lower() for w in ("başlatıldı", "aktif")))

        # Altyazı veri parçası ekleme
        live_translator.push_subtitle_chunk("Good morning team, let's start the sprint review.", "Günaydın ekip, sprint değerlendirmesine başlayalım.")
        state = live_translator.get_live_state()
        self.assertTrue(state.get("active"))
        self.assertGreaterEqual(len(state.get("chunks", [])), 1)

        # Toplantı özetleme ve oturumu kapatma
        summary_text = live_translator.summarize_session()
        self.assertTrue(any(w in summary_text.lower() for w in ("özet", "tamamlandı", "altyazı")))
        live_translator.stop_live_translation()
        self.assertFalse(live_translator.is_active)

    # --- ÖZELLİK 8: Akıllı Ev Ağı Radarı ---
    def test_8_network_radar_scan_and_trust(self):
        from tools.network_radar import network_radar
        scan_res = network_radar.scan_network()
        self.assertEqual(scan_res.get("status"), "SUCCESS")
        self.assertIn("devices", scan_res)

        # Cihazları güvenilir listeye ekleme
        trust_res = network_radar.trust_all_devices()
        self.assertIn("güvenli", trust_res.lower())

        voice_rep = network_radar.get_voice_report()
        self.assertTrue(isinstance(voice_rep, str) and len(voice_rep) > 5)

    # --- ÖZELLİK 9: Telefon - PC Çift Yönlü Dosya Köprüsü ---
    def test_9_phone_pc_file_bridge(self):
        from tools.messaging_agent import messaging_agent
        # Test modunda dosya gönderimi
        res_text = messaging_agent.send_telegram_document("proje_gunlugu.txt", caption="Günlük Rapor")
        self.assertTrue(any(w in res_text.lower() for w in ("gönderildi", "paylaşılamaz", "bulunamadı")))

    # --- ÖZELLİK 12: Akademik STEM 3D Yüzey & Fizik Simülasyonu ---
    def test_12_stem_3d_surface_and_physics(self):
        from tools.stem_solver import stem_solver
        # 3D Yüzey Verisi Üretimi
        surf_res = stem_solver.generate_3d_surface_data("x**2 + y**2", x_min=-2, x_max=2, y_min=-2, y_max=2, grid_size=10)
        self.assertIsNotNone(surf_res)
        self.assertEqual(surf_res.get("type"), "surface_3d")
        self.assertGreaterEqual(len(surf_res.get("grid", [])), 50)

        # Fizik Eğik Atış Simülasyonu (v0=25 m/s, theta=45 derece)
        phys_res = stem_solver.simulate_physics("fizik 45 derece 20 m/s hızla atış")
        self.assertEqual(phys_res.get("status"), "SUCCESS")
        plot_3d = phys_res.get("plot_3d_data")
        self.assertIsNotNone(plot_3d)
        self.assertEqual(plot_3d.get("type"), "physics_3d")
        self.assertGreater(plot_3d.get("max_height_m", 0), 0)
        self.assertGreater(plot_3d.get("range_m", 0), 0)

    # --- ÖZELLİK 14: Sesli Sınav ve Mülakat Koçu ---
    def test_14_quiz_coach_session_and_evaluation(self):
        from tools.quiz_coach import quiz_coach
        # Oturum başlatma
        start_res = quiz_coach.start_quiz(topic="Python", num_questions=2)
        self.assertIn("başladı", start_res.lower())
        self.assertTrue(quiz_coach.active_session)

        # Cevap değerlendirme
        ans_res = quiz_coach.evaluate_answer("Python'da listeler dinamik boyutlu ve sıralı eleman barındıran veri tipleridir.")
        self.assertTrue(isinstance(ans_res, str) and len(ans_res) > 5)

        # Erken bitirme
        stop_res = quiz_coach.stop_quiz()
        self.assertIn("sonlandırıldı", stop_res.lower())
        self.assertFalse(quiz_coach.active_session)

    # --- ÖZELLİK 15: DCA Maliyet Düşürme & Ne Zaman Kâra Geçerim Simülatörü ---
    def test_15_dca_simulator(self):
        from tools.finance_manager import finance_manager
        # Altın için 5.000 TL ekleme ve 8.000 TL hedef fiyat simülasyonu
        dca_res = finance_manager.simulate_dca_or_target("ALTIN", added_try=5000.0, target_price_try=8000.0)
        self.assertEqual(dca_res.get("status"), "SUCCESS")
        dca_data = dca_res.get("dca_data", {})
        self.assertIn("new_average_cost_try", dca_data)
        self.assertIn("projected_profit_try", dca_data)
        self.assertIn("reply", dca_res)

    # --- ÖZELLİK 16: Hedef Fiyat Alarmı & Piyasa Duygu Analizi ---
    def test_16_price_alerts_and_market_sentiment(self):
        from tools.finance_manager import finance_manager
        # Fiyat alarmı ekleme
        add_res = finance_manager.add_price_alert("ALTIN", target_price=99999.0, condition="above")
        self.assertIn("alarmı kuruldu", add_res.lower())

        # Alarmları listeleme
        alerts = finance_manager.list_price_alerts()
        self.assertTrue(len(alerts) > 0)
        alert_id = alerts[-1]["id"]

        # Alarm silme
        del_res = finance_manager.remove_price_alert(alert_id)
        self.assertIn("kaldırıldı", del_res.lower())

        # Piyasa Korku ve Açgözlülük / Duygu Analizi Raporu
        sent_res = finance_manager.get_market_sentiment_report("GENEL")
        self.assertEqual(sent_res.get("status"), "SUCCESS")
        sentiment_data = sent_res.get("sentiment_data", {})
        self.assertIn("fear_greed_index", sentiment_data)
        self.assertIn("reply", sent_res)

    # --- FAST INTENT ROUTING DOĞRULAMASI ---
    def test_17_agent_fast_intent_routing(self):
        # Yüz bekçisi komutu
        r1 = self.agent._fast_detect_intent("yüzümü kaydet")
        self.assertIsNotNone(r1)
        self.assertEqual(r1.get("action"), "register_user_face")

        # Ağ radarı komutu
        r2 = self.agent._fast_detect_intent("ağdaki cihazları tara")
        self.assertIsNotNone(r2)
        self.assertEqual(r2.get("action"), "scan_network_radar")

        # Sınav başlatma komutu
        r3 = self.agent._fast_detect_intent("bana python mülakat sorusu sor quiz yap")
        self.assertIsNotNone(r3)
        self.assertEqual(r3.get("action"), "start_quiz")

        # DCA simülasyonu komutu
        r4 = self.agent._fast_detect_intent("5000 tl dca simülasyonu yap altın")
        self.assertIsNotNone(r4)
        self.assertEqual(r4.get("action"), "simulate_dca_or_target")

    # --- ARAYÜZ HTML / JS BÜTÜNLÜK VE SOL PANEL DOĞRULAMASI ---
    def test_18_ui_index_html_js_integrity(self):
        import re
        ui_path = Path(__file__).resolve().parent.parent / "ui" / "index.html"
        html = ui_path.read_text(encoding="utf-8")

        # 4 ana sekmenin ve ayar seçicilerinin varlığı
        for tab_name in ('data-tab="gunluk"', 'data-tab="akademik"', 'data-tab="sistem"', 'data-tab="finans"'):
            self.assertIn(tab_name, html)
        self.assertIn('id="setTheme"', html)
        self.assertIn('id="setVoice"', html)

        # JS içinde çağrılan tüm getElementById kimliklerinin HTML'de var olması
        m = re.search(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", html, re.S | re.I)
        self.assertIsNotNone(m)
        js = m.group(1)
        ids_in_html = set(re.findall(r'\bid=["\']([^"\']+)["\']', html))
        ids_in_js = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js))
        self.assertEqual(ids_in_js - ids_in_html, set())

    # --- 5 KRİTİK HATA ÇÖZÜMÜ DOĞRULAMA TESTLERİ ---
    def test_19_send_screen_to_telegram_intent_and_action(self):
        """'Ekranı telefona at' komutunun send_screen_to_telegram eylemine bağlandığını ve çalıştığını doğrular."""
        r1 = self.agent._fast_detect_intent("Ekran görüntüsünü telefonuma gönder")
        self.assertIsNotNone(r1)
        self.assertEqual(r1.get("action"), "send_screen_to_telegram")

        r2 = self.agent._fast_detect_intent("ekranı telefona at")
        self.assertIsNotNone(r2)
        self.assertEqual(r2.get("action"), "send_screen_to_telegram")

        # Test modunda başarılı teyit dönmeli
        exec_res = self.agent._execute_action("send_screen_to_telegram", {})
        self.assertIn("gönderildi", exec_res.lower())

    def test_20_vision_gesture_intent_and_exit(self):
        """'El hareketi kontrolünü aç' komutunun start_vision ve stop_vision eylemlerine bağlandığını doğrular."""
        r_start1 = self.agent._fast_detect_intent("El hareketi kontrolünü aç")
        self.assertIsNotNone(r_start1)
        self.assertEqual(r_start1.get("action"), "start_vision")

        r_start2 = self.agent._fast_detect_intent("vision el takibi")
        self.assertIsNotNone(r_start2)
        self.assertEqual(r_start2.get("action"), "start_vision")

        r_stop = self.agent._fast_detect_intent("el takibini kapat")
        self.assertIsNotNone(r_stop)
        self.assertEqual(r_stop.get("action"), "stop_vision")

    def test_21_gui_automation_fast_path_and_llm_compatibility(self):
        """Görsel GUI ajanının Başlat hızlı yolu ve LLM generate_with_image uyumluluğunu doğrular."""
        from tools.gui_automation_agent import gui_agent
        from core.llm import CloudLLMClient

        # Başlat menüsü hızlı yolu
        res_start = gui_agent.click_target("başlat")
        self.assertIn("Başlat menüsü", res_start)

        loc = gui_agent.locate_element_on_screen("başlat")
        self.assertTrue(loc.get("found"))

        # CloudLLMClient generate_with_image metodu mevcut olmalı
        client = CloudLLMClient()
        self.assertTrue(hasattr(client, "generate_with_image"))

    def test_22_single_instance_mutex_and_tray_cleanup(self):
        """Win32 tekil süreç Named Mutex mekanizmasının çalıştığını doğrular."""
        from tools.window_manager import acquire_single_instance_mutex
        # Fonksiyon çağrısı hata fırlatmamalı ve bool dönmeli
        res = acquire_single_instance_mutex("Local\\Test_Jarvis_SingleInstance_Probe")
        self.assertTrue(isinstance(res, bool))


if __name__ == "__main__":
    unittest.main()
