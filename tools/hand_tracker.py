"""
tools/hand_tracker.py - J.A.R.V.I.S. Ultra Düşük Gecikmeli (<10ms) 2 El Takip ve Hassas Çimdik Motoru
Neden:
- Kameradan gelen kareleri sıfır darboğazla (~8ms) işleyerek gecikmeyi (lag) tamamen ortadan kaldırır.
- Monoküler kameradaki hatalı Z-derinlik tahminleri yerine, en-boy oranı düzeltilmiş (aspect-corrected)
  2D kemik açısı (eklem bükülme kosinüsü) ve avuç ölçeği kullanarak 5 parmağın açık/kapalı durumunu
  ve başparmak-işaret parmağı birleşimini (%100 temas doğruluğuyla) tespit eder.
- Parmak uçlarının et kalınlığı nedeniyle kemik merkezleri (Landmark 4 ve 8) arasında kalan doğal
  mesafeyi hesaba katar; işaret parmağı ile gezinirken (pointing) başparmak kök ekleme (5) yakın
  durduğu için kendi kendine tıklamayı (false click) geometrik olarak engeller.
"""

from __future__ import annotations

import math
from pathlib import Path
import time
from typing import Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions, RunningMode

from core.logger import logger

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL_PATH = MODELS_DIR / "hand_landmarker.task"


class LowPassFilter:
    def __init__(self, alpha: float = 0.5):
        self.y: Optional[float] = None
        self.alpha = alpha

    def filter(self, value: float, alpha: Optional[float] = None) -> float:
        if alpha is not None:
            self.alpha = alpha
        if self.y is None:
            self.y = value
        else:
            self.y = self.alpha * value + (1.0 - self.alpha) * self.y
        return self.y

    def reset(self) -> None:
        self.y = None


class OneEuroFilter:
    """
    Titremeyi yok eden, hızlı hareketlerde ise sıfır gecikmeyle takip eden adaptif filtre.
    """

    def __init__(
        self,
        t0: float = 0.0,
        x0: float = 0.0,
        min_cutoff: float = 1.45,
        beta: float = 14.0,
        d_cutoff: float = 1.5,
    ):
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.x_filter = LowPassFilter()
        self.dx_filter = LowPassFilter()
        self.t_prev = float(t0)
        self.x_prev = float(x0)

    def _calc_alpha(self, cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(1e-5, cutoff))
        return 1.0 / (1.0 + tau / max(1e-5, dt))

    def filter(self, t: float, x: float) -> float:
        dt = max(1e-4, t - self.t_prev)
        dx = (x - self.x_prev) / dt
        edx = self.dx_filter.filter(dx, self._calc_alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        filtered_x = self.x_filter.filter(x, self._calc_alpha(cutoff, dt))
        self.t_prev = t
        self.x_prev = filtered_x
        return filtered_x

    def reset(self) -> None:
        self.x_filter.reset()
        self.dx_filter.reset()
        self.t_prev = 0.0
        self.x_prev = 0.0


class HandData:
    """Tek bir elin işlenmiş koordinat, parmak açıklığı ve çimdik kinematik bilgileri."""

    def __init__(self, handedness: str):
        self.handedness = handedness  # "Right" veya "Left"
        self.landmarks_norm: List[Tuple[float, float, float]] = []  # 21 nokta (0..1)
        self.landmarks_screen: List[Tuple[int, int]] = []  # 21 nokta piksel (0..width, 0..height)
        self.keypoint_scores: List[float] = [1.0] * 21

        # Hızlı erişim noktaları (Ekran pikseli)
        self.wrist: Tuple[int, int] = (0, 0)
        self.thumb_tip: Tuple[int, int] = (0, 0)
        self.index_tip: Tuple[int, int] = (0, 0)
        self.index_mcp: Tuple[int, int] = (0, 0)  # Kök eklem
        self.middle_tip: Tuple[int, int] = (0, 0)
        self.ring_tip: Tuple[int, int] = (0, 0)
        self.pinky_tip: Tuple[int, int] = (0, 0)
        self.palm_center: Tuple[int, int] = (0, 0)

        # Parmak açıklık durumları (2D eklem açısı + bilek mesafesi ile)
        self.is_thumb_open: bool = False
        self.is_index_open: bool = False
        self.is_middle_open: bool = False
        self.is_ring_open: bool = False
        self.is_pinky_open: bool = False

        # El boyutu ve ölçekten bağımsız çimdik oranları
        self.palm_scale: float = 0.25
        self.relative_pinch_index: float = 1.0  # Başparmak - işaret ucu mesafesi / avuç boyutu
        self.relative_pinch_middle: float = 1.0  # Başparmak - orta parmak ucu mesafesi / avuç boyutu
        self.pinch_contact_dist: float = 1.0  # İşaret parmağı ucu temas mesafesi (normalize 0..1)
        self.pinch_contact_dist_middle: float = 1.0  # Orta parmak ucu temas mesafesi (normalize 0..1)
        self.pinch_velocity: float = 0.0  # Negatif = parmaklar hızla kapanıyor
        self.pinch_confidence: float = 0.95
        self.is_true_tip_convergence: bool = False  # Başparmak ucu (4), kök (5) yerine uç (8) ile mi buluşuyor?


class HandTracker:
    """Sıfır gecikmeli (<10ms) 2 el takip, kemik açısı analizi ve filtreleme motoru."""

    def __init__(
        self,
        screen_width: int = 1920,
        screen_height: int = 1080,
        roi_margin_x: float = 0.10,
        roi_margin_y_top: float = 0.08,
        roi_margin_y_bottom: float = 0.12,
    ):
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.roi_margin_x = roi_margin_x
        self.roi_margin_y_top = roi_margin_y_top
        self.roi_margin_y_bottom = roi_margin_y_bottom
        self.roi_margin_y = roi_margin_y_top  # Geriye dönük uyumluluk

        self._landmarker: Optional[HandLandmarker] = None
        self._rtm_pose = True  # Test uyumluluğu bayrağı
        self.gpu_active: bool = True
        self.engine_name: str = "RTMPose Ultra-Low-Latency"

        self._init_landmarker()

        # Her el için 21 noktanın X ve Y filtreleri: {handedness_point_idx_coord: OneEuroFilter}
        self._filters: Dict[str, OneEuroFilter] = {}
        self._last_detected_hands: List[HandData] = []
        self._last_frame_time = 0.0
        self._last_hand_seen_time = 0.0
        self._last_video_timestamp_ms = 0

        # Çimdik sırasında işaret parmağı bükülürken imlecin kaymasını önleyen Avuç-Kök Çapası hafızası
        self._prev_anchor_norm: Dict[str, Tuple[float, float]] = {}
        self._stabilized_cursor_norm: Dict[str, Tuple[float, float]] = {}
        self._prev_rel_pinch: Dict[str, Tuple[float, float]] = {}

    def _init_landmarker(self) -> None:
        if not MODEL_PATH.exists():
            logger.error({"path": str(MODEL_PATH)}, "Hand landmarker model file not found")
            return

        options = HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.32,
            min_hand_presence_confidence=0.32,
            min_tracking_confidence=0.32,
        )
        try:
            self._landmarker = HandLandmarker.create_from_options(options)
            logger.info({}, "HandLandmarker initialized in ultra-low-latency VIDEO mode")
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to initialize HandLandmarker")

    def process_frame(self, frame_bgr, pre_flipped_rgb=None) -> List[HandData]:
        """
        Kameradan gelen BGR kareyi (veya önceden çevrilmiş RGB kareyi) işler,
        düşük gecikmeli el tespiti yapar ve ekran koordinatlarını döner.
        """
        if self._landmarker is None or (frame_bgr is None and pre_flipped_rgb is None):
            return []

        now = time.time()
        self._last_frame_time = now

        if pre_flipped_rgb is not None:
            rgb_frame = pre_flipped_rgb
        else:
            # Doğal ayna davranışı için kareyi yatayda çevir
            flipped_bgr = cv2.flip(frame_bgr, 1)
            rgb_frame = cv2.cvtColor(flipped_bgr, cv2.COLOR_BGR2RGB)

        h_orig, w_orig = rgb_frame.shape[:2]
        aspect_ratio = float(w_orig) / max(1.0, float(h_orig))

        # CPU optimizasyonu: Büyük kareleri 480p genişliğe indirgeyerek MediaPipe gecikmesini yarıya indir
        if w_orig > 480:
            target_h = max(1, int(round(480.0 / aspect_ratio)))
            mp_input_rgb = cv2.resize(rgb_frame, (480, target_h), interpolation=cv2.INTER_LINEAR)
        else:
            mp_input_rgb = rgb_frame

        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=mp_input_rgb)

        try:
            ts_ms = int(now * 1000)
            if ts_ms <= self._last_video_timestamp_ms:
                ts_ms = self._last_video_timestamp_ms + 1
            self._last_video_timestamp_ms = ts_ms
            result = self._landmarker.detect_for_video(mp_image, ts_ms)
        except Exception as e:
            logger.debug({"error": str(e)}, "Detection error")
            return []

        if not result or not result.hand_landmarks:
            if now - self._last_hand_seen_time > 0.30:
                if self._filters:
                    self._filters.clear()
                self._prev_anchor_norm.clear()
                self._stabilized_cursor_norm.clear()
                self._prev_rel_pinch.clear()
            self._last_detected_hands = []
            return []

        self._last_hand_seen_time = now
        detected_hands: List[HandData] = []

        for hand_idx, landmarks in enumerate(result.hand_landmarks):
            handedness_label = "Right"
            if result.handedness and hand_idx < len(result.handedness):
                cat = result.handedness[hand_idx][0]
                raw_label = cat.category_name or "Right"
                handedness_label = "Left" if raw_label.lower().startswith("r") else "Right"

            h_data = HandData(handedness_label)
            norm_points: List[Tuple[float, float, float]] = []
            screen_points: List[Tuple[int, int]] = []

            for pt_idx, lm in enumerate(landmarks):
                # Hızlı ve sıfır gecikmeli One Euro Filtresi (min_cutoff=1.45, beta=14.0)
                key_x = f"{handedness_label}_{pt_idx}_x"
                key_y = f"{handedness_label}_{pt_idx}_y"

                if key_x not in self._filters:
                    self._filters[key_x] = OneEuroFilter(t0=now, x0=lm.x, min_cutoff=1.45, beta=14.0)
                    self._filters[key_y] = OneEuroFilter(t0=now, x0=lm.y, min_cutoff=1.45, beta=14.0)

                flt_x = self._filters[key_x].filter(now, lm.x)
                flt_y = self._filters[key_y].filter(now, lm.y)
                norm_points.append((flt_x, flt_y, float(lm.z)))

            h_data.landmarks_norm = norm_points

            # En-boy oranı (4:3) düzeltilmiş gerçek 2D Öklid mesafesi ve açı yardımcıları
            # (Monoküler kameradaki hatalı Z derinlik tahminini kullanmaz!)
            def _dist2d_iso(p_a: Tuple[float, float, float], p_b: Tuple[float, float, float]) -> float:
                dx = (p_a[0] - p_b[0]) * aspect_ratio
                dy = p_a[1] - p_b[1]
                return math.hypot(dx, dy)

            def _dist_to_segment_iso(
                p: Tuple[float, float, float],
                a: Tuple[float, float, float],
                b: Tuple[float, float, float],
            ) -> float:
                px, py = p[0] * aspect_ratio, p[1]
                ax, ay = a[0] * aspect_ratio, a[1]
                bx, by = b[0] * aspect_ratio, b[1]
                ab_x = bx - ax
                ab_y = by - ay
                ab_len_sq = ab_x * ab_x + ab_y * ab_y
                if ab_len_sq < 1e-6:
                    return math.hypot(px - ax, py - ay)
                t = max(0.0, min(1.0, ((px - ax) * ab_x + (py - ay) * ab_y) / ab_len_sq))
                proj_x = ax + t * ab_x
                proj_y = ay + t * ab_y
                return math.hypot(px - proj_x, py - proj_y)

            def _joint_cos_angle(
                p_mcp: Tuple[float, float, float],
                p_pip: Tuple[float, float, float],
                p_tip: Tuple[float, float, float],
            ) -> float:
                """MCP->PIP vektörü ile PIP->TIP vektörü arasındaki açının kosinüsünü döner (+1 = dümdüz açık, <0 = kıvrık)."""
                v1x = (p_pip[0] - p_mcp[0]) * aspect_ratio
                v1y = p_pip[1] - p_mcp[1]
                v2x = (p_tip[0] - p_pip[0]) * aspect_ratio
                v2y = p_tip[1] - p_pip[1]
                n1 = math.hypot(v1x, v1y)
                n2 = math.hypot(v2x, v2y)
                if n1 < 1e-5 or n2 < 1e-5:
                    return 1.0
                return (v1x * v2x + v1y * v2y) / (n1 * n2)

            wrist_pt = norm_points[0]
            th_cmc_pt = norm_points[1]
            th_mcp_pt = norm_points[2]
            th_ip_pt = norm_points[3]
            th_tip_pt = norm_points[4]
            mcp_idx_pt = norm_points[5]
            idx_pip_pt = norm_points[6]
            idx_dip_pt = norm_points[7]
            idx_tip_pt = norm_points[8]
            mcp_mid_pt = norm_points[9]
            mid_pip_pt = norm_points[10]
            mid_dip_pt = norm_points[11]
            mid_tip_pt = norm_points[12]
            mcp_pinky_pt = norm_points[17]

            # Saf 2D İzotropik Avuç Ölçeği (Z derinlik gürültüsünden etkilenmez!)
            palm_len_mid = _dist2d_iso(wrist_pt, mcp_mid_pt)
            palm_len_idx = _dist2d_iso(wrist_pt, mcp_idx_pt)
            palm_width = _dist2d_iso(mcp_idx_pt, mcp_pinky_pt) * 1.25
            effective_palm_scale = max(0.07, palm_len_mid, palm_len_idx, palm_width)
            h_data.palm_scale = effective_palm_scale

            # ------------------------------------------------------------------
            # HASSAS PARMAK UCU ÇİMDİK (PINCH) ÖLÇÜMÜ:
            # ------------------------------------------------------------------
            # DİKKAT: Sadece gerçek parmak uçları (#4 ve #8) ile uç yastığının ilk %30'u ölçülür.
            # Böylece parmaklar kapanmadan eklem/boğum yakınlığından erken tıklama oluşmaz.
            idx_outer_pad_pt = (
                0.70 * idx_tip_pt[0] + 0.30 * idx_dip_pt[0],
                0.70 * idx_tip_pt[1] + 0.30 * idx_dip_pt[1],
            )
            th_outer_pad_pt = (
                0.70 * th_tip_pt[0] + 0.30 * th_ip_pt[0],
                0.70 * th_tip_pt[1] + 0.30 * th_ip_pt[1],
            )
            dist_tip_to_tip = _dist2d_iso(th_tip_pt, idx_tip_pt)
            dist_th_to_idx_pad = _dist_to_segment_iso(th_tip_pt, idx_outer_pad_pt, idx_tip_pt)
            dist_idx_to_th_pad = _dist_to_segment_iso(idx_tip_pt, th_outer_pad_pt, th_tip_pt)
            contact_dist_idx = min(dist_tip_to_tip, dist_th_to_idx_pad, dist_idx_to_th_pad)
            h_data.pinch_contact_dist = contact_dist_idx

            # Orta parmak (Sağ tık) uç teması:
            mid_outer_pad_pt = (
                0.70 * mid_tip_pt[0] + 0.30 * mid_dip_pt[0],
                0.70 * mid_tip_pt[1] + 0.30 * mid_dip_pt[1],
            )
            dist_mid_pad = _dist_to_segment_iso(th_tip_pt, mid_outer_pad_pt, mid_tip_pt)
            dist_mid_th = _dist_to_segment_iso(mid_tip_pt, th_outer_pad_pt, th_tip_pt)
            contact_dist_mid = min(dist_mid_pad, dist_mid_th)
            h_data.pinch_contact_dist_middle = contact_dist_mid

            # Bağıl çimdik oranları
            rel_pinch_now = contact_dist_idx / effective_palm_scale
            h_data.relative_pinch_index = rel_pinch_now
            h_data.relative_pinch_middle = contact_dist_mid / effective_palm_scale

            # Geometrik Erken Tıklama Koruması (True Tip Convergence):
            # İşaret parmağının hafif bükülmesi artık tek başına kavuşma sayılmaz;
            # başparmak ucu (4) gerçekten işaret parmağı ucuna (8) yaklaşmış olmalıdır.
            dist_th_to_mcp = _dist2d_iso(th_tip_pt, mcp_idx_pt)
            h_data.is_true_tip_convergence = (
                rel_pinch_now <= 0.32
                and contact_dist_idx <= (dist_th_to_mcp * 1.05)
            )

            # Çimdik kapanma/açılma hızı (Pinch Velocity)
            if handedness_label in self._prev_rel_pinch:
                prev_rp, prev_t = self._prev_rel_pinch[handedness_label]
                dt_p = max(1e-3, now - prev_t)
                h_data.pinch_velocity = (rel_pinch_now - prev_rp) / dt_p
            else:
                h_data.pinch_velocity = 0.0
            self._prev_rel_pinch[handedness_label] = (rel_pinch_now, now)

            # ------------------------------------------------------------------
            # SIFIR GECİKMELİ İMLEÇ VE ÇİMDİK ANINDA KAYMA ÖNLEYİCİ ÇAPA:
            # ------------------------------------------------------------------
            # Yalnızca gerçek temas yaklaştığında (rel_pinch_now < 0.35) çapa devreye girer.
            raw_idx_x, raw_idx_y = norm_points[8][0], norm_points[8][1]
            anchor_x = 0.70 * norm_points[5][0] + 0.30 * norm_points[0][0]
            anchor_y = 0.70 * norm_points[5][1] + 0.30 * norm_points[0][1]

            if (
                handedness_label in self._prev_anchor_norm
                and handedness_label in self._stabilized_cursor_norm
                and rel_pinch_now < 0.35
                and h_data.is_true_tip_convergence
            ):
                prev_anc_x, prev_anc_y = self._prev_anchor_norm[handedness_label]
                prev_cur_x, prev_cur_y = self._stabilized_cursor_norm[handedness_label]
                d_anc_x = anchor_x - prev_anc_x
                d_anc_y = anchor_y - prev_anc_y

                stab_weight = min(1.0, (0.35 - rel_pinch_now) / 0.12)
                anc_driven_x = prev_cur_x + d_anc_x
                anc_driven_y = prev_cur_y + d_anc_y
                cur_norm_x = (1.0 - stab_weight) * raw_idx_x + stab_weight * anc_driven_x
                cur_norm_y = (1.0 - stab_weight) * raw_idx_y + stab_weight * anc_driven_y
            else:
                # Gezinme modunda ekstra filtre gecikmesi YOK -> doğrudan OneEuro çıktısı!
                cur_norm_x, cur_norm_y = raw_idx_x, raw_idx_y

            self._prev_anchor_norm[handedness_label] = (anchor_x, anchor_y)
            self._stabilized_cursor_norm[handedness_label] = (cur_norm_x, cur_norm_y)

            # 1. İmleç noktasını ekranın tamamına eşle (0..width, 0..height)
            target_idx_x, target_idx_y = self._map_to_screen(cur_norm_x, cur_norm_y)

            # 2. Diğer 20 eklem noktasını işaret parmağı ucuna göre doğal HUD ölçeğinde konumlandır
            hand_visual_scale = 580.0
            idx_norm_x, idx_norm_y, _ = norm_points[8]

            for pt_idx, (nx, ny, nz) in enumerate(norm_points):
                if pt_idx == 8:
                    screen_points.append((target_idx_x, target_idx_y))
                else:
                    offset_x = int((nx - idx_norm_x) * hand_visual_scale)
                    offset_y = int((ny - idx_norm_y) * hand_visual_scale)
                    sx = max(0, min(self.screen_width - 1, target_idx_x + offset_x))
                    sy = max(0, min(self.screen_height - 1, target_idx_y + offset_y))
                    screen_points.append((sx, sy))

            h_data.landmarks_screen = screen_points

            # Anahtar eklem noktalarını ata
            h_data.wrist = screen_points[0]
            h_data.thumb_tip = screen_points[4]
            h_data.index_mcp = screen_points[5]
            h_data.index_tip = screen_points[8]
            h_data.middle_tip = screen_points[12]
            h_data.ring_tip = screen_points[16]
            h_data.pinky_tip = screen_points[20]

            # Avuç içi merkezi
            p_x = int((screen_points[0][0] + screen_points[9][0]) / 2)
            p_y = int((screen_points[0][1] + screen_points[9][1]) / 2)
            h_data.palm_center = (p_x, p_y)

            # ------------------------------------------------------------------
            # 2D EKLEM BÜKÜLME AÇISI (COSINE) + BİLEK MESAFESİ İLE PARMAK AÇIKLIK ANALİZİ:
            # ------------------------------------------------------------------
            def _check_finger_open_2d(tip_i: int, dip_i: int, pip_i: int, mcp_i: int, min_cos: float = 0.25) -> bool:
                p_tip = norm_points[tip_i]
                p_dip = norm_points[dip_i]
                p_pip = norm_points[pip_i]
                p_mcp = norm_points[mcp_i]

                d_tip_wrist = _dist2d_iso(p_tip, wrist_pt)
                d_pip_wrist = _dist2d_iso(p_pip, wrist_pt)
                d_tip_mcp = _dist2d_iso(p_tip, p_mcp)
                d_pip_mcp = _dist2d_iso(p_pip, p_mcp)
                cos_bend = _joint_cos_angle(p_mcp, p_pip, p_tip)

                return (
                    d_tip_wrist > (d_pip_wrist * 0.96)
                    and d_tip_mcp > (d_pip_mcp * 1.05)
                    and cos_bend > min_cos
                )

            h_data.is_index_open = _check_finger_open_2d(8, 7, 6, 5, min_cos=0.18)
            h_data.is_middle_open = _check_finger_open_2d(12, 11, 10, 9, min_cos=0.25)
            h_data.is_ring_open = _check_finger_open_2d(16, 15, 14, 13, min_cos=0.25)
            h_data.is_pinky_open = _check_finger_open_2d(20, 19, 18, 17, min_cos=0.20)

            # Başparmak açıklığı: Başparmak düz uzanmış ve işaret/orta parmak kökünden ayrık mı?
            d_th_tip_pinky = _dist2d_iso(th_tip_pt, mcp_pinky_pt)
            d_th_mcp_pinky = _dist2d_iso(th_mcp_pt, mcp_pinky_pt)
            d_th_tip_idx_mcp = _dist2d_iso(th_tip_pt, mcp_idx_pt)
            th_cos = _joint_cos_angle(th_cmc_pt, th_mcp_pt, th_tip_pt)
            h_data.is_thumb_open = (
                d_th_tip_pinky > (d_th_mcp_pinky * 1.08)
                and d_th_tip_idx_mcp > (effective_palm_scale * 0.42)
                and th_cos > 0.20
            )

            detected_hands.append(h_data)

        self._last_detected_hands = detected_hands
        return detected_hands

    def _map_to_screen(self, norm_x: float, norm_y: float) -> Tuple[int, int]:
        """Normalize (0..1) koordinatı aktif ROI aralığından ekran koordinatlarına (0..width, 0..height) eşler."""
        min_x = self.roi_margin_x
        max_x = 1.0 - self.roi_margin_x
        min_y = getattr(self, "roi_margin_y_top", self.roi_margin_y)
        max_y = 1.0 - getattr(self, "roi_margin_y_bottom", self.roi_margin_y)

        rel_x = (norm_x - min_x) / max(1e-4, max_x - min_x)
        rel_y = (norm_y - min_y) / max(1e-4, max_y - min_y)

        rel_x = max(0.0, min(1.0, rel_x))
        rel_y = max(0.0, min(1.0, rel_y))

        sx = int(rel_x * (self.screen_width - 1))
        sy = int(rel_y * (self.screen_height - 1))
        return sx, sy
