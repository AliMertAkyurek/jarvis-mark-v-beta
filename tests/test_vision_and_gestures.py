"""
El Hareketi ve Vizyon Modu (3D Hand Tracking & Gesture Control) Birim Testleri
"""

import sys
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ["JARVIS_TEST_MODE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.camera_manager import CameraManager
from tools.cursor_manager import CursorManager
from tools.hand_tracker import HandData, HandTracker
from tools.gesture_classifier import GestureClassifier, GestureType
from tools.gesture_actions import ACTION_WHITELIST, execute_gesture_action
from tools.vision_controller import vision_controller

def create_mock_hand_data(
    handedness="Right",
    index_tip=(960, 540),
    thumb_tip=(800, 540),
    middle_tip=(980, 540),
    palm_center=(960, 600),
    is_thumb_open=False,
    is_index_open=False,
    is_middle_open=False,
    is_ring_open=False,
    is_pinky_open=False,
    relative_pinch_index=1.0,
    relative_pinch_middle=1.0,
) -> HandData:
    h = HandData(handedness)
    h.index_tip = index_tip
    h.thumb_tip = thumb_tip
    h.middle_tip = middle_tip
    h.palm_center = palm_center
    h.is_thumb_open = is_thumb_open
    h.is_index_open = is_index_open
    h.is_middle_open = is_middle_open
    h.is_ring_open = is_ring_open
    h.is_pinky_open = is_pinky_open
    h.relative_pinch_index = relative_pinch_index
    h.relative_pinch_middle = relative_pinch_middle
    return h

class TestCameraManager(unittest.TestCase):
    def test_singleton(self):
        cm1 = CameraManager()
        cm2 = CameraManager()
        self.assertIs(cm1, cm2)

    def test_subscriber_registration(self):
        cm = CameraManager()
        initial_count = cm.get_subscriber_count()
        
        cm.register_consumer("test_consumer_1")
        self.assertEqual(cm.get_subscriber_count(), initial_count + 1)
        
        cm.unregister_consumer("test_consumer_1")
        self.assertEqual(cm.get_subscriber_count(), initial_count)

    def test_get_latest_frame_with_id(self):
        cm = CameraManager()
        ret, frame, fid, ts = cm.get_latest_frame_with_id()
        self.assertIsInstance(ret, bool)
        self.assertIsInstance(fid, int)

class TestCursorManager(unittest.TestCase):
    def test_singleton(self):
        mgr1 = CursorManager()
        mgr2 = CursorManager()
        self.assertIs(mgr1, mgr2)

    def test_screen_size_retrieval(self):
        mgr = CursorManager()
        w, h = mgr.get_screen_size()
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)

    def test_physical_mouse_priority(self):
        mgr = CursorManager()
        import time
        now = time.time()
        mgr.notify_physical_mouse_moved(now)
        self.assertTrue(mgr.is_physical_mouse_active())
        # 3 sn sonrasında aktif olmamalı
        self.assertFalse((now + 3.0 - mgr._last_physical_mouse_time) < mgr.MOUSE_PRIORITY_COOLDOWN)

class TestHandTrackerHybridGPU(unittest.TestCase):
    def test_rtmpose_gpu_initialized(self):
        tracker = HandTracker(1920, 1080)
        self.assertIsNotNone(tracker._rtm_pose)
        self.assertTrue(tracker.gpu_active)
        self.assertIn("RTMPose", tracker.engine_name)

class TestGestureClassifier(unittest.TestCase):
    def setUp(self):
        self.classifier = GestureClassifier(dominant_hand="Right")

    def test_pointing_gesture(self):
        hand = create_mock_hand_data(is_index_open=True)
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.POINTING)

    def test_fist_gesture(self):
        hand = create_mock_hand_data(
            is_thumb_open=False,
            is_index_open=False,
            is_middle_open=False,
            is_ring_open=False,
            is_pinky_open=False
        )
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.FIST)

    def test_open_palm_gesture(self):
        hand = create_mock_hand_data(
            is_thumb_open=True,
            is_index_open=True,
            is_middle_open=True,
            is_ring_open=True,
            is_pinky_open=True
        )
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.OPEN_PALM)

    def test_four_fingers_not_open_palm(self):
        # 4 parmak açık ama başparmak kapalı -> Menü AÇILMAMALI (Kullanıcı Kuralı: Tam açık el)
        hand = create_mock_hand_data(
            is_thumb_open=False,
            is_index_open=True,
            is_middle_open=True,
            is_ring_open=True,
            is_pinky_open=True
        )
        gesture, active, extra = self.classifier.classify([hand])
        self.assertNotEqual(gesture, GestureType.OPEN_PALM)

    def test_pinch_index_gesture(self):
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(515, 500),
            is_thumb_open=False,
            is_index_open=True,
            relative_pinch_index=0.20,
        )
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.PINCH_INDEX)

    def test_pinch_not_accidental_when_fingers_separate(self):
        # Parmaklar birbirine yakın ama temas etmiyor (0.45 oran) ve kapanma hızı yok -> POINTING
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(550, 500),
            is_thumb_open=False,
            is_index_open=True,
            relative_pinch_index=0.45,
        )
        hand.pinch_contact_dist = 0.08
        hand.pinch_velocity = 0.0
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.POINTING)

    def test_velocity_assisted_pinch_detection(self):
        # Parmaklar gerçekten temas sınırına indiğinde (<=0.31) ve kapanma hızı yüksekken yakalanmalı
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(512, 504),
            is_thumb_open=False,
            is_index_open=True,
            relative_pinch_index=0.29,
        )
        hand.pinch_contact_dist = 0.032
        hand.pinch_velocity = -0.85
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.PINCH_INDEX)

    def test_pinch_not_triggered_before_touch_even_when_moving(self):
        # Parmaklar henüz kapanmadan (0.45 oran) hızlı hareket etse bile erken tıklama oluşmamalı
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(545, 500),
            is_thumb_open=False,
            is_index_open=True,
            relative_pinch_index=0.45,
        )
        hand.pinch_contact_dist = 0.048
        hand.pinch_velocity = -0.95
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.POINTING)

    def test_pinch_pad_contact_detection(self):
        # Gerçek uç yastığına temas (<=0.026 normalize mesafe)
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(510, 505),
            is_thumb_open=False,
            is_index_open=True,
            relative_pinch_index=0.27,
        )
        hand.pinch_contact_dist = 0.024
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.PINCH_INDEX)

    def test_pinch_priority_over_fist_when_index_bends(self):
        # Kullanıcı diğer parmakları kapatıp işaret parmağını başparmağa büktüğünde FIST değil PINCH_INDEX dönmeli
        hand = create_mock_hand_data(
            index_tip=(500, 500),
            thumb_tip=(505, 505),
            is_thumb_open=False,
            is_index_open=False,
            is_middle_open=False,
            is_ring_open=False,
            is_pinky_open=False,
            relative_pinch_index=0.22,
        )
        gesture, active, extra = self.classifier.classify([hand])
        self.assertEqual(gesture, GestureType.PINCH_INDEX)

    def test_two_hand_clap_gesture(self):
        # 2 el birbirine hızla yaklaşıyor
        hand1 = create_mock_hand_data(handedness="Left", palm_center=(900, 500), is_thumb_open=True, is_index_open=True)
        hand2 = create_mock_hand_data(handedness="Right", palm_center=(950, 500), is_thumb_open=True, is_index_open=True)
        
        # İlk frame: mesafe 500
        self.classifier._prev_palm_dist = 500.0
        self.classifier._prev_palm_time = 1.0
        
        with patch("time.time", return_value=1.1): # 0.1 sn sonra mesafe 50 px'e inmiş -> hız 4500 px/s
            gesture, active, extra = self.classifier.classify([hand1, hand2])
            self.assertEqual(gesture, GestureType.TWO_HAND_CLAP)

class TestGestureActions(unittest.TestCase):
    def test_whitelist(self):
        self.assertIn("shutdown_jarvis", ACTION_WHITELIST)
        self.assertIn("media_play_pause", ACTION_WHITELIST)
        self.assertIn("capture_screen", ACTION_WHITELIST)

    def test_invalid_action_rejected(self):
        result = execute_gesture_action("malicious_rmdir")
        self.assertIsNone(result)

    def test_valid_action_executed(self):
        with patch.dict("tools.gesture_actions.ACTION_WHITELIST", {"media_play_pause": lambda: "Müzik oynat/duraklat"}):
            result = execute_gesture_action("media_play_pause")
            self.assertEqual(result, "Müzik oynat/duraklat")

class TestVisionController(unittest.TestCase):
    def test_initial_state(self):
        active = vision_controller.is_active
        self.assertIsInstance(active, bool)

if __name__ == "__main__":
    unittest.main()
