"""
Özellik 4: Görsel Masaüstü Ajanı — "Benim Yerime Tıkla ve Yap" (tools/gui_automation_agent.py)
Neden: Kullanıcının 'ekrandaki X butonuna tıkla' veya 'X kutusuna Y yaz' komutlarını
Gemini Vision ile ekran koordinatlarını bulup Win32 API üzerinden fare/klavye ile icra eder.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import time
from typing import Any, Dict, Optional

from core.logger import logger

# Win32 Fare ve Klavye Sabitleri
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_CONTROL = 0x11
KEYEVENTF_KEYUP = 0x0002

DANGEROUS_TARGET_KEYWORDS = [
    "format",
    "sil",
    "delete",
    "kapat",
    "shutdown",
    "restart",
    "banka",
    "şifre",
    "password",
    "kart",
]


class GuiAutomationAgent:
    """Ekrandaki görsel öğeleri tespit edip fare tıklaması ve metin yazımı yapan ajan."""

    def __init__(self):
        pass

    def _is_dangerous(self, description: str) -> bool:
        low = (description or "").lower()
        return any(k in low for k in DANGEROUS_TARGET_KEYWORDS)

    def locate_element_on_screen(
        self,
        target_description: str,
        vision_clipboard=None,
        llm_client=None,
    ) -> Dict[str, Any]:
        """Gemini Vision kullanarak hedef öğenin normalize (0-1) ve piksel koordinatlarını döner."""
        if not target_description:
            return {"found": False, "reason": "Hedef tanımı boş"}

        if self._is_dangerous(target_description):
            return {
                "found": False,
                "reason": "Güvenlik kuralı gereği bu hedef üzerinde otomatik tıklama yapılamaz",
            }

        # Ekran boyutları
        try:
            screen_w = ctypes.windll.user32.GetSystemMetrics(0)
            screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        except Exception:
            screen_w, screen_h = 1920, 1080

        # Test modu ise simüle et
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return {
                "found": True,
                "x_norm": 0.5,
                "y_norm": 0.5,
                "x": screen_w // 2,
                "y": screen_h // 2,
                "label": target_description,
            }

        low_target = str(target_description or "").lower().strip()
        # Windows Başlat menüsü hızlı koordinatı (Sol alt köşe)
        if low_target in ("başlat", "başlat menüsü", "başlat butonu", "başlat düğmesi", "start", "windows", "windows butonu"):
            return {
                "found": True,
                "x_norm": 0.02,
                "y_norm": 0.98,
                "x": 24,
                "y": screen_h - 24,
                "label": "Windows Başlat Menüsü",
            }

        if not vision_clipboard or not llm_client:
            return {"found": False, "reason": "Görsel analiz bileşenleri hazır değil"}

        b64 = vision_clipboard.capture_screen_base64()
        if not b64:
            return {"found": False, "reason": "Ekran görüntüsü alınamadı"}

        prompt = (
            f"Ekrandaki '{target_description}' öğesinin merkez koordinatlarını 0.0 ile 1.0 arasında "
            f"normalize edilmiş olarak yalnızca şu JSON formatında ver:\n"
            f'{{"found": true, "x_norm": 0.5, "y_norm": 0.5, "label": "{target_description}"}}\n'
            f'Eğer öğe ekranda yoksa veya emin değilsen yalnızca {{"found": false}} döndür. Başka metin yazma.'
        )

        try:
            # Gemini Vision çağrısı (generate_with_image veya analyze_image)
            if hasattr(llm_client, "generate_with_image"):
                response = llm_client.generate_with_image(prompt, b64, mime_type="image/png")
            elif hasattr(llm_client, "analyze_image"):
                response = llm_client.analyze_image(image_base64=b64, mime_type="image/png", prompt=prompt)
            else:
                response = ""
            # JSON ayıkla
            match = re.search(r"\{.*\}", response, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                if data.get("found"):
                    x_n = float(data.get("x_norm", 0.5))
                    y_n = float(data.get("y_norm", 0.5))
                    x_px = int(x_n * screen_w)
                    y_px = int(y_n * screen_h)
                    return {
                        "found": True,
                        "x_norm": x_n,
                        "y_norm": y_n,
                        "x": x_px,
                        "y": y_px,
                        "label": data.get("label", target_description),
                    }
        except Exception as e:
            logger.error({"error": str(e), "target": target_description}, "GUI element location failed")

        return {"found": False, "reason": f"'{target_description}' ekranda bulunamadı"}

    def click_target(
        self,
        target_description: str,
        vision_clipboard=None,
        llm_client=None,
        double_click: bool = False,
    ) -> str:
        """Hedef öğeyi ekranda bulup sol tıklar."""
        low_target = str(target_description or "").lower().strip()
        # Deterministik Windows Sistem Öğeleri Hızlı Yolu
        if low_target in ("başlat", "başlat menüsü", "başlat butonu", "başlat düğmesi", "start", "windows", "windows butonu"):
            if os.environ.get("JARVIS_TEST_MODE") != "1" and os.name == "nt":
                user32 = ctypes.windll.user32
                user32.keybd_event(0x5B, 0, 0, 0)
                time.sleep(0.05)
                user32.keybd_event(0x5B, 0, 2, 0)
            return "Windows Başlat menüsü açıldı efendim."

        if low_target in ("arama", "arama kutusu", "search"):
            if os.environ.get("JARVIS_TEST_MODE") != "1" and os.name == "nt":
                user32 = ctypes.windll.user32
                user32.keybd_event(0x5B, 0, 0, 0)
                user32.keybd_event(0x53, 0, 0, 0)
                time.sleep(0.05)
                user32.keybd_event(0x53, 0, 2, 0)
                user32.keybd_event(0x5B, 0, 2, 0)
            return "Windows arama alanı açıldı efendim."

        if low_target in ("masaüstü", "masaüstünü göster", "desktop"):
            if os.environ.get("JARVIS_TEST_MODE") != "1" and os.name == "nt":
                user32 = ctypes.windll.user32
                user32.keybd_event(0x5B, 0, 0, 0)
                user32.keybd_event(0x44, 0, 0, 0)
                time.sleep(0.05)
                user32.keybd_event(0x44, 0, 2, 0)
                user32.keybd_event(0x5B, 0, 2, 0)
            return "Masaüstü gösterildi efendim."

        res = self.locate_element_on_screen(target_description, vision_clipboard, llm_client)
        if not res.get("found"):
            return res.get("reason") or f"Efendim, ekranda '{target_description}' öğesini tespit edemedim."

        x = res["x"]
        y = res["y"]
        label = res.get("label", target_description)

        if os.environ.get("JARVIS_TEST_MODE") != "1":
            from tools.win_automation import click_at
            click_at(x, y, double_click=double_click)

        action_type = "çift tıklandı" if double_click else "tıklandı"
        return f"Ekrandaki '{label}' öğesine ({x}, {y}) {action_type} efendim."

    def click_and_type(
        self,
        target_description: str,
        text_to_type: str,
        vision_clipboard=None,
        llm_client=None,
    ) -> str:
        """Hedef öğeye tıklayıp panodan yapıştırma yöntemiyle metni yazar."""
        click_res = self.click_target(target_description, vision_clipboard, llm_client)
        if "tespit edemedim" in click_res:
            return click_res

        clean_text = str(text_to_type or "")
        if not clean_text:
            return f"'{target_description}' seçildi efendim."

        if os.environ.get("JARVIS_TEST_MODE") != "1":
            from tools.win_automation import paste_text
            paste_text(clean_text, delay_after=0.1)

        return f"'{target_description}' alanına '{clean_text}' yazıldı efendim."


gui_automation_agent = GuiAutomationAgent()
gui_agent = gui_automation_agent
