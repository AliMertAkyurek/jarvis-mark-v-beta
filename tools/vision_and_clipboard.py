"""
Özellik 6, 7 ve 8: Görsel Zeka (Ekran & Kamera Analizi) ve Akıllı Pano Asistanı (tools/vision_and_clipboard.py)
Neden ayrı bir modül: Ekran yakalama, kamera karesi işleme ve Windows panosu (Clipboard)
okuma işlemlerini Bulut Görsel Zeka (Gemini Vision) ile tek bir temiz sınıfta birleştirmek için.
"""

import os
import io
import time
import ctypes
import base64
import subprocess
from pathlib import Path
from typing import Optional
from core.logger import logger

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOT_PATH = LOG_DIR / "last_screenshot.png"
WEBCAM_PATH = LOG_DIR / "last_webcam.jpg"


class VisionAndClipboardAgent:
    """
    Özellik 6: Ekran Görüntüsü Alıp Analiz Etme (analyze_screen)
    Özellik 7: Web Kamerası ile Görsel Asistan (analyze_webcam)
    Özellik 8: Akıllı Pano (Clipboard) Asistanı (process_clipboard)
    """

    @staticmethod
    def _find_jarvis_hud_hwnd() -> int:
        """
        Jarvis HUD penceresi görünür ve simge durumunda değilse HWND değerini döner.
        Neden: 'Ekrana Bak' komutu verildiğinde Jarvis kendi penceresini geçici olarak alta alıp
        arkadaki gerçek pencere/sekmenin görüntüsünü yakalayabilsin diye.
        """
        try:
            user32 = ctypes.windll.user32
            from tools.window_manager import find_hud_hwnd
            hud_hwnd = find_hud_hwnd(only_current_process=False)
            if hud_hwnd and user32.IsWindowVisible(hud_hwnd) and not user32.IsIconic(hud_hwnd):
                return int(hud_hwnd)

            fg = user32.GetForegroundWindow()
            if fg:
                length = user32.GetWindowTextLengthW(fg)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(fg, buf, length + 1)
                    title = (buf.value or "").upper()
                    if any(k in title for k in ("J.A.R.V.I.S", "JARVIS", "MARK VII HUD", "STARK INDUSTRIES", "127.0.0.1:8765")):
                        return int(fg)
        except Exception:
            pass
        return 0

    def capture_screen_base64(self, max_dim: int = 1600, jpeg_quality: int = 85) -> Optional[str]:
        """
        Hiçbir PowerShell veya konsol penceresi açmadan (PIL ImageGrab ile doğrudan bellekte)
        anlık ekran görüntüsü alır, boyutunu optimize eder ve Base64 formatında döner.
        Eğer ön planda Jarvis HUD penceresi varsa, arkadaki asıl ekranı yakalamak için
        HUD penceresini saliselik küçültüp görüntüyü aldıktan hemen sonra geri getirir.
        """
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            # Test modunda 1x1 şeffaf PNG Base64 döner
            return "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

        hud_hwnd = self._find_jarvis_hud_hwnd()
        user32 = ctypes.windll.user32 if os.name == "nt" else None
        minimized_by_us = False

        try:
            if hud_hwnd and user32:
                # SW_MINIMIZE = 6: Arkadaki asıl pencerenin görünmesi için HUD'u alta al ve Windows animasyonunun bitmesini bekle
                try:
                    from tools.window_manager import window_manager
                    if window_manager.is_window_available():
                        window_manager.minimize()
                except Exception:
                    pass
                user32.ShowWindow(hud_hwnd, 6)
                minimized_by_us = True
                time.sleep(0.55)

            # 1. Birincil Yöntem: PIL ImageGrab (Sıfır alt süreç, sıfır PowerShell penceresi, ~15ms)
            try:
                from PIL import Image, ImageGrab

                img = ImageGrab.grab()
                # Yüksek çözünürlüklü ekranlarda (4K / 2K) bulut zaman aşımını önlemek için orantılı küçült
                if img.width > max_dim or img.height > max_dim:
                    scale = min(max_dim / img.width, max_dim / img.height)
                    new_w = int(img.width * scale)
                    new_h = int(img.height * scale)
                    resample_filter = getattr(Image, "Resampling", Image).LANCZOS
                    img = img.resize((new_w, new_h), resample=resample_filter)

                rgb_img = img.convert("RGB")
                rgb_img.save(str(SCREENSHOT_PATH), format="JPEG", quality=jpeg_quality)
                buf = io.BytesIO()
                rgb_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
                raw_bytes = buf.getvalue()
                logger.info({"bytes": len(raw_bytes), "method": "ImageGrab_optimized"}, "Desktop screenshot captured silently")
                return base64.b64encode(raw_bytes).decode("ascii")
            except Exception as pil_err:
                logger.warning({"error": str(pil_err)}, "PIL ImageGrab fallback to silent .NET CopyFromScreen")

            # 2. Yedek Yöntem: Tamamen görünmez (CREATE_NO_WINDOW) .NET CopyFromScreen
            out_file = str(SCREENSHOT_PATH.resolve()).replace("\\", "\\\\")
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "Add-Type -AssemblyName System.Drawing; "
                "$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                "$bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height); "
                "$graphics = [System.Drawing.Graphics]::FromImage($bmp); "
                "$graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size); "
                f"$bmp.Save('{out_file}', [System.Drawing.Imaging.ImageFormat]::Png); "
                "$graphics.Dispose(); $bmp.Dispose();"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode == 0 and SCREENSHOT_PATH.exists():
                raw_bytes = SCREENSHOT_PATH.read_bytes()
                logger.info({"bytes": len(raw_bytes), "method": "powershell_hidden"}, "Desktop screenshot captured")
                return base64.b64encode(raw_bytes).decode("ascii")
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to capture desktop screenshot")
        finally:
            if minimized_by_us and hud_hwnd and user32:
                try:
                    from tools.window_manager import window_manager, focus_existing_hud_window
                    if window_manager.is_window_available():
                        window_manager.show_and_focus()
                    else:
                        # SW_RESTORE = 9: Görüntü alındıktan hemen sonra Jarvis HUD penceresini eski haline getir
                        user32.ShowWindow(hud_hwnd, 9)
                        focus_existing_hud_window()
                except Exception:
                    try:
                        user32.ShowWindow(hud_hwnd, 9)
                        user32.SetForegroundWindow(hud_hwnd)
                    except Exception:
                        pass
        return None

    def analyze_screen(self, user_prompt: str = "Ekranımda şu an ne görüyorsun? Özetle.", llm_client=None) -> str:
        """
        Özellik 6: Ekran görüntüsünü alır ve Bulut Yapay Zeka (Gemini Vision) ile analiz eder.
        """
        b64_img = self.capture_screen_base64()
        if not b64_img:
            return "Ekran görüntüsü alınırken bir hata oluştu efendim."

        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            analysis = llm_client.analyze_image(
                image_base64=b64_img,
                mime_type="image/jpeg",
                prompt=user_prompt or "Bu ekran görüntüsünde ne görüyorsun? Açık uygulamayı, metinleri veya varsa hataları Türkçe olarak tam açıkla.",
            )
            clean_an = (analysis or "").strip()
            if clean_an.lower().startswith("ekranınızı inceledim"):
                return clean_an
            return f"Ekranınızı inceledim efendim: {clean_an}"

        return (
            "Ekran görüntünüz başarıyla yakalandı ve 'logs/last_screenshot.png' olarak kaydedildi efendim. "
            "Görsel içeriği yorumlamam için Ayarlar menüsünden Gemini API anahtarınızı aktif edebilirsiniz."
        )

    def capture_webcam_base64(self) -> Optional[str]:
        """Web kamerasından tek bir anlık kare alır ve Base64 döner."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        try:
            from tools.camera_manager import camera_manager

            acquired = camera_manager.acquire("capture_webcam", "Anlık kare çekimi")
            if acquired:
                b64 = None
                for _ in range(25):
                    b64 = camera_manager.get_latest_frame_base64()
                    if b64:
                        break
                    time.sleep(0.1)
                camera_manager.release("capture_webcam")
                return b64
        except Exception as cam_mgr_err:
            logger.error({"error": str(cam_mgr_err)}, "capture_webcam_base64 failed")
        return None

    def analyze_webcam(self, user_prompt: str = "Kamerada ne görüyorsun?", llm_client=None, frame_base64: str = "") -> str:
        """
        Özellik 7: Web kamerasından kare yakalar (veya arayüzden gelen kareyi alır) ve Gemini Vision ile yorumlar.
        """
        b64_img = frame_base64.strip()

        if not b64_img and os.environ.get("JARVIS_TEST_MODE") == "1":
            b64_img = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

        # 1. Ortak Kamera Yöneticisi (CameraManager) üzerinden kareyi çek (Kural 1: Tek Kamera Sahibi)
        if not b64_img:
            b64_img = self.capture_webcam_base64() or ""

        if not b64_img:
            return (
                "Web kamerasına şu anda erişilemedi efendim. Kamera başka bir uygulama tarafından "
                "kullanılıyor olabilir veya Windows kamera izinleri kapalı olabilir."
            )

        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            analysis = llm_client.analyze_image(
                image_base64=b64_img,
                mime_type="image/jpeg",
                prompt=user_prompt or "Kameradaki bu görüntüde ne görüyorsun? Türkçe açıkla.",
            )
            logger.info({"source": "webcam"}, "Webcam frame analyzed with Gemini Vision")
            return f"Kameradan baktım efendim: {analysis}"

        return "Kamera görüntüsü alındı efendim. Görsel yorumlama için Gemini API anahtarınızı Ayarlar'dan tanımlayabilirsiniz."

    def read_clipboard_text(self) -> str:
        """
        Windows panosundaki (Ctrl+C ile kopyalanmış) metni okur.
        """
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return "def topla(a, b): return a + b  # Örnek pano metni"

        try:
            ps_cmd = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw"
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=4,
                creationflags=CREATE_NO_WINDOW,
            )
            return (res.stdout or "").strip()
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to read Windows clipboard")
            return ""

    def process_clipboard(self, instruction: str = "Kopyaladığım metni özetle ve açıkla", llm_client=None) -> str:
        """
        Özellik 8: Kullanıcının panoya (Clipboard) kopyaladığı metin veya kodu okur,
        isteğe göre çevirir, özetler veya kod hatasını bulur.
        """
        clip_text = self.read_clipboard_text()
        if not clip_text:
            return "Panonuzda (Clipboard) şu anda kopyalanmış bir metin bulunmuyor efendim. Önce bir metni Ctrl+C ile kopyalayabilirsiniz."

        logger.info({"chars": len(clip_text)}, "Clipboard content read for analysis")

        if llm_client and getattr(llm_client, "is_configured", lambda: False)():
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Sen Jarvis'sin. Kullanıcının panosundan (Clipboard) alınan aşağıdaki metni veya kodu "
                        "kullanıcının talimatına göre Türkçe olarak işle. Kısa ve net yanıt ver."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Kullanıcı Talimatı: {instruction}\n\nPanodaki İçerik:\n{clip_text[:4000]}",
                },
            ]
            reply = llm_client.chat(messages, format_json=False)
            if reply and not reply.startswith("HATA:"):
                return f"Panonuzdaki metni inceledim efendim: {reply}"

        preview = clip_text[:300].replace("\n", " ")
        return (
            f"Panonuzda {len(clip_text)} karakterlik metin bulunuyor efendim. "
            f"İçerik özeti: '{preview}'"
        )
