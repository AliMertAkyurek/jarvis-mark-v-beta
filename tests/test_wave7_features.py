import datetime
import json
import os
import threading
import unittest
import urllib.request
from pathlib import Path

os.environ["JARVIS_TEST_MODE"] = "1"

from core.agent import JarvisAgent
from core.guardrails import Guardrails
from tools.automation_and_mail_watchers import GmailPriorityWatcher, RecurringScheduler, recurring_scheduler
from tools.desktop_utilities import MultiCurrencyCalculator, selection_translator, voice_persona_studio
from tools.intelligence_builders import ContractRiskAnalyzer, DecisionMatrixBuilder, MindMapBuilder, roadmap_tracker


class _DummyLLM:
    active_backend = "gemini_mock"
    model = "gemini-3-flash-preview"

    def is_configured(self):
        return True

    def get_key_preview(self):
        return "AIza***"

    def chat(self, *args, **kwargs):
        return '{"action": "none", "params": {}, "reply": "Tamam."}'


class TestWave7Features(unittest.TestCase):
    """Wave 7: #1, #4, #9, #13, #14, #16, #19, #20, #21, #25 ve dallandırılmış komut testleri."""

    def setUp(self):
        voice_persona_studio.update_settings(
            {"user_title": "efendim", "bass_boost_db": 0.0, "treble_clarity_db": 0.0, "mic_sensitivity": 1.0, "humor_level": 25}
        )
        for s in list(recurring_scheduler.list_schedules()):
            recurring_scheduler.remove_schedule(s["id"])
        self.agent = JarvisAgent(guardrails=Guardrails(), llm=_DummyLLM())

    def tearDown(self):
        voice_persona_studio.update_settings(
            {"user_title": "efendim", "bass_boost_db": 0.0, "treble_clarity_db": 0.0, "mic_sensitivity": 1.0, "humor_level": 25}
        )

    def test_01_gmail_priority_classification_and_toggle(self):
        sc_high, tags = GmailPriorityWatcher.classify_priority("Banka <info@bank.com>", "Acil: Kredi kartı ekstre ödemesi", "")
        self.assertGreaterEqual(sc_high, 4)
        self.assertIn("acil", tags)

        sc_low, _ = GmailPriorityWatcher.classify_priority("Newsletter", "Haftalık blog yazıları", "")
        self.assertEqual(sc_low, 0)

        r_off = self.agent.process_input("mail nöbetçisini kapat")
        self.assertEqual(r_off.get("action"), "toggle_mail_watcher")
        r_chk = self.agent.process_input("acil mail var mı")
        self.assertEqual(r_chk.get("action"), "check_priority_emails")

    def test_04_recurring_scheduler_natural_parse_and_tick(self):
        parsed = RecurringScheduler.parse_natural_schedule("her cuma 17:00'de haftalık notlarımı listele")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["weekday"], 4)
        self.assertEqual(parsed["time_str"], "17:00")

        res = self.agent.process_input("her cuma 17:00'de hava durumu nasıl")
        self.assertEqual(res.get("action"), "add_recurring_task")

        # Cuma 17:00 (2026-11-20 Cuma)
        target_dt = datetime.datetime(2026, 11, 20, 17, 0)
        due = recurring_scheduler.tick_due(agent=self.agent, now_dt=target_dt)
        self.assertEqual(len(due), 1)
        # Aynı dakika içinde ikinci kez tetiklenmemeli
        due2 = recurring_scheduler.tick_due(agent=self.agent, now_dt=target_dt)
        self.assertEqual(len(due2), 0)

    def test_09_contract_risk_analyzer(self):
        text = "Abonelik süresi sonunda sözleşme otomatik yenilenir. Erken çıkışta cayma bedeli ödenir ve fiyatlar tek taraflı değiştirilebilir."
        rep = ContractRiskAnalyzer.analyze_text(text)
        self.assertGreaterEqual(rep["risk_score"], 50)
        self.assertGreaterEqual(len(rep["findings"]), 2)

        res = self.agent.process_input(f"sözleşmeyi risk açısından tara: {text}")
        self.assertEqual(res.get("action"), "analyze_contract_risk")
        self.assertIn("risk_report", res)

    def test_13_mind_map_and_14_decision_matrix(self):
        mm_res = self.agent.process_input("Yapay Zeka Asistanı için zihin haritası çiz")
        self.assertEqual(mm_res.get("action"), "create_mind_map")
        self.assertIn("mind_map", mm_res)
        self.assertGreaterEqual(len(mm_res["mind_map"]["branches"]), 3)

        dm_res = self.agent.process_input("Python mı yoksa Go mu karşılaştır")
        self.assertEqual(dm_res.get("action"), "build_decision_matrix")
        self.assertIn("decision_matrix", dm_res)
        self.assertEqual(dm_res["decision_matrix"]["option_a"], "Python")
        self.assertEqual(dm_res["decision_matrix"]["option_b"], "Go")

    def test_16_learning_roadmap_lifecycle(self):
        rm_res = self.agent.process_input("FastAPI öğrenmek istiyorum 4 haftalık yol haritası")
        self.assertEqual(rm_res.get("action"), "create_learning_roadmap")
        self.assertIn("roadmap", rm_res)
        self.assertEqual(rm_res["roadmap"]["weeks"], 4)

        comp_res = self.agent.process_input("yol haritası 1. hafta tamamla")
        self.assertEqual(comp_res.get("action"), "complete_roadmap_step")
        self.assertEqual(comp_res["roadmap"]["progress_pct"], 25)

    def test_19_multi_currency_calculator(self):
        calc = MultiCurrencyCalculator.evaluate_expression("350 dolar + 1200 TL - %18 KDV kaç euro eder?")
        self.assertIsNotNone(calc)
        self.assertEqual(calc["currency"], "EUR")
        self.assertGreater(calc["value"], 200)

        res = self.agent.process_input("350 dolar + 1200 TL - %18 KDV kaç euro eder?")
        self.assertEqual(res.get("action"), "multi_currency_calc")
        self.assertIn("Euro", res["reply"])

    def test_20_selection_translator_and_21_branched_evening_commands(self):
        # #21 Dallandırılmış akşam kapanış komutlarının tamamı tanınmalı
        for phrase in (
            "günü kapat",
            "günün kapanışı",
            "günün kapanışını yap",
            "akşam rutini",
            "mesaiyi bitir",
            "kapanış brifingi",
            "günü sonlandır",
        ):
            dec = self.agent._fast_detect_intent(phrase)
            self.assertIsNotNone(dec, f"Tanınmadı: {phrase}")
            self.assertEqual(dec.get("action"), "evening_shutdown_routine", f"Yanlış action: {phrase}")

        ev_res = self.agent.process_input("günün kapanışını yap")
        self.assertEqual(ev_res.get("action"), "evening_shutdown_routine")
        self.assertIn("kapanış", ev_res["reply"].lower())

        # #20 Çeviri balonu
        bub = selection_translator.translate_clipboard_or_selection(self.agent.translator, target_lang="tr", sample_text="System operational")
        self.assertTrue(bub["active"])
        self.assertIsNotNone(selection_translator.get_latest_bubble())
        selection_translator.dismiss()
        self.assertIsNone(selection_translator.get_latest_bubble())

    def test_25_studio_tuning_and_server_endpoints(self):
        res_title = self.agent.process_input("bana Patron diye hitap et")
        self.assertEqual(res_title.get("action"), "update_studio_tuning")
        self.assertEqual(voice_persona_studio.get_settings()["user_title"], "Patron")

        styled = self.agent.proactive_advisor.apply_persona_style("Sistemler aktif efendim.")
        self.assertIn("patron", styled.lower())

        from http.server import ThreadingHTTPServer
        from server import JarvisHUDHandler
        test_port = 8797
        ThreadingHTTPServer.allow_reuse_address = True
        httpd = ThreadingHTTPServer(("127.0.0.1", test_port), JarvisHUDHandler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{test_port}/api/studio",
                data=json.dumps({"bass_boost_db": 2.5, "mic_sensitivity": 1.4}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                d = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(d["studio"]["bass_boost_db"], 2.5)
                self.assertEqual(d["studio"]["mic_sensitivity"], 1.4)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
