import os
import time
import unittest

os.environ["JARVIS_TEST_MODE"] = "1"

from tools.multi_timer import MultiTimerManager, parse_multi_timers
from tools.media_inspector import media_inspector


class TestNew5Features(unittest.TestCase):
    """Özellik #1, #16, #18, #19 ve #20 için çekirdek birim testleri."""

    def test_parse_multi_timers_turkish(self):
        parsed = parse_multi_timers("12 dakika sonra makarnayı, 45 dakika sonra toplantıyı hatırlat")
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0][0], 720)
        self.assertIn("Makarn", parsed[0][1])
        self.assertEqual(parsed[1][0], 2700)
        self.assertIn("Toplant", parsed[1][1])

    def test_multi_timer_manager_lifecycle(self):
        mgr = MultiTimerManager()
        t1 = mgr.create_timer(10, "Çay")
        t2 = mgr.create_timer(1, "Kısa")
        active = mgr.get_active_timers()
        self.assertEqual(len(active), 2)
        self.assertTrue(mgr.cancel_timer(t1["id"]))
        self.assertEqual(len(mgr.get_active_timers()), 1)
        time.sleep(1.1)
        due = mgr.pop_due_timers()
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["id"], t2["id"])

    def test_media_inspector_test_mode(self):
        info = media_inspector.get_status()
        self.assertTrue(info["active"])
        self.assertEqual(info["title"], "Back In Black")
        desc = media_inspector.describe_now_playing()
        self.assertIn("AC/DC", desc)
        self.assertIn("Back In Black", desc)


if __name__ == "__main__":
    unittest.main()
