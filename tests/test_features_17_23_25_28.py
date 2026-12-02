"""
Yeni Özellikler Test Paketi: 17, 23, 25, 28
(tests/test_features_17_23_25_28.py)

Kapsanan Özellikler:
- Özellik 17: Akıllı Birim & Formül Çevirici (UnitConverter)
- Özellik 23: Proje Çalışma Süresi & Odaklanma Kronometresi (ProjectTimeTracker)
- Özellik 25: Yaklaşan Toplantı Geri Sayım Şeridi (MeetingCountdown)
- Özellik 28: HUD Hızlı Karalama Notları / Scratchpad (ScratchpadManager)
- JarvisAgent Doğrudan Regex Eşleşmesi ve İşlem Entegrasyonu
"""

import os
import json
import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta

os.environ["JARVIS_TEST_MODE"] = "1"

from tools.unit_converter import UnitConverter
from tools.project_time_tracker import ProjectTimeTracker
from tools.meeting_countdown import MeetingCountdown
from tools.scratchpad_manager import ScratchpadManager
from core.agent import JarvisAgent
from core.guardrails import Guardrails


class MemoryStore:
    """Test izolasyonu için bellekte çalışan taklit JSON deposu."""
    def __init__(self, initial_data):
        self._data = copy.deepcopy(initial_data)

    def load(self):
        return copy.deepcopy(self._data)

    def save(self, data):
        self._data = copy.deepcopy(data)


class TestFeatures17_23_25_28(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.guardrails = Guardrails()
        self.agent = JarvisAgent(guardrails=self.guardrails)

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    # ==========================================
    # 1. ÖZELLİK 17: UNIT CONVERTER TESTLERİ
    # ==========================================
    def test_unit_converter_direct(self):
        uc = UnitConverter()

        # Uzunluk
        res = uc.convert(10, "km", "mil")
        self.assertTrue(res["success"])
        self.assertAlmostEqual(res["result"], 6.21371, places=3)

        # Basınç
        res = uc.convert(14.5038, "psi", "bar")
        self.assertTrue(res["success"])
        self.assertAlmostEqual(res["result"], 1.0, places=2)

        # Sıcaklık
        res = uc.convert(100, "c", "f")
        self.assertTrue(res["success"])
        self.assertAlmostEqual(res["result"], 212.0, places=2)

        # Ağırlık
        res = uc.convert(1, "kg", "lb")
        self.assertTrue(res["success"])
        self.assertAlmostEqual(res["result"], 2.20462, places=3)

        # Dijital Veri
        res = uc.convert(1, "gb", "mb")
        self.assertTrue(res["success"])
        self.assertEqual(res["result"], 1024)

    def test_unit_converter_natural_language(self):
        uc = UnitConverter()

        res1 = uc.parse_and_convert("150 psi kaç bar")
        self.assertTrue(res1["success"])
        self.assertIn("bar", res1["message"])

        res2 = uc.parse_and_convert("25 santigrat kaç fahrenheit")
        self.assertTrue(res2["success"])
        self.assertAlmostEqual(res2["result"], 77.0, places=1)

        res3 = uc.parse_and_convert("5 km kaç metre")
        self.assertTrue(res3["success"])
        self.assertEqual(res3["result"], 5000)

        # Uyumsuz birim kategorisi hatası
        res_err = uc.convert(10, "kg", "km")
        self.assertFalse(res_err["success"])
        self.assertIn("dönüşüm kuralı bulunamadı", res_err["message"])

    # ==========================================
    # 2. ÖZELLİK 23: PROJECT TIME TRACKER TESTLERİ
    # ==========================================
    def test_project_time_tracker(self):
        store = MemoryStore({"active_session": None, "sessions": []})
        tracker = ProjectTimeTracker(store=store)

        # Başlangıçta aktif proje yok
        status = tracker.get_active_status()
        self.assertFalse(status["is_tracking"])

        # Proje başlat
        start_res = tracker.start_project("Yapay Zeka HUD Geliştirme")
        self.assertTrue(start_res["success"])
        self.assertIn("Yapay Zeka HUD Geliştirme", start_res["message"])

        # Aktif durumu sorgula
        status_after = tracker.get_active_status()
        self.assertTrue(status_after["is_tracking"])
        self.assertEqual(status_after["project_name"], "Yapay Zeka HUD Geliştirme")

        # Projeyi durdur
        stop_res = tracker.stop_project()
        self.assertTrue(stop_res["success"])
        self.assertIn("durduruldu", stop_res["message"])

        # Durdurulduktan sonra aktif proje olmamalı
        status_stopped = tracker.get_active_status()
        self.assertFalse(status_stopped["is_tracking"])

        # Rapor al
        report = tracker.get_summary_report()
        self.assertIn("Yapay Zeka HUD Geliştirme", report)

    # ==========================================
    # 3. ÖZELLİK 25: MEETING COUNTDOWN TESTLERİ
    # ==========================================
    def test_meeting_countdown(self):
        cal_path = os.path.join(self.temp_dir, "calendar_events.json")
        now = datetime.now()
        upcoming_time = now + timedelta(minutes=10)

        # Sahte etkinlik oluştur
        fake_events = [
            {
                "id": "meet-1",
                "title": "Jarvis Mimari İnceleme",
                "date": upcoming_time.strftime("%Y-%m-%d"),
                "time": upcoming_time.strftime("%H:%M"),
                "description": "Yeni özelliklerin test gözden geçirmesi",
            }
        ]
        Path(cal_path).write_text(json.dumps(fake_events), encoding="utf-8")

        mc = MeetingCountdown(calendar_file=Path(cal_path))
        meeting_info = mc.get_next_meeting()

        self.assertIsNotNone(meeting_info)
        self.assertEqual(meeting_info["title"], "Jarvis Mimari İnceleme")
        self.assertGreaterEqual(meeting_info["minutes_remaining"], 8)
        self.assertLessEqual(meeting_info["minutes_remaining"], 11)
        self.assertEqual(meeting_info["urgency"], "warning")  # < 15 dakika warning'dir

    # ==========================================
    # 4. ÖZELLİK 28: SCRATCHPAD MANAGER TESTLERİ
    # ==========================================
    def test_scratchpad_manager(self):
        sp_store = MemoryStore([])
        scratchpad = ScratchpadManager(store=sp_store)

        # Başlangıçta boş olmalı
        notes = scratchpad.list_notes()
        self.assertEqual(len(notes), 0)

        # Not ekle
        add_res = scratchpad.add_note("Docker konteynerını ayağa kaldır")
        self.assertTrue(add_res["success"])
        note_id = add_res["note"]["id"]
        self.assertIsNotNone(note_id)

        # Not ekle 2
        scratchpad.add_note("Toplantı linkini ekibe gönder")
        self.assertEqual(len(scratchpad.list_notes()), 2)

        # Not sil
        del_res = scratchpad.delete_note(note_id)
        self.assertTrue(del_res["success"])
        self.assertEqual(len(scratchpad.list_notes()), 1)

        # Notları temizle
        clear_res = scratchpad.clear_notes()
        self.assertTrue(clear_res["success"])
        self.assertEqual(len(scratchpad.list_notes()), 0)

    # ==========================================
    # 5. JARVIS AGENT REGEX ROUTING TESTLERİ
    # ==========================================
    def test_agent_fast_routing_features(self):
        # 17: Birim çevirme
        intent = self.agent._fast_detect_intent("150 psi kaç bar")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "convert_unit")

        # 23: Proje süresi başlatma
        intent = self.agent._fast_detect_intent("yeni projeye başla Jarvis v3")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "start_project_timer")
        self.assertIn("Jarvis v3", intent["params"]["project"])

        # 23: Proje durumu sorgulama
        intent = self.agent._fast_detect_intent("aktif proje durumu")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "get_project_time_status")

        # 23: Projeyi durdurma
        intent = self.agent._fast_detect_intent("projeyi durdur")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "stop_project_timer")

        # 25: Sıradaki toplantı geri sayımı
        intent = self.agent._fast_detect_intent("sıradaki toplantı ne zaman")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "get_next_meeting_countdown")

        # 28: Hızlı not alma
        intent = self.agent._fast_detect_intent("karalama notu ekle: testleri tamamla")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "add_scratchpad_note")
        self.assertIn("testleri tamamla", intent["params"]["text"])

        # 28: Notları listeleme
        intent = self.agent._fast_detect_intent("karalama notlarımı göster")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "list_scratchpad_notes")

        # 28: Notları temizleme
        intent = self.agent._fast_detect_intent("bütün notları temizle")
        self.assertIsNotNone(intent)
        self.assertEqual(intent["action"], "clear_scratchpad_notes")


if __name__ == "__main__":
    unittest.main()
