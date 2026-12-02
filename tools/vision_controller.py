"""
tools/vision_controller.py - J.A.R.V.I.S. El Hareketi Vizyon Süreç Yöneticisi
Neden:
- PySide6 saydam vizör penceresini ana web sunucusunu bloklamadan bağımsız bir arka plan süreci
  olarak başlatır ve sonlandırır.
- Sesli komutlar ("el kontrolünü aç", "vizyon modunu başlat", "vizyonu kapat") ve
  HUD arayüzü butonları için tek bir kontrol noktası sunar.
- Kural 7: Kapanış anında fare imlecinin anında geri getirilmesini denetler.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional, Tuple, List

from core.logger import logger
from tools.cursor_manager import cursor_manager


class VisionController:
    """Saydam vizör sürecini yöneten kontrol sınıfı."""

    _instance: Optional["VisionController"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "VisionController":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self._proc: Optional[subprocess.Popen] = None
        self._suspended_camera_consumers: List[str] = []
        atexit.register(self.stop_vision_mode)

    @property
    def is_active(self) -> bool:
        if self._proc is not None:
            if self._proc.poll() is None:
                return True
            self._proc = None
        return False

    def start_vision_mode(self) -> Tuple[bool, str]:
        """Saydam vizör sürecini başlatır."""
        with self._lock:
            if self.is_active:
                return True, "Holografik el takibi ve vizyon modu zaten aktif efendim."

            from tools.camera_manager import camera_manager
            self._suspended_camera_consumers = camera_manager.suspend_for_external_process()
            time.sleep(0.35)  # DirectShow sürücüsünün serbest kalması için güvenlik payı

            base_dir = Path(__file__).resolve().parent.parent
            venv_py = base_dir / ".venv" / "Scripts" / "python.exe"
            python_exe = str(venv_py) if venv_py.exists() else sys.executable
            cmd = [python_exe, "-m", "tools.vision_overlay"]

            try:
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=str(base_dir),
                    creationflags=creation_flags,
                )
                time.sleep(0.6)
                if self._proc.poll() is not None:
                    camera_manager.resume_after_external_process(self._suspended_camera_consumers)
                    self._proc = None
                    return False, "Kamera veya vizyon katmanı başlatılamadı efendim."

                logger.info({"pid": self._proc.pid}, "Vision overlay process launched")
                return True, "Holografik el takibi ve kamera radar katmanı başlatıldı efendim. Sağ alt köşedeki kamera çerçevesinden elinizi görebilir, ESC tuşuyla çıkabilirsiniz."
            except Exception as e:
                camera_manager.resume_after_external_process(self._suspended_camera_consumers)
                logger.error({"error": str(e)}, "Failed to launch vision overlay")
                return False, f"Vizyon modu başlatılamadı: {str(e)[:80]}"

    def stop_vision_mode(self) -> Tuple[bool, str]:
        """Saydam vizör sürecini durdurur ve imleci kesinlikle geri yükler."""
        with self._lock:
            # Kural 7: İlk iş olarak sistem imlecini kurtar
            cursor_manager.restore_system_cursor()

            if not self.is_active:
                from tools.camera_manager import camera_manager
                camera_manager.resume_after_external_process(self._suspended_camera_consumers)
                self._suspended_camera_consumers = []
                return True, "Vizyon modu zaten kapalı efendim."

            try:
                if self._proc:
                    self._proc.terminate()
                    time.sleep(0.2)
                    if self._proc.poll() is None:
                        self._proc.kill()
                    self._proc = None
            except Exception as e:
                logger.warning({"error": str(e)}, "Error stopping vision overlay process")

            # Ana süreç kamera tüketicilerini geri yükle
            try:
                from tools.camera_manager import camera_manager
                camera_manager.resume_after_external_process(self._suspended_camera_consumers)
            except Exception:
                pass
            self._suspended_camera_consumers = []

            cursor_manager.restore_system_cursor()
            logger.info({}, "Vision overlay stopped")
            return True, "Holografik el takibi katmanı kapatıldı efendim."

    def toggle_vision_mode(self) -> Tuple[bool, str]:
        if self.is_active:
            return self.stop_vision_mode()
        else:
            return self.start_vision_mode()


# Singleton örneği
vision_controller = VisionController()
