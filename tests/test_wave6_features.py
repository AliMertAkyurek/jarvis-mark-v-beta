import os
import unittest

os.environ["JARVIS_TEST_MODE"] = "1"

from tools.rule_chainer import RuleChainer
from tools.circadian_manager import CircadianManager, compute_circadian_phase
from tools.pronunciation_coach import pronunciation_coach
from tools.rss_ticker import parse_rss_xml, rss_ticker


class TestWave6Features(unittest.TestCase):
    """Özellik #9, #12, #14 ve #15 için birim testleri."""

    def test_rule_chainer_parse_and_match(self):
        rc = RuleChainer()
        parsed = rc.parse_rule_definition("Yeni kural ekle: uyku vaktim deyince müziği durdur ve ekranı kilitle")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["trigger"], "uyku vaktim")
        self.assertEqual(parsed["actions"], ["müziği durdur", "ekranı kilitle"])
        added = rc.add_rule(parsed["trigger"], parsed["actions"])
        matched = rc.match_trigger("Uyku Vaktim!")
        self.assertIsNotNone(matched)
        self.assertEqual(matched["id"], added["id"])
        self.assertTrue(rc.delete_rule(added["id"]))

    def test_circadian_phases(self):
        self.assertEqual(compute_circadian_phase(8)["phase"], "sabah")
        self.assertEqual(compute_circadian_phase(14)["phase"], "gündüz")
        self.assertEqual(compute_circadian_phase(20)["phase"], "akşam")
        self.assertEqual(compute_circadian_phase(2)["phase"], "gece")
        cm = CircadianManager()
        st = cm.set_enabled(True)
        self.assertTrue(st["enabled"])

    def test_pronunciation_coach_offline_hints(self):
        res = pronunciation_coach.analyze_phrase("I thought it was comfortable")
        self.assertIn("thought", res)
        self.assertIn("comfortable", res)

    def test_rss_ticker_parse_and_summary(self):
        sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
            <item><title>Yapay Zeka Haberleri</title><link>https://example.com/1</link></item>
            <item><title>Kuantum Atılımı</title><link>https://example.com/2</link></item>
        </channel></rss>""".encode("utf-8")
        parsed = parse_rss_xml(sample_xml, "TEST", limit=5)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["title"], "Yapay Zeka Haberleri")
        summary = rss_ticker.describe_latest_headlines(limit=2)
        self.assertIn("Son gündem başlıkları", summary)


if __name__ == "__main__":
    unittest.main()
