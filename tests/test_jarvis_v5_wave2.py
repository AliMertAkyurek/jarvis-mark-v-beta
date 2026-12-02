"""
tests/test_jarvis_v5_wave2.py - J.A.R.V.I.S. v5.0 (Mark XC - İkinci Dalga) Doğrulama Testleri
Kapsam:
- Özellik #23: Object & PCB Scanner (Kameradan nesne, kitap, QR ve devre tarayıcı)
- Özellik #28: Academic Exam Strategist (Sınav geri sayım & otomatik çalışma planı)
- Özellik #36: Holographic Mini-Widget Mode (Always-on-Top mini ark reaktörü)
- Özellik #37: AI Agent Council (Jarvis + Friday + Ultron 3 sesli tartışma ve karar modu)
- Özellik #38: Daily Debrief & Productivity Scorer (0-100 Stark gün sonu karnesi)
- Güvenlik ve Hızlı Niyet Yönlendirme (config/policy.yaml & core/agent.py)
"""

import datetime
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

os.environ["JARVIS_TEST_MODE"] = "1"


class TestJarvisV5Wave2Features(unittest.TestCase):
    """5 Yeni Nesil Yeteneği Kapsamlı Şekilde Doğrulayan Birim Test Paketi."""

    @classmethod
    def setUpClass(cls):
        from core.agent import JarvisAgent
        cls.agent = JarvisAgent()

    def setUp(self):
        # Test izolasyonu için test dizinindeki geçici JSON dosyalarını temizle
        from tools.json_store import get_data_file_path
        for fname in ["exams_schedule.json", "daily_scores_history.json"]:
            p = get_data_file_path(fname)
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

    def tearDown(self):
        from tools.json_store import get_data_file_path
        for fname in ["exams_schedule.json", "daily_scores_history.json"]:
            p = get_data_file_path(fname)
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

    # =========================================================================
    # 1. ÖZELLİK #23: NESNE, KİTAP, QR VE PCB DEVRE TARAYICI
    # =========================================================================
    def test_feature_23_object_pcb_scanner(self):
        from tools.object_pcb_scanner import ObjectPCBScanner, object_pcb_scanner
        from tools.camera_manager import camera_manager

        scanner = ObjectPCBScanner()

        # 1.1 Sentetik devre karesi ile tarama
        scan_res = scanner.scan_camera_object()
        self.assertEqual(scan_res["status"], "success")
        self.assertIn("spoken_reply", scan_res)
        self.assertTrue(len(scan_res["spoken_reply"]) > 5)

        # 1.2 Kamera güvenli serbest bırakma kontrolü (Kamera kilidi kalmamalı)
        self.assertNotIn("object_scanner", camera_manager.active_consumers)

        # 1.3 QR Kod Çözümleme Testi
        # Boş karede QR bulunmamalı
        empty_frame = np.full((100, 100, 3), 128, dtype=np.uint8)
        found, data = scanner.detect_qr_code(empty_frame)
        self.assertFalse(found)
        self.assertEqual(data, "")

        # Test kamerasız / sentetik ortamda tarayıcı singleton kontrolü
        res_single = object_pcb_scanner.scan_camera_object()
        self.assertEqual(res_single["status"], "success")

    # =========================================================================
    # 2. ÖZELLİK #28: AKADEMİK SINAV GERİ SAYIM & ÇALIŞMA STRATEJİSTİ
    # =========================================================================
    def test_feature_28_exam_strategist(self):
        from tools.exam_strategist import ExamStrategist, exam_strategist

        strat = ExamStrategist()

        # 2.1 Doğal Türkçe Tarih Çözümleyici
        today = datetime.date.today()
        d_10 = strat.parse_natural_date("10 gün sonra")
        self.assertEqual(d_10, today + datetime.timedelta(days=10))

        d_yarin = strat.parse_natural_date("yarın")
        self.assertEqual(d_yarin, today + datetime.timedelta(days=1))

        d_iso = strat.parse_natural_date("2026-12-15")
        self.assertEqual(d_iso, datetime.date(2026, 12, 15))

        # Modelin eski eğitim yılı uydurması (örn 2025) durumunda otomatik ileri yıl düzeltmesi
        d_past_iso = strat.parse_natural_date("2025-04-26")
        self.assertGreater(d_past_iso, today)

        # 2 hafta sonra sınavım var doğal cümle testi
        res_2_hafta = strat.add_exams_batch("2 hafta sonra matematik sınavım var")
        self.assertEqual(res_2_hafta["status"], "success")
        self.assertEqual(res_2_hafta["days_left"], 14)
        self.assertEqual(res_2_hafta["exam"]["title"], "Matematik")

        # 2.2 Sınav Ekleme
        add_res = strat.add_exam(
            title="Fizik 101 Vizesi",
            exam_date="10 gün sonra",
            topics="Kinematik, Dinamik, İş-Güç-Enerji",
            difficulty="orta",
        )
        self.assertEqual(add_res["status"], "success")
        self.assertEqual(add_res["days_left"], 10)
        self.assertIn("Fizik 101 Vizesi", add_res["spoken_reply"])

        # 2.3 Sınav Listesi & İlerleme Yüzdesi
        listing = strat.list_upcoming_exams()
        self.assertEqual(listing["status"], "success")
        self.assertTrue(len(listing["exams"]) >= 1)
        ex = listing["exams"][0]
        self.assertEqual(ex["title"], "Fizik 101 Vizesi")
        self.assertEqual(ex["total_topics"], 3)
        self.assertEqual(ex["completed_topics"], 0)
        self.assertEqual(ex["progress_pct"], 0)

        # 2.4 Günlük Otomatik Çalışma & Pomodoro Planı
        plan = strat.generate_daily_study_plan()
        self.assertEqual(plan["status"], "success")
        self.assertEqual(plan["target_exam"], "Fizik 101 Vizesi")
        self.assertEqual(plan["focus_topic"], "Kinematik")
        self.assertTrue(plan["recommended_pomodoros"] >= 1)
        self.assertTrue(plan["focus_minutes"] >= 25)
        self.assertIn("Pomodoro", plan["spoken_reply"])

        # 2.5 Konu Tamamlama ve Hazırlık Yüzdesi Artışı
        comp_res = strat.mark_topic_completed("Fizik", "Kinematik")
        self.assertEqual(comp_res["status"], "success")
        self.assertEqual(comp_res["progress_pct"], 33)

        # 2.6 Sıralı / Çoklu Sınav Ekleme (Batch Exam Parsing)
        strat.store.save([])
        batch_res = strat.add_exams_batch("25 kasım matematik, 28 kasım fizik ve 2 aralık kimya")
        self.assertEqual(batch_res["status"], "success")
        self.assertEqual(batch_res["batch_count"], 3)
        self.assertIn("efendim", batch_res["spoken_reply"])
        self.assertNotIn("Sir", batch_res["spoken_reply"])
        saved_exams = strat.store.load()
        self.assertEqual(len(saved_exams), 3)
        titles = [e["title"].lower() for e in saved_exams]
        self.assertTrue(any("matematik" in t for t in titles))
        self.assertTrue(any("fizik" in t for t in titles))
        self.assertTrue(any("kimya" in t for t in titles))

        # 2.7 Sınav Silme
        del_res = strat.remove_exam("Fizik")
        self.assertEqual(del_res["status"], "success")
        self.assertIn("efendim", del_res["spoken_reply"])
        self.assertNotIn("Sir", del_res["spoken_reply"])

    # =========================================================================
    # 3. ÖZELLİK #36: HOLOGRAFİK MASAÜSTÜ MİNİ-WIDGET MODU
    # =========================================================================
    def test_feature_36_window_manager_mini_widget(self):
        from tools.window_manager import WindowManager, window_manager

        wm = WindowManager()
        self.assertFalse(wm.is_mini_widget)

        # 3.1 Mini moda geçiş (Always-on-Top açılır)
        ok_enable = wm.set_mini_widget_mode(True)
        self.assertTrue(ok_enable)
        self.assertTrue(wm.is_mini_widget)

        # 3.2 Normal HUD moduna dönüş (Always-on-Top kalkar)
        ok_disable = wm.set_mini_widget_mode(False)
        self.assertTrue(ok_disable)
        self.assertFalse(wm.is_mini_widget)

        # 3.3 Sıralı Geçiş (Toggle)
        wm.toggle_mini_widget()
        self.assertTrue(wm.is_mini_widget)
        wm.toggle_mini_widget()
        self.assertFalse(wm.is_mini_widget)

        from tools.window_manager import _get_work_area
        wl, wt, wr, wb = _get_work_area()
        self.assertGreater(wr - wl, 200)
        self.assertGreater(wb - wt, 200)
        self.assertGreaterEqual(WindowManager.MINI_WIDGET_WIDTH, 380)
        self.assertGreaterEqual(WindowManager.MINI_WIDGET_HEIGHT, 110)

    # =========================================================================
    # 4. ÖZELLİK #37: ÇOKLU AJAN KONSEYİ (J.A.R.V.I.S. + F.R.I.D.A.Y. + ULTRON)
    # =========================================================================
    def test_feature_37_agent_council(self):
        from tools.agent_council import AgentCouncil, agent_council
        from voice.audio_bridge import audio_bridge

        council = AgentCouncil()
        topic = "Yapay zeka modelleri arasında geçiş yapmalı mıyız?"

        # 4.1 3 Kişilik Bakış Açısı ve Konsensüs Üretimi
        res = council.convene_council(topic, llm_client=None, audio_bridge=None)
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["topic"], topic)
        self.assertTrue(len(res["turns"]) == 4)

        speakers = [t["speaker"] for t in res["turns"]]
        self.assertEqual(speakers, ["JARVIS", "FRIDAY", "ULTRON", "JARVIS"])

        voices = [t["voice"] for t in res["turns"]]
        self.assertEqual(voices, ["jarvis-local-piper", "jarvis-friday", "jarvis-local-piper", "jarvis-local-piper"])

        self.assertTrue(len(res["jarvis"]) > 10)
        self.assertTrue(len(res["friday"]) > 10)
        self.assertTrue(len(res["ultron"]) > 10)
        self.assertTrue(len(res["consensus"]) > 10)

        # 4.2 Audio Bridge Çoklu Sesli Sıralı Kuyruk Testi
        audio_bridge.tts_enabled = True
        audio_bridge.enqueue_multi_voice_dialogue(res["turns"])
        self.assertTrue(audio_bridge._text_sentence_queue.qsize() >= 4)

        # Kuyruğu test sonrası temizle
        while not audio_bridge._text_sentence_queue.empty():
            try:
                audio_bridge._text_sentence_queue.get_nowait()
                audio_bridge._text_sentence_queue.task_done()
            except Exception:
                break

    # =========================================================================
    # 5. ÖZELLİK #38: STARK GÜN SONU RAPORU & VERİMLİLİK SKORU (0–100)
    # =========================================================================
    def test_feature_38_daily_debrief_scorer(self):
        from tools.daily_debrief_scorer import DailyDebriefScorer, daily_debrief_scorer

        scorer = DailyDebriefScorer()

        # 5.1 Verimlilik Skoru Hesaplama
        res = scorer.calculate_score()
        self.assertEqual(res["status"], "success")
        self.assertTrue(0 <= res["total_score"] <= 100)
        self.assertIn(res["grade"], ["S+", "A", "B", "C"])
        self.assertIn("spoken_reply", res)
        self.assertIn("formatted_summary", res)

        # 5.2 Alt Kırılımların Doğrulanması
        bd = res["breakdown"]
        self.assertTrue(0 <= bd["pomodoro"]["score"] <= 35)
        self.assertTrue(0 <= bd["habits"]["score"] <= 25)
        self.assertTrue(0 <= bd["projects_and_exams"]["score"] <= 20)
        self.assertTrue(0 <= bd["financial_discipline"]["score"] <= 20)

        # 5.3 Kalıcı Geçmiş Kaydı Kontrolü
        history = scorer.store.load()
        today_key = datetime.date.today().isoformat()
        self.assertIn(today_key, history)
        self.assertEqual(history[today_key]["total_score"], res["total_score"])

    # =========================================================================
    # 6. GÜVENLİK POLİTİKASI & HIZLI NİYET (FAST NLP) ENTEGRASYONU
    # =========================================================================
    def test_policy_and_fast_nlp_integration(self):
        # 6.1 config/policy.yaml Whitelist Kontrolü
        allowed_actions = self.agent.guardrails.policy.get("actions", {}).get("allowed", [])
        allowed_names = [a.get("name") for a in allowed_actions if isinstance(a, dict)]

        required_actions = [
            "scan_camera_object",
            "add_exam",
            "list_exams",
            "get_study_plan",
            "complete_exam_topic",
            "delete_exam",
            "toggle_mini_widget",
            "convene_agent_council",
            "get_daily_debrief",
        ]
        for act in required_actions:
            self.assertIn(act, allowed_names, f"Action {act} must be in allowed actions of policy.yaml")

        # 6.2 0ms Fast Intent Yakalama Testleri
        intent_scan = self.agent._fast_detect_intent("kameradaki devreyi incele")
        self.assertIsNotNone(intent_scan)
        self.assertEqual(intent_scan["action"], "scan_camera_object")

        intent_exam_add = self.agent._fast_detect_intent("sınav ekle fizik vizesi 10 gün sonra")
        self.assertIsNotNone(intent_exam_add)
        self.assertEqual(intent_exam_add["action"], "add_exam")

        intent_exam_plan = self.agent._fast_detect_intent("bugün ne çalışmalıyım")
        self.assertIsNotNone(intent_exam_plan)
        self.assertEqual(intent_exam_plan["action"], "get_study_plan")

        intent_widget = self.agent._fast_detect_intent("mini moda geç")
        self.assertIsNotNone(intent_widget)
        self.assertEqual(intent_widget["action"], "toggle_mini_widget")

        intent_council = self.agent._fast_detect_intent("konseyi topla: mimari tasarım")
        self.assertIsNotNone(intent_council)
        self.assertEqual(intent_council["action"], "convene_agent_council")
        self.assertIn("mimari tasarım", intent_council["params"]["topic"])

        intent_debrief = self.agent._fast_detect_intent("günün verimlilik raporunu çıkar")
        self.assertIsNotNone(intent_debrief)
        self.assertEqual(intent_debrief["action"], "get_daily_debrief")

        # 6.3 _execute_action ile Uçtan Uca Doğrulama
        scan_out = self.agent._execute_action("scan_camera_object", {})
        self.assertTrue(isinstance(scan_out, str) and len(scan_out) > 5)
        self.assertNotIn("Sir", scan_out)

        exam_batch_out = self.agent._execute_action("add_exam", {"raw_text": "25 kasım matematik ve 28 kasım fizik"})
        self.assertTrue(isinstance(exam_batch_out, str) and len(exam_batch_out) > 5)
        self.assertIn("efendim", exam_batch_out)
        self.assertNotIn("Sir", exam_batch_out)

        exam_plan_out = self.agent._execute_action("get_study_plan", {})
        self.assertTrue(isinstance(exam_plan_out, str) and len(exam_plan_out) > 5)
        self.assertIn("efendim", exam_plan_out)
        self.assertNotIn("Sir", exam_plan_out)

        debrief_out = self.agent._execute_action("get_daily_debrief", {})
        self.assertTrue(isinstance(debrief_out, str) and len(debrief_out) > 5)
        self.assertIn("efendim", debrief_out)
        self.assertNotIn("Sir", debrief_out)

        widget_out = self.agent._execute_action("toggle_mini_widget", {"enabled": False})
        self.assertTrue(isinstance(widget_out, str) and len(widget_out) > 5)
        self.assertIn("efendim", widget_out)
        self.assertNotIn("Sir", widget_out)


if __name__ == "__main__":
    unittest.main()
