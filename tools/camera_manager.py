"""
tools/camera_manager.py - J.A.R.V.I.S. Ortak Kamera Yöneticisi (Kural 1)
Neden:
- Windows'ta tek bir web kamerasına aynı anda birden fazla sürecin veya modülün
  doğrudan cv2.VideoCapture() açması donanım çakışmasına ve çökmeye yol açar.
- El Hareketi Vizyonu, Nöbetçi Modu ve 'Kameraya Bak' araçlarının kamerayı
  çakışmadan, tek bir arka plan okuma iş parçacığından ortak kare alarak paylaşmasını sağlar.
- Hiçbir modül kamerayı kullanmadığında donanım anında serbest bırakılır (K5 - Gizlilik).
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from core.logger import logger


class CameraManager:
    """Ortak donanım kamera yöneticisi singleton sınıfı."""

    _instance: Optional["CameraManager"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "CameraManager":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self._cap = None
        self._capture_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()

        # Kayıtlı aktif tüketiciler: {consumer_id: reason_str}
        self._active_consumers: Dict[str, str] = {}
        # Kare dinleyicileri: {consumer_id: callback(frame)}
        self._frame_listeners: Dict[str, Callable] = {}

        self._latest_frame = None
        self._latest_frame_b64: Optional[str] = None
        self._frame_timestamp: float = 0.0
        self._frame_counter: int = 0

        self._camera_error: Optional[str] = None
        self._camera_index: int = 0
        self._fps: float = 30.0

    @property
    def is_active(self) -> bool:
        """Kameranın aktif olarak açık ve çalışır durumda olup olmadığını döner."""
        with self._state_lock:
            return self._cap is not None and self._cap.isOpened() and not self._stop_event.is_set()

    @property
    def active_consumers(self) -> Dict[str, str]:
        with self._state_lock:
            return dict(self._active_consumers)

    @property
    def camera_error(self) -> Optional[str]:
        return self._camera_error

    def acquire(self, consumer_id: str, reason: str = "") -> bool:
        """
        Bir modül kamerayı kullanmak istediğinde çağrılır.
        Kamera kapalıysa başlatır, zaten açıksa mevcut akışı paylaşır.
        """
        with self._state_lock:
            self._active_consumers[consumer_id] = reason or "Kamera kullanımı"
            logger.info({"consumer": consumer_id, "total": len(self._active_consumers)}, "Camera acquired by consumer")

            if self._cap is not None and self._cap.isOpened() and self._capture_thread and self._capture_thread.is_alive():
                return True

            return self._start_capture_thread_locked()

    def release(self, consumer_id: str) -> None:
        """
        Bir modül kamera işini bitirdiğinde çağrılır.
        Tüm tüketiciler ayrıldığında donanım tamamen kapatılır.
        """
        with self._state_lock:
            self._active_consumers.pop(consumer_id, None)
            self._frame_listeners.pop(consumer_id, None)
            logger.info({"consumer": consumer_id, "remaining": len(self._active_consumers)}, "Camera released by consumer")

            if not self._active_consumers:
                self._stop_capture_thread_locked()

    def get_subscriber_count(self) -> int:
        """Kayıtlı aktif kamera tüketicisi sayısını döner."""
        with self._state_lock:
            return len(self._active_consumers)

    def register_consumer(self, consumer_id: str, reason: str = "") -> bool:
        """Tüketici kaydı (acquire aliası)."""
        return self.acquire(consumer_id, reason)

    def unregister_consumer(self, consumer_id: str) -> None:
        """Tüketici kaydını silme (release aliası)."""
        self.release(consumer_id)

    def register_listener(self, consumer_id: str, callback: Callable) -> None:
        """Her yeni kare geldiğinde tetiklenecek fonksiyonu kaydeder."""
        with self._state_lock:
            self._frame_listeners[consumer_id] = callback

    def unregister_listener(self, consumer_id: str) -> None:
        with self._state_lock:
            self._frame_listeners.pop(consumer_id, None)

    def suspend_for_external_process(self) -> list[str]:
        """
        Harici bir alt süreç (örn: vision_overlay) kameraya doğrudan erişebilsin diye
        ana süreçteki kamera donanımını geçici olarak tamamen serbest bırakır.
        Askıya alınan aktif tüketicilerin kimlik listesini döner.
        """
        with self._state_lock:
            consumers = list(self._active_consumers.keys())
            logger.info({"consumers": consumers}, "Suspending camera manager for external process")
            self._stop_capture_thread_locked()
        time.sleep(0.25)
        return consumers

    def resume_after_external_process(self, previous_consumers: list[str]) -> bool:
        """
        Harici alt süreç kapandıktan sonra askıya alınan kamera tüketicilerini geri yükler
        ve kamerayı ana süreçte tekrar devreye alır.
        """
        if not previous_consumers:
            return True
        with self._state_lock:
            for c in previous_consumers:
                if c not in self._active_consumers:
                    self._active_consumers[c] = "Geri yüklenen kamera oturumu"
            logger.info({"consumers": previous_consumers}, "Resuming camera manager after external process")
            return self._start_capture_thread_locked()

    def get_latest_frame(self) -> Tuple[bool, Optional[object]]:
        """En son yakalanan kareyi ve başarı durumunu döner (kare kopya olarak verilir)."""
        with self._state_lock:
            if self._latest_frame is None:
                return False, None
            return True, self._latest_frame.copy()

    def get_latest_frame_with_id(self) -> Tuple[bool, Optional[object], int, float]:
        """En son yakalanan kareyi, benzersiz kare sayacını ve zaman damgasını döner."""
        with self._state_lock:
            if self._latest_frame is None:
                return False, None, 0, 0.0
            return True, self._latest_frame.copy(), self._frame_counter, self._frame_timestamp

    def get_latest_frame_base64(self) -> Optional[str]:
        """En son kareyi JPEG base64 dizesi olarak döner (yalnızca istendiğinde kodlanır)."""
        with self._state_lock:
            frame_ref = self._latest_frame
            cached_b64 = self._latest_frame_b64

        if cached_b64:
            return cached_b64
        if frame_ref is not None:
            try:
                import cv2
                ok, buf = cv2.imencode(".jpg", frame_ref, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if ok:
                    b64_str = base64.b64encode(buf.tobytes()).decode("ascii")
                    with self._state_lock:
                        self._latest_frame_b64 = b64_str
                    return b64_str
            except Exception:
                pass
        return None

    def _start_capture_thread_locked(self) -> bool:
        """İç kilit altındayken kamera donanımını açar ve okuma iş parçacığını başlatır."""
        try:
            import cv2
        except ImportError:
            self._camera_error = "OpenCV (cv2) modülü yüklü değil."
            logger.error({}, "OpenCV not installed, cannot open camera")
            return False

        self._camera_error = None
        self._stop_event.clear()

        # Windows'ta DirectShow (CAP_DSHOW) önce denenir; meşgulse kısa aralıklarla 3 kez yinelenir
        cap = None
        for attempt in range(3):
            cap = cv2.VideoCapture(self._camera_index, cv2.CAP_DSHOW)
            if cap and cap.isOpened():
                break
            if cap:
                try:
                    cap.release()
                except Exception:
                    pass
                cap = None
            time.sleep(0.15)
            cap = cv2.VideoCapture(self._camera_index)
            if cap and cap.isOpened():
                break
            if cap:
                try:
                    cap.release()
                except Exception:
                    pass
                cap = None
            if attempt < 2:
                time.sleep(0.2)

        if not cap or not cap.isOpened():
            self._camera_error = "Web kamerası açılamadı (başka bir uygulama kullanıyor olabilir)."
            logger.warning({}, "Camera hardware could not be opened")
            return False

        # Düşük gecikme için MJPG sıkıştırması, 1 karelik tampon (buffer) ve 60 FPS talebi
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 60)

        # İlk açılışta auto-exposure ısınması (ilk 5 kare)
        for _ in range(5):
            ret, warm_frame = cap.read()
            if ret and warm_frame is not None:
                self._latest_frame = warm_frame
                self._frame_counter += 1
                self._frame_timestamp = time.time()
            time.sleep(0.015)

        self._cap = cap
        self._capture_thread = threading.Thread(target=self._capture_loop, name="jarvis-camera-loop", daemon=True)
        self._capture_thread.start()
        logger.info({}, "Camera capture thread started with MJPG low-latency mode")
        return True

    def _stop_capture_thread_locked(self) -> None:
        """Kamera iş parçacığını durdurur ve donanımı serbest bırakır."""
        self._stop_event.set()
        if self._cap:
            try:
                self._cap.release()
            except Exception as e:
                logger.warning({"error": str(e)}, "Error releasing VideoCapture")
            self._cap = None

        self._latest_frame = None
        self._latest_frame_b64 = None
        logger.info({}, "Camera hardware released completely")

    def _capture_loop(self) -> None:
        """Arka planda kesintisiz ve sıfır ek gecikmeyle kamera karesi okuyan döngü."""
        while not self._stop_event.is_set():
            if not self._cap or not self._cap.isOpened():
                break

            ret, frame = self._cap.read()
            if not ret or frame is None:
                time.sleep(0.015)
                continue

            now = time.time()

            with self._state_lock:
                self._latest_frame = frame
                self._latest_frame_b64 = None  # Yalnızca get_latest_frame_base64() çağrıldığında tembel (lazy) kodlanır
                self._frame_timestamp = now
                self._frame_counter += 1
                listeners = list(self._frame_listeners.values())

            # Kayıtlı dinleyicilere kareyi ilet (kilit dışında çağrılır)
            for listener in listeners:
                try:
                    listener(frame)
                except Exception as listener_err:
                    logger.debug({"error": str(listener_err)}, "Frame listener exception")

            time.sleep(0.002)


# Singleton örneği
camera_manager = CameraManager()
