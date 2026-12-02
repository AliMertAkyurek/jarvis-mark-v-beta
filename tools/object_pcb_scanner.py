"""
tools/object_pcb_scanner.py - Fiziksel Nesne, Kitap, Barkod/QR ve Devre Kartı Tarayıcı (#23)
SOLID Prensipleri:
- Single Responsibility: Kameradan anlık görüntü yakalayıp yerel QR/Barkod çözümleme
  ve Gemini Vision AI ile donanım/elektronik/kitap tanıma analizini yürütür.
- Kural: Kamera kullanımında ortak camera_manager üzerinden acquire/release mekanizması
  sayesinde çakışmaları ve donanım kilitlenmelerini önler.
"""

from __future__ import annotations

import base64
import os
import time
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

from core.logger import logger
from tools.camera_manager import camera_manager
from voice.tts import enforce_jarvis_plain_text


class ObjectPCBScanner:
    """Kameradan fiziksel nesne, kitap, barkod/QR kod ve elektronik PCB devrelerini analiz eder."""

    def __init__(self) -> None:
        self._qr_detector = cv2.QRCodeDetector()

    def detect_qr_code(self, frame: np.ndarray) -> Tuple[bool, str]:
        """
        Görüntüde QR / barkod matrisi olup olmadığını OpenCV ile 0ms gecikmeyle yerel çözer.
        """
        if frame is None or frame.size == 0:
            return False, ""
        try:
            data, bbox, _ = self._qr_detector.detectAndDecode(frame)
            if data and data.strip():
                return True, data.strip()
        except Exception as e:
            logger.warning({"error": str(e)}, "QR detector error")
        return False, ""

    def _create_synthetic_frame(self) -> np.ndarray:
        """Test veya kamera yokluğunda kullanılacak sentetik devre/nesne karesi oluşturur."""
        frame = np.full((360, 480, 3), 40, dtype=np.uint8)
        # Yeşil PCB devre alanı
        cv2.rectangle(frame, (60, 60), (420, 300), (34, 139, 34), -1)
        # Bakır yollar ve entegre çip simülasyonu
        cv2.rectangle(frame, (180, 120), (300, 240), (20, 20, 20), -1)
        cv2.putText(frame, "STARK MCU", (195, 185), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.line(frame, (80, 80), (180, 150), (0, 215, 255), 2)
        cv2.line(frame, (400, 280), (300, 210), (0, 215, 255), 2)
        return frame

    def capture_scan_frame(self, max_wait_sec: float = 2.0) -> Optional[np.ndarray]:
        """
        camera_manager üzerinden kamerayı güvenle devralır, auto-exposure'ın
        oturmasını bekleyip en net kareyi alır ve kamerayı bırakır.
        """
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return self._create_synthetic_frame()

        acquired = camera_manager.acquire("object_scanner", "Object & PCB Scan")
        if not acquired:
            logger.error({}, "Could not acquire camera for object scan")
            return None

        frame = None
        end_time = time.time() + max_wait_sec
        try:
            # Işık ve odak dengesi için birkaç salise bekle ve son kareyi çek
            time.sleep(0.35)
            while time.time() < end_time:
                frame = camera_manager.get_latest_frame()
                if frame is not None and frame.size > 0:
                    break
                time.sleep(0.08)
        except Exception as ex:
            logger.error({"error": str(ex)}, "Error during object scanner frame capture")
        finally:
            camera_manager.release("object_scanner")

        return frame

    def scan_camera_object(
        self,
        mode: str = "auto",
        custom_prompt: str = "",
        llm_client: Optional[Any] = None,
        frame: Optional[np.ndarray] = None,
    ) -> Dict[str, Any]:
        """
        Kameradaki nesneyi, kitabı veya devre kartını tarar.
        QR kod varsa çözer ve Vision AI ile detaylı teknik analiz üretir.
        """
        if frame is None:
            frame = self.capture_scan_frame()

        if frame is None or frame.size == 0:
            return {
                "status": "error",
                "message": "Kameradan görüntü alınamadı efendim. Kamera bağlantısını kontrol edin.",
                "spoken_reply": "Kameradan görüntü alınamadı efendim. Kamera bağlantısını kontrol edin.",
                "qr_detected": False,
                "qr_data": "",
                "details": "Kamera kare yakalama başarısız.",
            }

        # 1. Yerel QR/Barkod Taraması
        qr_found, qr_data = self.detect_qr_code(frame)

        # 2. Görüntüyü JPEG Base64'e dönüştür
        success, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not success:
            return {
                "status": "error",
                "message": "Görüntü kodlama hatası oluştu.",
                "spoken_reply": "Görüntü işlenirken bir sorun oluştu efendim.",
                "qr_detected": qr_found,
                "qr_data": qr_data,
                "details": "",
            }

        b64_img = base64.b64encode(buffer).decode("ascii")

        # 3. Vision AI Analiz İstemi (Stark Mühendislik Analizi)
        analysis_prompt = (
            "Sen Stark Industries J.A.R.V.I.S. mühendislik ve nesne analiz modülüsün. "
            "Kameradaki bu nesneyi, kitabı, belgeyi veya elektronik devre kartını incele. "
            "1. Eğer bir ELEKTRONİK DEVRE / KOMPONENT (Arduino, ESP32, direnç, sensör, entegre vb.) ise: "
            "Komponentin adını, çalışma voltajını, pin yapısını ve tipik kullanım amacını belirt. "
            "2. Eğer bir KİTAP / BELGE / ÜRÜN ise: Başlığını, yazar/marka bilgisini ve ne işe yaradığını açıkla. "
            f"{f'Görüntüde şu QR/barkod tespit edildi: {qr_data}. ' if qr_found else ''}"
            f"{f'Kullanıcı özel notu: {custom_prompt}. ' if custom_prompt else ''}"
            "HUD ekranı için yapılandırılmış teknik detay ver. En sonda ise seslendirilmek üzere "
            "maksimum 1-2 cümlelik soğukkanlı ve kullanıcıya 'efendim' şeklinde hitap eden bir J.A.R.V.I.S. özeti ekle."
        )

        analysis_result = ""
        spoken_reply = ""

        if os.environ.get("JARVIS_TEST_MODE") == "1":
            analysis_result = "Test karesi: Sentetik Stark MCU mikrodenetleyici kartı incelendi."
            spoken_reply = "Kameradaki nesneyi inceledim efendim. Teknik detaylar ekrana yansıtıldı."
        elif llm_client and getattr(llm_client, "is_configured", lambda: False)():
            try:
                analysis_result = llm_client.analyze_image(
                    image_base64=b64_img,
                    mime_type="image/jpeg",
                    prompt=analysis_prompt,
                )
            except Exception as e:
                logger.error({"error": str(e)}, "Vision AI object analysis failed")
                analysis_result = f"Görsel analiz servisi yanıt veremedi: {str(e)}"

        if not analysis_result:
            if qr_found:
                analysis_result = f"QR Kod tespit edildi: {qr_data}\nKomponent/nesne yerel matris üzerinden doğrulandı."
                spoken_reply = f"Kameradaki QR kod çözüldü efendim: {qr_data}."
            else:
                analysis_result = (
                    "Kameradaki nesne veya devre kartı algılandı. "
                    "Ayrıntılı pin şeması ve bileşen analizi için Ayarlar menüsünden Gemini API anahtarınızı tanımlayabilirsiniz."
                )
                spoken_reply = "Kameradaki nesneyi inceledim efendim. Teknik detaylar ekrana yansıtıldı."

        if not spoken_reply:
            spoken_reply = enforce_jarvis_plain_text(analysis_result, max_sentences=2)

        return {
            "status": "success",
            "qr_detected": qr_found,
            "qr_data": qr_data,
            "details": analysis_result,
            "spoken_reply": spoken_reply,
            "timestamp": time.time(),
        }


object_pcb_scanner = ObjectPCBScanner()
