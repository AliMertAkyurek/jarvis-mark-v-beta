"""
tools/vision_overlay.py - J.A.R.V.I.S. 3D Saydam Holografik Kask Vizörü ve Sıfır Gecikmeli İmleç Motoru
Neden:
- PySide6 ile masaüstünün en üstünde duran, tamamen saydam, tıklamaları arkaya geçiren
  (WS_EX_TRANSPARENT) ve ekran görüntülerinde görünmeyen (WDA_EXCLUDEFROMCAPTURE)
  fütüristik Iron Man kask vizörü katmanı açar.
- Yapay zeka çıkarımı bağımsız arka plan iş parçacığında (_inference_loop) yalnızca yeni kamera
  karesi geldiğinde (~8ms içinde) çalışır.
- Çift filtreleme gecikmesi kaldırılarak parmak hareketi ile imleç arasında 1:1 anlık tepki sağlanır;
  başparmak ve işaret parmağı birleştiğinde ekranda da tam merkezde (sıfır boşlukla) birleşir.
"""

from __future__ import annotations

import ctypes
import math
import os
import sys
import threading
import time
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow

from core.logger import logger
from tools.camera_manager import camera_manager
from tools.cursor_manager import cursor_manager
from tools.gesture_actions import execute_gesture_action
from tools.gesture_classifier import GestureClassifier, GestureType
from tools.hand_tracker import HandData, HandTracker

user32 = ctypes.windll.user32

# El eklem bağlantıları (Kemikler)
HAND_CONNECTIONS = [
    # Başparmak
    (0, 1), (1, 2), (2, 3), (3, 4),
    # İşaret parmağı
    (0, 5), (5, 6), (6, 7), (7, 8),
    # Orta parmak
    (0, 9), (9, 10), (10, 11), (11, 12),
    # Yüzük parmağı
    (0, 13), (13, 14), (14, 15), (15, 16),
    # Serçe parmağı
    (0, 17), (17, 18), (18, 19), (19, 20),
    # Avuç içi kök bağlantıları
    (5, 9), (9, 13), (13, 17),
]

# Radyal Menü Dilimleri
RADIAL_MENU_ITEMS = [
    {"id": "media_play_pause", "label": "OYNAT / DURDUR", "icon": "⏯️"},
    {"id": "media_next", "label": "SONRAKİ PARÇA", "icon": "⏭️"},
    {"id": "volume_up", "label": "SESİ ARTIR", "icon": "🔊"},
    {"id": "volume_down", "label": "SESİ AZALT", "icon": "🔉"},
    {"id": "capture_screen", "label": "EKRAN YAKALA", "icon": "📸"},
    {"id": "exit_vision", "label": "VİZYONU KAPAT", "icon": "❌"},
]


class TransparentVisionWindow(QMainWindow):
    """Masaüstünün en üstünde duran saydam kask vizörü penceresi."""

    def __init__(self):
        super().__init__()

        self.screen_w = user32.GetSystemMetrics(0)
        self.screen_h = user32.GetSystemMetrics(1)

        # 1. Saydam ve tıklamayı arkaya geçiren pencere özellikleri
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput  # WS_EX_TRANSPARENT (tıklamalar arkadaki pencerelere geçer)
            | Qt.SubWindow
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)  # WS_EX_NOACTIVATE (odak çalmaz)

        self.setGeometry(0, 0, self.screen_w, self.screen_h)

        # 2. Modülleri başlat
        self.tracker = HandTracker(self.screen_w, self.screen_h)
        self.classifier = GestureClassifier()

        # Arka plan çıkarım (inference) durumu
        self._data_lock = threading.Lock()
        self._stop_inference = threading.Event()
        self._last_processed_frame_id: int = -1

        self.hands: List[HandData] = []
        self._active_hand: Optional[HandData] = None
        self.current_gesture: str = GestureType.NONE
        self.extra_info: dict = {}
        self._new_gesture_event: bool = False

        # Radyal menü durumu
        self.menu_active = False
        self.menu_center: Tuple[int, int] = (0, 0)
        self.selected_slice_idx: int = -1
        self.last_menu_action_time: float = 0.0
        self._pinch_release_counter: int = 0
        self._latest_camera_qimage: Optional[QImage] = None
        self._scanline_pixmap: Optional[QPixmap] = self._build_scanline_pixmap(276, 126)
        self._last_render_sig = None
        self._last_idle_paint: float = 0.0
        self._fps_count: int = 0
        self._fps_timer: float = time.time()
        self._current_fps: int = 60

        # Ekran görüntüsü koruması uygula
        self._apply_capture_protection()

        # Kamera akışını başlat (Kural 1) - Meşgulse 5 kez dene
        for _ in range(5):
            if camera_manager.acquire("vision_overlay", "Saydam Kask Vizörü"):
                break
            time.sleep(0.2)

        # Bağımsız arka plan acil çıkış tuş bekçisi (ESC ve Q tuşu - 0ms gecikmeli kesin çıkış)
        self._exit_watcher_thread = threading.Thread(
            target=self._emergency_exit_listener,
            name="jarvis-vision-emergency-exit",
            daemon=True,
        )
        self._exit_watcher_thread.start()

        # Arka plan AI çıkarım iş parçacığını başlat (UI thread'i asla bloklamaz)
        self._inference_thread = threading.Thread(
            target=self._inference_loop,
            name="jarvis-vision-inference",
            daemon=True,
        )
        self._inference_thread.start()

        # ~60 Hz (16ms) senkronize imleç ve akıllı kısmi yeniden çizim zamanlayıcısı
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_tracking)
        self.timer.start(16)

        logger.info({"engine": self.tracker.engine_name}, "TransparentVisionWindow initialized with zero-lag engine")

    def _emergency_exit_listener(self) -> None:
        """Windows global klavye dinleyicisi: ESC veya Q tuşuna basıldığında süreci anında ve kesinlikle sonlandırır."""
        while not self._stop_inference.is_set():
            try:
                if os.name == "nt":
                    esc_state = user32.GetAsyncKeyState(0x1B)  # VK_ESCAPE
                    q_state = user32.GetAsyncKeyState(0x51)    # VK_KEY_Q ('Q')
                    if (esc_state & 0x8001) or (q_state & 0x8001):
                        logger.info({}, "Emergency exit triggered (ESC/Q pressed). Restoring cursor and terminating vision overlay.")
                        try:
                            cursor_manager.restore_system_cursor()
                        except Exception:
                            pass
                        try:
                            camera_manager.release("vision_overlay")
                        except Exception:
                            pass
                        os._exit(0)
            except Exception:
                pass
            time.sleep(0.008)

    def _apply_capture_protection(self) -> None:
        """Kullanıcının ekranında görünmezlik ve DWM çakışmasını önlemek için WDA_EXCLUDEFROMCAPTURE uygulanmaz."""
        pass

    def _inference_loop(self) -> None:
        """
        Yalnızca kameradan YENİ kare geldiğinde (frame_id değiştiğinde) el takip motorunu
        ~8ms içinde çalıştıran bağımsız arka plan iş parçacığı.
        """
        while not self._stop_inference.is_set():
            ret, frame, frame_id, _ = camera_manager.get_latest_frame_with_id()
            if not ret or frame is None:
                if not camera_manager.is_active:
                    camera_manager.acquire("vision_overlay", "Saydam Kask Vizörü")
                time.sleep(0.02)
                continue

            if frame_id == self._last_processed_frame_id:
                time.sleep(0.002)
                continue

            self._last_processed_frame_id = frame_id
            flipped_rgb = None
            pip_qimg = None
            try:
                import cv2
                flipped_bgr = cv2.flip(frame, 1)
                flipped_rgb = cv2.cvtColor(flipped_bgr, cv2.COLOR_BGR2RGB)
                # Radar PIP için önbellekli 276x126 QImage'ı arka planda hazırla (paintEvent kopyası yok)
                pip_rgb = cv2.resize(flipped_rgb, (276, 126), interpolation=cv2.INTER_LINEAR)
                h_p, w_p, ch_p = pip_rgb.shape
                pip_qimg = QImage(pip_rgb.data, w_p, h_p, ch_p * w_p, QImage.Format_RGB888).copy()
            except Exception:
                pass

            try:
                detected_hands = self.tracker.process_frame(frame, pre_flipped_rgb=flipped_rgb)
                gesture, active_hand, extra = self.classifier.classify(detected_hands)

                with self._data_lock:
                    if pip_qimg is not None:
                        self._latest_camera_qimage = pip_qimg
                    self.hands = detected_hands
                    self._active_hand = active_hand
                    self.current_gesture = gesture
                    self.extra_info = extra
                    self._new_gesture_event = True
            except Exception as e:
                logger.debug({"error": str(e)}, "Vision inference loop exception")
                time.sleep(0.005)

    def _update_tracking(self) -> None:
        """Sıfır gecikmeyle imleci hareket ettiren ve jestleri uygulayan döngü."""
        # Fiziksel ESC veya Q tuşu ile güvenli ve anında çıkış
        if os.name == "nt":
            esc_state = user32.GetAsyncKeyState(0x1B)
            q_state = user32.GetAsyncKeyState(0x51)
            if (esc_state & 0x8001) or (q_state & 0x8001):
                logger.info({}, "ESC/Q key pressed in update loop; terminating vision overlay")
                cursor_manager.restore_system_cursor()
                camera_manager.release("vision_overlay")
                os._exit(0)

        now = time.time()
        self._fps_count += 1
        if now - self._fps_timer >= 1.0:
            self._current_fps = max(1, self._fps_count)
            self._fps_count = 0
            self._fps_timer = now

        with self._data_lock:
            active_hand = self._active_hand
            gesture = self.current_gesture
            extra = dict(self.extra_info)
            is_new_frame = self._new_gesture_event
            self._new_gesture_event = False

        # 👏 İKİ EL ÇARPMA KONTROLÜ -> JARVIS'İ TAMAMEN KAPAT
        if gesture == GestureType.TWO_HAND_CLAP:
            execute_gesture_action("shutdown_jarvis")
            return

        if active_hand:
            # Ekstra gecikme filtresi olmadan doğrudan OneEuro çıktısını kullan (Anlık 1:1 tepki!)
            idx_x, idx_y = active_hand.index_tip
            cursor_manager.notify_hand_active(idx_x, idx_y)

            # RADYAL MENÜ AÇILMA DENETİMİ
            if gesture == GestureType.OPEN_PALM and extra.get("menu_ready"):
                if not self.menu_active and (now - self.last_menu_action_time > 0.8):
                    self.menu_active = True
                    self.menu_center = active_hand.palm_center

            # RADYAL MENÜ AÇIKKEN SEÇİM KONTROLÜ
            if self.menu_active:
                mx, my = self.menu_center
                dx = idx_x - mx
                dy = idx_y - my
                dist = math.hypot(dx, dy)

                if dist > 45:
                    angle = math.degrees(math.atan2(dy, dx))
                    if angle < 0:
                        angle += 360
                    slice_idx = int((angle + 30) % 360 / 60)
                    self.selected_slice_idx = slice_idx % len(RADIAL_MENU_ITEMS)
                else:
                    self.selected_slice_idx = -1

                if gesture == GestureType.PINCH_INDEX and self.selected_slice_idx >= 0:
                    item = RADIAL_MENU_ITEMS[self.selected_slice_idx]
                    logger.info({"item": item["id"]}, "Radial menu item selected")
                    execute_gesture_action(item["id"])
                    self.menu_active = False
                    self.last_menu_action_time = now
                    cursor_manager.freeze_cursor(0.3)
                    if item["id"] == "exit_vision":
                        cursor_manager.restore_system_cursor()
                        camera_manager.release("vision_overlay")
                        os._exit(0)
                elif gesture == GestureType.FIST:
                    self.menu_active = False
            else:
                # NORMAL FARE İŞARET KONTROLÜ (Fiziksel fare oynatılmadıysa parmak ucu = fare)
                if not cursor_manager.is_physical_mouse_active():
                    rel_pinch = extra.get("relative_pinch_index", 1.0)
                    if rel_pinch < 0.27 and not cursor_manager._is_left_down:
                        # Tıklama anına gelince 120ms sarsıntı dondurma (yalnızca gerçek yakın temasta)
                        cursor_manager.freeze_cursor(0.12)

                    if gesture != GestureType.FIST:
                        cursor_manager.move_to(idx_x, idx_y)

                    if gesture == GestureType.PINCH_INDEX:
                        self._pinch_release_counter = 0
                        if not cursor_manager._is_left_down:
                            # İlk tık anında 0.16s imleç kilidi: tıklama anında kaymayı önler
                            cursor_manager.freeze_cursor(0.16)
                            cursor_manager.mouse_down()
                    elif is_new_frame:
                        if cursor_manager._is_left_down:
                            self._pinch_release_counter += 1
                            if self._pinch_release_counter >= 2:
                                cursor_manager.mouse_up()
                                self._pinch_release_counter = 0

                    if is_new_frame:
                        if gesture == GestureType.PINCH_MIDDLE:
                            if now - self.classifier._last_action_time > 0.4:
                                cursor_manager.mouse_click(right_click=True)
                                self.classifier._last_action_time = now

                        if gesture == GestureType.SCROLL_UP:
                            cursor_manager.scroll_wheel(120)
                        elif gesture == GestureType.SCROLL_DOWN:
                            cursor_manager.scroll_wheel(-120)
                else:
                    if cursor_manager._is_left_down:
                        cursor_manager.mouse_up()
        else:
            self.menu_active = False
            if cursor_manager._is_left_down:
                cursor_manager.mouse_up()

        # Windows DWM saydam pencereyi gereksiz yere 60Hz tam ekran yeniden boyamaktan kaçın
        render_sig = (
            bool(active_hand),
            active_hand.index_tip if active_hand else None,
            gesture,
            self.menu_active,
            self.selected_slice_idx,
            cursor_manager.is_physical_mouse_active(),
        )
        if is_new_frame or render_sig != self._last_render_sig or (now - self._last_idle_paint >= 0.12):
            self._last_render_sig = render_sig
            self._last_idle_paint = now
            self.update()

    def _build_scanline_pixmap(self, w: int, h: int) -> Optional[QPixmap]:
        """PIP radarındaki tarama çizgilerini bir kez önbelleğe alır."""
        try:
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            sp = QPainter(pm)
            sp.setPen(QPen(QColor(0, 243, 255, 30), 1.0))
            for sy in range(0, h, 4):
                sp.drawLine(0, sy, w, sy)
            sp.end()
            return pm
        except Exception:
            return None

    def paintEvent(self, event) -> None:
        """Tam saydam zemin üzerine fütüristik neon HUD el iskeletini ve menüyü çizer."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        with self._data_lock:
            hands_to_draw = list(self.hands)

        # 1. ÜST BİLGİ ROZETİ
        self._draw_hud_status_badge(painter, bool(hands_to_draw))

        # 2. HER EL İÇİN NEON İSKELET VE PARMAK UÇLARINI ÇİZ
        for hand in hands_to_draw:
            self._draw_hand_skeleton(painter, hand)

        # 3. RADYAL MENÜ AÇIKSA ÇİZ
        if self.menu_active:
            self._draw_radial_menu(painter)

        # 4. SAĞ ALT KÖŞE STARK HOLOGRAFİK KAMERA RADARI & TELEMETRİ PANELİ
        self._draw_camera_radar_panel(painter, hands_to_draw)

        painter.end()

    def _draw_hud_status_badge(self, p: QPainter, has_hands: bool) -> None:
        badge_w = 460
        badge_rect = QRectF(self.screen_w / 2 - (badge_w / 2), 14, badge_w, 32)
        p.setBrush(QBrush(QColor(6, 18, 32, 210)))
        p.setPen(QPen(QColor(0, 216, 255, 180), 1.2))
        p.drawRoundedRect(badge_rect, 16, 16)

        is_mouse_driving = cursor_manager.is_physical_mouse_active()

        dot_color = QColor(255, 190, 0) if is_mouse_driving else QColor(0, 255, 157)
        p.setBrush(QBrush(dot_color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(int(self.screen_w / 2 - (badge_w / 2) + 16), 25, 10, 10)

        p.setPen(QColor(220, 248, 255))
        p.setFont(QFont("Orbitron", 9, QFont.Bold))

        gesture_desc = "İMLEÇ GEZİNİYOR"
        if is_mouse_driving:
            gesture_desc = "🖱️ FARE KONTROLÜNDE"
        elif self.current_gesture == GestureType.PINCH_INDEX:
            gesture_desc = "🟢 SOL TIKLAMA / TUTMA"
        elif self.current_gesture == GestureType.PINCH_MIDDLE:
            gesture_desc = "SAĞ TIKLAMA"
        elif self.current_gesture in (GestureType.SCROLL_UP, GestureType.SCROLL_DOWN):
            gesture_desc = "SAYFA KAYDIRMA"
        elif self.menu_active:
            gesture_desc = "RADYAL MENÜ AKTİF"
        elif not has_hands:
            gesture_desc = "EL BEKLENİYOR..."

        p.drawText(
            badge_rect,
            Qt.AlignCenter,
            f"● HIZLI VİZYON // {gesture_desc}   [ESC: ÇIKIŞ]",
        )

    def _draw_hand_skeleton(self, p: QPainter, hand: HandData) -> None:
        is_mouse_driving = cursor_manager.is_physical_mouse_active()
        is_pinching = (self.current_gesture == GestureType.PINCH_INDEX) and not is_mouse_driving

        tip_x, tip_y = hand.index_tip
        raw_th_x, raw_th_y = hand.thumb_tip
        rel_pinch = getattr(hand, "relative_pinch_index", 1.0)
        is_converging = getattr(hand, "is_true_tip_convergence", False)

        # Çimdik anında (veya parmak uçları birbirine yaklaşırken) başparmak ucu (4)
        # doğrudan işaret parmağı merkezine (tip_x, tip_y) sıfır boşlukla birleşir!
        if is_pinching:
            th_display_x, th_display_y = tip_x, tip_y
        elif rel_pinch < 0.36 and is_converging and not is_mouse_driving:
            approach_w = max(0.0, min(0.95, (0.36 - rel_pinch) / 0.12))
            th_display_x = int((1.0 - approach_w) * raw_th_x + approach_w * tip_x)
            th_display_y = int((1.0 - approach_w) * raw_th_y + approach_w * tip_y)
        else:
            th_display_x, th_display_y = raw_th_x, raw_th_y

        # Kemik çizgilerini çiz
        bone_alpha = 65 if is_mouse_driving else 160
        bone_pen = QPen(QColor(0, 195, 255, bone_alpha), 2.0, Qt.SolidLine, Qt.RoundCap)
        p.setPen(bone_pen)

        for p_start_idx, p_end_idx in HAND_CONNECTIONS:
            p1 = hand.landmarks_screen[p_start_idx]
            p2 = hand.landmarks_screen[p_end_idx]
            if p_end_idx == 4:
                p2 = (th_display_x, th_display_y)
            elif p_end_idx == 8:
                p2 = (tip_x, tip_y)
            p.drawLine(p1[0], p1[1], p2[0], p2[1])

        # SADECE ANA EKLEM NOKTALARI (Bilek ve Parmak Uçları) ÇİZİLİR
        node_alpha = 80 if is_mouse_driving else 220
        p.setBrush(QBrush(QColor(128, 240, 255, node_alpha)))
        p.setPen(QPen(QColor(0, 110, 255, int(node_alpha * 0.8)), 1.0))

        # Bilek (0)
        p.drawEllipse(QPointF(hand.wrist[0], hand.wrist[1]), 3.5, 3.5)

        # Diğer Parmak Uçları (12: Orta, 16: Yüzük, 20: Serçe)
        for tip_pt in (hand.middle_tip, hand.ring_tip, hand.pinky_tip):
            p.drawEllipse(QPointF(tip_pt[0], tip_pt[1]), 4.5, 4.5)

        # Başparmak Ucu (4): Çimdik anında yeşil neon parlar ve işaret ucuyla tam merkezde birleşir
        th_color = QColor(0, 255, 157, 250) if is_pinching else QColor(128, 240, 255, node_alpha)
        p.setBrush(QBrush(th_color))
        p.setPen(QPen(QColor(0, 255, 157 if is_pinching else 110, 255), 1.2))
        p.drawEllipse(QPointF(th_display_x, th_display_y), 5.0 if is_pinching else 4.5, 5.0 if is_pinching else 4.5)

        # İŞARET PARMAĞI UCU: HOLOGRAFİK HEDEFLEME İMLECİ
        if is_mouse_driving:
            ring_color = QColor(0, 216, 255, 75)
        elif is_pinching:
            ring_color = QColor(0, 255, 157, 240)
        else:
            ring_color = QColor(0, 216, 255, 220)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ring_color, 2.5 if is_pinching else 1.8))
        target_radius = 11 if is_pinching else 17
        p.drawEllipse(QPointF(tip_x, tip_y), target_radius, target_radius)

        # Çimdik anında dış neon şok dalgası
        if is_pinching:
            p.setPen(QPen(QColor(0, 255, 157, 130), 1.4))
            p.drawEllipse(QPointF(tip_x, tip_y), target_radius + 7, target_radius + 7)

        # 4 nişangah çentiği
        p.setPen(QPen(ring_color, 1.6))
        p.drawLine(tip_x - target_radius - 5, tip_y, tip_x - target_radius + 2, tip_y)
        p.drawLine(tip_x + target_radius - 2, tip_y, tip_x + target_radius + 5, tip_y)
        p.drawLine(tip_x, tip_y - target_radius - 5, tip_x, tip_y - target_radius + 2)
        p.drawLine(tip_x, tip_y + target_radius - 2, tip_x, tip_y + target_radius + 5)

        # Merkez parlak nokta
        p.setBrush(QBrush(QColor(255, 255, 255, 250)))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(tip_x, tip_y), 3.0, 3.0)

        # AÇIK EL İLE MENÜ AÇILMA ŞARJ GÖSTERGESİ (Avuç içi merkezinde holografik sayaç)
        if self.current_gesture == GestureType.OPEN_PALM and not self.menu_active:
            prog = self.extra_info.get("open_palm_progress", 0.0)
            if prog > 0.08:
                pc_x, pc_y = hand.palm_center
                prog_r = 36
                rect_charge = QRectF(pc_x - prog_r, pc_y - prog_r, prog_r * 2, prog_r * 2)
                p.setBrush(QBrush(QColor(6, 24, 42, 140)))
                p.setPen(QPen(QColor(0, 216, 255, 80), 1.5, Qt.DotLine))
                p.drawEllipse(rect_charge)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(0, 255, 157, 230), 3.2, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(rect_charge, 90 * 16, int(-prog * 360 * 16))
                p.setFont(QFont("Orbitron", 8, QFont.Bold))
                p.setPen(QColor(200, 250, 255))
                p.drawText(QRectF(pc_x - 50, pc_y - 8, 100, 16), Qt.AlignCenter, f"%{int(prog * 100)}")

    def _draw_radial_menu(self, p: QPainter) -> None:
        cx, cy = self.menu_center
        inner_r = 55
        outer_r = 160
        num_items = len(RADIAL_MENU_ITEMS)
        step_angle = 360 / num_items

        for idx, item in enumerate(RADIAL_MENU_ITEMS):
            start_angle = idx * step_angle - 30
            is_selected = idx == self.selected_slice_idx

            bg_color = QColor(0, 216, 255, 130) if is_selected else QColor(8, 24, 44, 185)
            border_color = QColor(0, 255, 157, 240) if is_selected else QColor(0, 216, 255, 160)

            p.setBrush(QBrush(bg_color))
            p.setPen(QPen(border_color, 2.0 if is_selected else 1.2))

            pie_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
            p.drawPie(pie_rect, int(-start_angle * 16), int(-step_angle * 16))

            mid_rad = math.radians(start_angle + step_angle / 2)
            text_r = (inner_r + outer_r) / 2
            tx = cx + text_r * math.cos(mid_rad)
            ty = cy + text_r * math.sin(mid_rad)

            p.setPen(QColor(255, 255, 255) if is_selected else QColor(210, 244, 255))
            p.setFont(QFont("Rajdhani", 10, QFont.Bold))
            text_box = QRectF(tx - 65, ty - 18, 130, 36)
            p.drawText(text_box, Qt.AlignCenter, f"{item['icon']}\n{item['label']}")

        # Merkez göbeği
        p.setBrush(QBrush(QColor(4, 12, 22, 230)))
        p.setPen(QPen(QColor(0, 216, 255, 200), 2.0))
        p.drawEllipse(QPointF(cx, cy), inner_r, inner_r)
        p.setPen(QColor(180, 240, 255))
        p.setFont(QFont("Orbitron", 9, QFont.Bold))
        p.drawText(QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2), Qt.AlignCenter, "JEST\nMENÜ")

    def _draw_camera_radar_panel(self, p: QPainter, hands: List[HandData]) -> None:
        """Sağ alt köşeye Stark Holografik Kamera PIP & Telemetri Radarı çizer."""
        rw, rh = 296, 224
        rx = self.screen_w - rw - 24
        ry = self.screen_h - rh - 28
        panel_rect = QRectF(rx, ry, rw, rh)

        # Arka plan ve dış çerçeve
        p.setBrush(QBrush(QColor(4, 12, 24, 215)))
        p.setPen(QPen(QColor(0, 243, 255, 180), 1.5))
        p.drawRect(panel_rect)

        # Stark HUD L-Köşe Braketleri
        corner_len = 14
        p.setPen(QPen(QColor(0, 243, 255, 255), 2.5))
        p.drawLine(rx, ry, rx + corner_len, ry)
        p.drawLine(rx, ry, rx, ry + corner_len)
        p.drawLine(rx + rw, ry, rx + rw - corner_len, ry)
        p.drawLine(rx + rw, ry, rx + rw, ry + corner_len)
        p.drawLine(rx, ry + rh, rx + corner_len, ry + rh)
        p.drawLine(rx, ry + rh, rx, ry + rh - corner_len)
        p.drawLine(rx + rw, ry + rh, rx + rw - corner_len, ry + rh)
        p.drawLine(rx + rw, ry + rh, rx + rw, ry + rh - corner_len)

        # Üst Başlık Şeridi
        header_rect = QRectF(rx + 8, ry + 4, rw - 16, 20)
        p.setFont(QFont("Orbitron", 8, QFont.Bold))
        p.setPen(QColor(0, 243, 255))
        p.drawText(header_rect, Qt.AlignLeft | Qt.AlignVCenter, "// STARK VISION MK-VII")

        active_hand = hands[0] if hands else None
        hand_status = "EL BEKLENİYOR"
        if active_hand:
            hand_status = f"{'SAĞ' if active_hand.handedness == 'Right' else 'SOL'} EL"
        p.setPen(QColor(0, 255, 157) if active_hand else QColor(255, 180, 0))
        p.drawText(header_rect, Qt.AlignRight | Qt.AlignVCenter, f"{hand_status} | {self._current_fps} FPS")

        # Canlı Kamera Görüntü Kutusu (276x126px)
        cam_x = rx + 10
        cam_y = ry + 26
        cam_w = rw - 20
        cam_h = 126
        cam_rect = QRectF(cam_x, cam_y, cam_w, cam_h)
        p.setBrush(QBrush(QColor(2, 6, 14, 230)))
        p.setPen(QPen(QColor(0, 180, 255, 120), 1.0))
        p.drawRect(cam_rect)

        with self._data_lock:
            qimg = self._latest_camera_qimage

        if qimg is not None:
            try:
                p.drawImage(cam_rect, qimg)
            except Exception:
                pass

        # Önbelleklenmiş Scanline Tarama Çizgileri
        if self._scanline_pixmap is not None:
            p.drawPixmap(int(cam_x), int(cam_y), self._scanline_pixmap)

        # Aktif ROI Kutusu
        roi_x = cam_x + cam_w * 0.15
        roi_y = cam_y + cam_h * 0.15
        roi_w = cam_w * 0.70
        roi_h = cam_h * 0.70
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 243, 255, 150), 1.0, Qt.DashLine))
        p.drawRect(QRectF(roi_x, roi_y, roi_w, roi_h))

        # Kamera Üzerinde El İskeleti
        if active_hand and active_hand.landmarks_norm:
            p.setPen(QPen(QColor(0, 255, 157, 230), 1.2))
            for p1_i, p2_i in HAND_CONNECTIONS:
                lm1 = active_hand.landmarks_norm[p1_i]
                lm2 = active_hand.landmarks_norm[p2_i]
                px1 = cam_x + lm1[0] * cam_w
                py1 = cam_y + lm1[1] * cam_h
                px2 = cam_x + lm2[0] * cam_w
                py2 = cam_y + lm2[1] * cam_h
                p.drawLine(int(px1), int(py1), int(px2), int(py2))

            p.setBrush(QBrush(QColor(0, 243, 255, 240)))
            p.setPen(Qt.NoPen)
            for lm in active_hand.landmarks_norm:
                px = cam_x + lm[0] * cam_w
                py = cam_y + lm[1] * cam_h
                p.drawEllipse(QPointF(px, py), 1.8, 1.8)

        # Alt Telemetri ve Jest Rozeti Şeridi
        footer_y = ry + 158
        badge_rect = QRectF(rx + 10, footer_y, rw - 20, 22)

        badge_color = QColor(0, 243, 255)
        badge_text = "[ ✥ GEZİNME / İMLEÇ ]"

        is_mouse_driving = cursor_manager.is_physical_mouse_active()
        if is_mouse_driving:
            badge_color = QColor(245, 158, 11)
            badge_text = "[ 🖱️ FARE KONTROLÜNDE ]"
        elif self.current_gesture == GestureType.PINCH_INDEX:
            badge_color = QColor(16, 185, 129)
            badge_text = "[ ● SOL TIKLAMA ]"
        elif self.current_gesture == GestureType.PINCH_MIDDLE:
            badge_color = QColor(168, 85, 247)
            badge_text = "[ ◉ SAĞ TIK MENÜSÜ ]"
        elif self.current_gesture in (GestureType.SCROLL_UP, GestureType.SCROLL_DOWN):
            badge_color = QColor(59, 130, 246)
            badge_text = "[ ⇅ DİKEY KAYDIRMA ]"
        elif self.current_gesture == GestureType.FIST:
            badge_color = QColor(249, 115, 22)
            badge_text = "[ ⏸ KAVRAMA (İMLEÇ SABİT) ]"
        elif self.menu_active:
            badge_color = QColor(255, 255, 255)
            badge_text = "[ ❖ RADYAL MENÜ ]"
        elif not active_hand:
            badge_color = QColor(245, 158, 11)
            badge_text = "[ EL ARANIYOR... ]"

        p.setBrush(QBrush(QColor(6, 18, 32, 220)))
        p.setPen(QPen(badge_color, 1.2))
        p.drawRoundedRect(badge_rect, 4, 4)

        p.setFont(QFont("Orbitron", 8, QFont.Bold))
        p.setPen(badge_color)
        p.drawText(badge_rect, Qt.AlignCenter, badge_text)

        # Çimdik Yakınlık Ölçer (Pinch Meter Bar)
        meter_y = footer_y + 26
        meter_w = rw - 20
        p.setBrush(QBrush(QColor(10, 20, 32, 200)))
        p.setPen(QPen(QColor(0, 180, 255, 100), 1.0))
        p.drawRect(QRectF(rx + 10, meter_y, meter_w, 6))

        rel_pinch = self.extra_info.get("relative_pinch_index", 1.0)
        closeness = max(0.0, min(1.0, (0.80 - rel_pinch) / 0.40))
        fill_w = meter_w * closeness
        p.setBrush(QBrush(QColor(16, 185, 129) if closeness >= 0.95 else QColor(0, 243, 255, 200)))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(rx + 10, meter_y, fill_w, 6))

        # En alt çıkış bilgisi
        exit_rect = QRectF(rx + 10, meter_y + 8, rw - 20, 16)
        p.setFont(QFont("Rajdhani", 8, QFont.Bold))
        p.setPen(QColor(160, 200, 220))
        p.drawText(exit_rect, Qt.AlignCenter, "ÇIKIŞ: [ESC] TUŞU VEYA AÇIK EL -> VİZYONU KAPAT")

    def closeEvent(self, event) -> None:
        """Kapatılırken arka plan çıkarım döngüsünü, kamerayı ve imleci kesinlikle temizle."""
        try:
            self._stop_inference.set()
        except Exception:
            pass
        try:
            cursor_manager.restore_system_cursor()
        except Exception:
            pass
        try:
            camera_manager.release("vision_overlay")
        except Exception:
            pass
        super().closeEvent(event)
        os._exit(0)


def launch_vision_overlay():
    """Bağımsız vizör uygulamasını başlatır."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    window = TransparentVisionWindow()
    window.show()
    return app, window


if __name__ == "__main__":
    app, win = launch_vision_overlay()
    code = app.exec()
    try:
        cursor_manager.restore_system_cursor()
    except Exception:
        pass
    try:
        camera_manager.release("vision_overlay")
    except Exception:
        pass
    os._exit(code)
