"""
tools/gesture_classifier.py - J.A.R.V.I.S. Jest Sınıflandırıcı ve 👏 İki El Çarpma Motoru (Aşama 5)
Neden:
- El takip motorundan gelen 2D izotropik eklem verilerini ve bükülme açılarını analiz ederek
  sol tık (pinch), sağ tık, kaydırma (scroll), menü açma (5 parmak açık el) ve 👏 iki el çarpma
  hareketlerini sıfır gecikmeyle sınıflandırır.
- Parmak uçlarının et kalınlığını hesaba katan gerçek uç kavuşumu (is_true_tip_convergence)
  sayesinde başparmak ve işaret parmağı birbirine değdiği anda sol tıkı firesiz yakalar;
  işaret parmağı ile gezinirken (pointing) kendi kendine tıklamayı %100 engeller.
"""

from __future__ import annotations

import math
import time
from typing import List, Optional, Tuple

from core.logger import logger
from tools.hand_tracker import HandData


class GestureType:
    NONE = "none"
    POINTING = "pointing"
    PINCH_INDEX = "pinch_index"  # Sol tık
    PINCH_MIDDLE = "pinch_middle"  # Sağ tık
    SCROLL_UP = "scroll_up"
    SCROLL_DOWN = "scroll_down"
    FIST = "fist"  # Kavrama (clutch)
    OPEN_PALM = "open_palm"  # Menü açma
    TWO_HAND_CLAP = "two_hand_clap"  # 👏 Jarvis'i tamamen kapat


class GestureClassifier:
    """El eklem mesafeleri, uç kavuşumu ve hız vektörlerinden jest sınıflandırması yapan motor."""

    def __init__(self, dominant_hand: str = "Right"):
        self.dominant_hand = dominant_hand  # "Right" veya "Left"

        # Durum değişkenleri
        self._prev_palm_dist: Optional[float] = None
        self._prev_palm_time: float = 0.0
        self._open_palm_start_time: float = 0.0
        self._last_scroll_y: Optional[int] = None
        self._last_action_time: float = 0.0
        self._is_dragging: bool = False
        self._pinch_start_time: float = 0.0

        # Sıkı parmak ucu temas eşikleri (parmaklar gerçekten birleşmeden tetiklemez)
        self.PINCH_START_REL = 0.25  # Doğrudan tam uç teması eşiği
        self.PINCH_CONVERGED_REL = 0.29  # Uç uca kavuşmada et kalınlığı toleranslı sıkı eşik
        self.PINCH_RELEASE_REL = 0.40  # Sürüklemede istenmeyen kopmayı önleyen histerezis eşiği
        self.PINCH_CONTACT_DIST_NORM = 0.026  # 2D kamera doğrudan uç teması mesafesi eşiği
        self.PINCH_CONVERGED_DIST_NORM = 0.032  # Uç uca kavuşmada 2D mesafe eşiği
        self.PINCH_RELEASE_DIST_NORM = 0.045  # 2D kamera temas bırakma eşiği
        self.PINCH_THRESHOLD_REL = self.PINCH_START_REL  # Geriye dönük uyumluluk
        self.PINCH_DIST_THRESHOLD = 30.0  # Geriye dönük uyumluluk
        self.CLAP_DIST_THRESHOLD = 95.0  # İki el çarpışma mesafesi eşiği
        self.CLAP_VELOCITY_THRESHOLD = 320.0  # Yaklaşma hızı (px/sn)
        self.OPEN_PALM_HOLD_DURATION = 0.50  # Menü açmak için açık el tutma süresi (sn)
        self._open_palm_last_seen = 0.0

    def classify(self, hands: List[HandData]) -> Tuple[str, Optional[HandData], dict]:
        """
        Kameradaki el verilerini analiz eder.
        Döner: (jest_tipi, aktif_el, detay_sozlugu)
        """
        now = time.time()
        extra_info: dict = {}

        if not hands:
            self._prev_palm_dist = None
            self._open_palm_start_time = 0.0
            self._last_scroll_y = None
            self._is_dragging = False
            return GestureType.NONE, None, extra_info

        # 1. ÖNCELİK KURALI: İki el varsa önce 👏 Çarpma (Clap) kontrolü yapılır
        if len(hands) >= 2:
            h1 = hands[0]
            h2 = hands[1]
            p1 = h1.palm_center
            p2 = h2.palm_center
            current_dist = math.hypot(p1[0] - p2[0], p1[1] - p2[1])

            if self._prev_palm_dist is not None and self._prev_palm_time > 0:
                dt = max(1e-4, now - self._prev_palm_time)
                approach_velocity = (self._prev_palm_dist - current_dist) / dt

                if current_dist < self.CLAP_DIST_THRESHOLD and approach_velocity > self.CLAP_VELOCITY_THRESHOLD:
                    logger.warning({"dist": current_dist, "vel": approach_velocity}, "👏 Two hand impact detected")
                    self._prev_palm_dist = None
                    return GestureType.TWO_HAND_CLAP, None, {"distance": current_dist, "velocity": approach_velocity}

            self._prev_palm_dist = current_dist
            self._prev_palm_time = now
        else:
            self._prev_palm_dist = None

        # 2. TEK EL KONTROLÜ: Baskın el seçilir
        active_hand: Optional[HandData] = None
        for h in hands:
            if h.handedness == self.dominant_hand:
                active_hand = h
                break
        if active_hand is None:
            active_hand = hands[0]

        extra_info["active_hand"] = active_hand.handedness
        extra_info["index_tip"] = active_hand.index_tip
        extra_info["thumb_tip"] = active_hand.thumb_tip

        # Çimdik mesafeleri
        dist_thumb_index = math.hypot(
            active_hand.thumb_tip[0] - active_hand.index_tip[0],
            active_hand.thumb_tip[1] - active_hand.index_tip[1],
        )
        dist_thumb_middle = math.hypot(
            active_hand.thumb_tip[0] - active_hand.middle_tip[0],
            active_hand.thumb_tip[1] - active_hand.middle_tip[1],
        )

        rel_pinch_idx = getattr(active_hand, "relative_pinch_index", 1.0)
        rel_pinch_mid = getattr(active_hand, "relative_pinch_middle", 1.0)

        extra_info["dist_thumb_index"] = dist_thumb_index
        extra_info["dist_thumb_middle"] = dist_thumb_middle
        extra_info["relative_pinch_index"] = rel_pinch_idx
        extra_info["relative_pinch_middle"] = rel_pinch_mid

        # Açık parmak sayısı
        open_fingers_count = sum([
            1 if active_hand.is_index_open else 0,
            1 if active_hand.is_middle_open else 0,
            1 if active_hand.is_ring_open else 0,
            1 if active_hand.is_pinky_open else 0,
            1 if active_hand.is_thumb_open else 0,
        ])
        extra_info["open_fingers_count"] = open_fingers_count

        # Elin tamamen açık olup olmadığı (Kullanıcı Kuralı: Menü SADECE 5 parmağın 5'i de tam açıkken açılır)
        is_hand_fully_open = (
            active_hand.is_thumb_open
            and active_hand.is_index_open
            and active_hand.is_middle_open
            and active_hand.is_ring_open
            and active_hand.is_pinky_open
        )
        extra_info["is_hand_fully_open"] = is_hand_fully_open

        contact_dist_norm = getattr(active_hand, "pinch_contact_dist", 1.0)
        contact_dist_mid_norm = getattr(active_hand, "pinch_contact_dist_middle", 1.0)
        pinch_vel = getattr(active_hand, "pinch_velocity", 0.0)
        is_tip_converged = getattr(active_hand, "is_true_tip_convergence", False)
        extra_info["pinch_velocity"] = pinch_vel
        extra_info["is_true_tip_convergence"] = is_tip_converged

        # JEST A: PINCH INDEX (Sol Tık & Sürükleme) -> YUMRUK'tan ÖNCE kontrol edilir!
        if self._is_dragging:
            is_pinching_index = (
                rel_pinch_idx < self.PINCH_RELEASE_REL
                or contact_dist_norm < self.PINCH_RELEASE_DIST_NORM
            )
        else:
            direct_pinch = (
                rel_pinch_idx < self.PINCH_START_REL
                or contact_dist_norm < self.PINCH_CONTACT_DIST_NORM
            )
            converged_tip_pinch = (
                is_tip_converged
                and (
                    rel_pinch_idx < self.PINCH_CONVERGED_REL
                    or contact_dist_norm < self.PINCH_CONVERGED_DIST_NORM
                )
            )
            velocity_assisted_pinch = (
                pinch_vel < -0.55
                and rel_pinch_idx < 0.31
                and contact_dist_norm < 0.036
            )
            is_pinching_index = direct_pinch or converged_tip_pinch or velocity_assisted_pinch

        if is_pinching_index and not is_hand_fully_open:
            self._open_palm_start_time = 0.0
            self._last_scroll_y = None
            self._is_dragging = True
            if self._pinch_start_time == 0.0:
                self._pinch_start_time = now
            hold_duration = now - self._pinch_start_time
            extra_info["pinch_hold_sec"] = hold_duration
            return GestureType.PINCH_INDEX, active_hand, extra_info
        else:
            self._pinch_start_time = 0.0
            self._is_dragging = False

        # JEST B: YUMRUK (Kavrama / Clutch) - Çimdik yokken parmakların hiçbiri açık değilse
        if not (
            active_hand.is_index_open
            or active_hand.is_middle_open
            or active_hand.is_ring_open
            or active_hand.is_pinky_open
        ):
            self._open_palm_start_time = 0.0
            self._last_scroll_y = None
            return GestureType.FIST, active_hand, extra_info

        # JEST C: PINCH MIDDLE (Sağ Tık)
        is_pinching_middle = (
            rel_pinch_mid < self.PINCH_CONVERGED_REL
            or contact_dist_mid_norm < self.PINCH_CONVERGED_DIST_NORM
        )
        if is_pinching_middle and not is_pinching_index and not is_hand_fully_open:
            self._open_palm_start_time = 0.0
            self._last_scroll_y = None
            return GestureType.PINCH_MIDDLE, active_hand, extra_info

        # JEST D: SCROLL (İşaret ve orta parmak açık, yüzük ve serçe kapalı)
        if (
            active_hand.is_index_open
            and active_hand.is_middle_open
            and not active_hand.is_ring_open
            and not active_hand.is_pinky_open
        ):
            self._open_palm_start_time = 0.0
            cur_y = active_hand.index_tip[1]
            scroll_type = GestureType.POINTING
            if self._last_scroll_y is not None:
                dy = cur_y - self._last_scroll_y
                if dy < -18:
                    scroll_type = GestureType.SCROLL_UP
                    extra_info["scroll_delta"] = 120
                    self._last_scroll_y = cur_y
                elif dy > 18:
                    scroll_type = GestureType.SCROLL_DOWN
                    extra_info["scroll_delta"] = -120
                    self._last_scroll_y = cur_y
            else:
                self._last_scroll_y = cur_y
            return scroll_type, active_hand, extra_info

        self._last_scroll_y = None

        # JEST E: AÇIK EL (Menü Açma) - KULLANICI KURALI: Yalnızca 5 parmak birden TAMAMEN açık tutulursa açılır
        if is_hand_fully_open:
            if self._open_palm_start_time == 0.0:
                self._open_palm_start_time = now
            self._open_palm_last_seen = now
            elapsed = now - self._open_palm_start_time
            extra_info["open_palm_elapsed"] = elapsed
            extra_info["open_palm_progress"] = min(1.0, elapsed / self.OPEN_PALM_HOLD_DURATION)
            extra_info["menu_ready"] = elapsed >= self.OPEN_PALM_HOLD_DURATION
            return GestureType.OPEN_PALM, active_hand, extra_info
        else:
            if now - self._open_palm_last_seen > 0.12:
                self._open_palm_start_time = 0.0

        # JEST F: POINTING (İşaret Parmağı ile İmleç Hareketi)
        return GestureType.POINTING, active_hand, extra_info
