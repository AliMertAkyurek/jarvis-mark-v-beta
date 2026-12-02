"""
Özellik 27: Nöbetçi Modu - Güvenlik ve Hareket Algılama (tools/sentry_mode.py)
Neden ayrı bir modül: Kullanıcı bilgisayar başından ayrıldığında web kamerasını
güvenlik kamerası olarak çalıştırır. Kareler arası farkı (OpenCV absdiff) izler,
hareket algıladığında fotoğraf kaydeder ve alert_bus / Telegram üzerinden bildirim iletir.
"""

import os
import time
import base64
import datetime
import threading
from pathlib import Path
from typing import Dict, Any, Optional
from core.logger import logger
from tools.alert_bus import alert_bus

BASE_DIR = Path(__file__).resolve().parent.parent
SENTRY_DIR = BASE_DIR / "data" / "sentry"
SENTRY_DIR.mkdir(parents=True, exist_ok=True)


class SentryMode:
    """Web kamerası üzerinden arka plan hareket algılama ve güvenlik nöbetçisi."""

    def __init__(self, messaging_agent=None):
        self.messaging_agent = messaging_agent
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._camera_ready_event = threading.Event()
        self._camera_error: Optional[str] = None
        self._is_active = False
        self._last_alert_time = 0.0
        self._alert_cooldown_sec = 10.0  # Bildirimlerin peş peşe boğulmaması için bekleme süresi
        self._trigger_count = 0
        self._last_trigger_timestamp: Optional[str] = None
        self._last_image_path: Optional[str] = None
        self._latest_frame_b64: str = ""
        self._lock = threading.Lock()

    def is_active(self) -> bool:
        return self._is_active

    def get_latest_frame_base64(self) -> str:
        """Nöbetçi modu aktifken yakalanan en son kamera karesini Base64 olarak döner."""
        return self._latest_frame_b64

    def start_sentry(self, sensitivity: int = 4500) -> str:
        """
        Nöbetçi modunu başlatır ve kameranın başarıyla açıldığını doğrular.
        sensitivity: Hareket eşiği (kontur piksel alanı, varsayılan 4500).
        """
        with self._lock:
            if self._is_active:
                return "Nöbetçi modu zaten aktif durumda efendim. Kamera alanı gözetliyor."

            self._stop_event.clear()
            self._camera_ready_event.clear()
            self._camera_error = None
            self._is_active = True
            self._thread = threading.Thread(
                target=self._monitor_loop,
                args=(sensitivity,),
                daemon=True,
                name="SentryMonitorThread",
            )
            self._thread.start()

        # Kameranın gerçekten açıldığından emin olmak için kısa süre (en fazla 2.5 sn) bekle
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            self._camera_ready_event.wait(timeout=2.5)
            if self._camera_error or not self._is_active:
                err_msg = self._camera_error or "Web kamerası açılamadı."
                return f"Nöbetçi modu başlatılamadı efendim: {err_msg}"

        logger.info({"sensitivity": sensitivity}, "Sentry mode started")
        return (
            "Nöbetçi modu aktif edildi efendim. Web kamerası gözetlemeye başladı; "
            "hareket algılanırsa fotoğraf çekip HUD ve Telegram üzerinden anında uyaracağım."
        )

    def stop_sentry(self) -> str:
        """Nöbetçi modunu durdurur ve kamerayı anında serbest bırakır."""
        thread_to_join: Optional[threading.Thread] = None
        with self._lock:
            if not self._is_active and not (self._thread and self._thread.is_alive()):
                return "Nöbetçi modu şu anda çalışmıyor efendim."

            self._stop_event.set()
            self._is_active = False
            thread_to_join = self._thread

        if thread_to_join and thread_to_join.is_alive():
            try:
                thread_to_join.join(timeout=1.5)
            except Exception:
                pass

        logger.info({"triggers": self._trigger_count}, "Sentry mode stopped")
        return (
            f"Nöbetçi modu sonlandırıldı ve web kamerası kapatıldı efendim. "
            f"Gözetleme süresince toplam {self._trigger_count} hareket kaydı tespit edildi."
        )

    def get_status(self) -> Dict[str, Any]:
        """Nöbetçi modunun mevcut durum bilgisini döner."""
        return {
            "active": self._is_active,
            "trigger_count": self._trigger_count,
            "last_trigger": self._last_trigger_timestamp,
            "last_image": self._last_image_path,
        }

    def _monitor_loop(self, sensitivity: int) -> None:
        """Arka plan kamera izleme döngüsü."""
        # Test modunda kamera açmadan bekleme döngüsü
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            self._camera_ready_event.set()
            while not self._stop_event.wait(timeout=0.2):
                pass
            return

        try:
            import cv2
        except ImportError:
            logger.error({}, "OpenCV not installed, cannot run SentryMode")
            self._camera_error = "OpenCV (cv2) görüntü işleme modülü bulunamadı."
            self._is_active = False
            self._camera_ready_event.set()
            alert_bus.push("Nöbetçi Modu başlatılamadı: OpenCV (cv2) kütüphanesi eksik.", level="error", source="sentry")
            return

        try:
            from tools.camera_manager import camera_manager

            ok = camera_manager.acquire("sentry_mode", "Nöbetçi Modu")
            if not ok:
                err = camera_manager.camera_error or "Web kamerasına erişilemedi (başka bir uygulama kullanıyor olabilir)."
                logger.warning({"error": err}, "Camera could not be opened for SentryMode")
                self._camera_error = err
                self._is_active = False
                self._camera_ready_event.set()
                alert_bus.push(f"Nöbetçi Modu uyarısı: {err}", level="warning", source="sentry")
                return

            self._camera_ready_event.set()
            prev_gray = None

            while not self._stop_event.is_set():
                ret, frame = camera_manager.get_latest_frame()
                if not ret or frame is None:
                    time.sleep(0.1)
                    continue

                self._latest_frame_b64 = camera_manager.get_latest_frame_base64()

                # Griye çevirip gürültüyü azaltmak için Gaussian blur uygula
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                gray = cv2.GaussianBlur(gray, (21, 21), 0)

                if prev_gray is None:
                    prev_gray = gray
                    time.sleep(0.25)
                    continue

                # İki kare arasındaki mutlak farkı hesapla
                frame_delta = cv2.absdiff(prev_gray, gray)
                thresh = cv2.threshold(frame_delta, 25, 255, cv2.THRESH_BINARY)[1]
                thresh = cv2.dilate(thresh, None, iterations=2)

                contours, _ = cv2.findContours(thresh.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                motion_detected = False

                for contour in contours:
                    if cv2.contourArea(contour) >= sensitivity:
                        motion_detected = True
                        break

                prev_gray = gray

                if motion_detected:
                    now = time.time()
                    if (now - self._last_alert_time) >= self._alert_cooldown_sec:
                        self._last_alert_time = now
                        self._handle_motion_detected(frame, cv2)

                # CPU kullanımını %1 civarında tutmak için döngü arası kısa bekleme
                self._stop_event.wait(timeout=0.25)

        except Exception as e:
            logger.error({"error": str(e)}, "Error in sentry monitor loop")
            self._camera_error = str(e)[:80]
            self._camera_ready_event.set()
            alert_bus.push(f"Nöbetçi modu hatası: {str(e)[:80]}", level="error", source="sentry")
        finally:
            try:
                from tools.camera_manager import camera_manager

                camera_manager.release("sentry_mode")
            except Exception:
                pass
            self._is_active = False

    def _handle_motion_detected(self, frame, cv2_module) -> None:
        """Hareket tespit edildiğinde fotoğraf kaydeder, HUD ve Telegram'a anında bildirir."""
        now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        readable_time = datetime.datetime.now().strftime("%H:%M:%S")
        img_filename = f"sentry_{now_str}.jpg"
        save_path = SENTRY_DIR / img_filename

        try:
            cv2_module.imwrite(str(save_path), frame)
            self._last_image_path = str(save_path)
        except Exception as e:
            logger.warning({"error": str(e)}, "Could not save sentry snapshot")

        self._trigger_count += 1
        self._last_trigger_timestamp = readable_time

        alert_msg = f"🚨 NÖBETÇİ MODU UYARISI: Saat {readable_time} itibarıyla kamerada hareket algılandı! (Kayıt #{self._trigger_count})"
        alert_bus.push(alert_msg, level="danger", source="sentry")
        logger.info({"time": readable_time, "file": img_filename}, "Motion detected by sentry mode")

        # Telegram botu yapılandırılmışsa hem fotoğrafı hem bildirimi doğrudan telefona gönder
        if self.messaging_agent:
            try:
                caption = f"🚨 Hareket Tespit Edildi!\n🕒 Saat: {readable_time}\n📸 Kayıt No: #{self._trigger_count} ({img_filename})"
                sent_photo = False
                if hasattr(self.messaging_agent, "send_telegram_photo") and save_path.exists():
                    sent_photo = self.messaging_agent.send_telegram_photo(str(save_path), caption=caption)
                if not sent_photo:
                    self.messaging_agent.send_telegram_message(caption)
            except Exception as e:
                logger.warning({"error": str(e)}, "Failed to send telegram sentry alert")
