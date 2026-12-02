"""
Windows Sistem Tepsisi (Tray) Simge Yöneticisi (tools/tray_manager.py)
SOLID Prensipleri:
- Single Responsibility: Windows görev çubuğunun sağ alt bildirim alanındaki (System Tray)
  J.A.R.V.I.S. Ark Reaktörü simgesini ve menüsünü yönetir.
- Open/Closed: Menü elemanları genişletilebilir.

Neden:
- Kullanıcının "HUD'u kapattığımda arka planda çalışsın, sağ altta simgesi kalsın,
  oradan açıp kapatabileyim" isteğini yerine getirir.
"""

import os
import atexit
import sys
import time
import threading
from pathlib import Path
from typing import Optional
from PIL import Image
import pystray
from core.logger import logger
from tools.startup_manager import startup_manager
from tools.window_manager import window_manager, focus_existing_hud_window, find_hud_hwnd
if os.name == "nt":
    import ctypes

BASE_DIR = Path(__file__).resolve().parent.parent
ICO_PATH = BASE_DIR / "ui" / "jarvis.ico"
DEFAULT_HUD_URL = "http://127.0.0.1:8765"


class TrayManager:
    """Windows bildirim alanında (sağ altta) J.A.R.V.I.S. arka plan bekçisini yöneten sınıf."""

    def __init__(self, hud_url: str = DEFAULT_HUD_URL):
        self.hud_url = hud_url
        self._icon: Optional[pystray.Icon] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._last_open_time = 0.0

    def _open_hud_window(self, icon=None, item=None) -> None:
        """
        HUD arayüzünü açar veya mevcut açık pencereyi tek sekme olarak öne getirir.
        Harici tarayıcı veya ikinci bir pencere asla açmaz.
        """
        now = time.time()
        if now - self._last_open_time < 1.2:
            return  # Çok hızlı art arda tıklamalarda ardışık tetiklemeyi önle
        self._last_open_time = now

        # Native masaüstü penceresini ve Win32 odaklamasını çalıştır
        success = window_manager.show_and_focus()
        logger.info({"url": self.hud_url, "focused": success}, "HUD window show_and_focus triggered from tray")

    def _toggle_startup_from_tray(self, icon=None, item=None) -> None:
        """Sistem tepsisi menüsünden başlangıçta çalışmayı açıp kapatır."""
        res = startup_manager.toggle_startup()
        logger.info({"result": res}, "Toggled startup from tray")
        if self._icon:
            self._icon.update_menu()

    def _is_startup_checked(self, item=None) -> bool:
        """Başlangıçta çalışma kutucuğunun işaretli olup olmadığını döner."""
        return startup_manager.is_startup_enabled()

    def _quit_jarvis(self, icon=None, item=None) -> None:
        """J.A.R.V.I.S.'ı tamamen sonlandırır, açık HUD penceresini/sekmesini anında kapatır ve tüm süreçleri sonlandırır."""
        logger.info({}, "Full shutdown requested from system tray icon")
        # 1. Native HUD penceresini ve görev çubuğu sekmesini hemen gizle/yok et
        try:
            window_manager.destroy()
        except Exception:
            pass

        if os.name == "nt":
            try:
                hwnd = find_hud_hwnd()
                if hwnd:
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(hwnd, 0)  # SW_HIDE
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass

        try:
            if self._icon:
                self._icon.stop()
        except Exception:
            pass

        # 0.1 saniye sonra tüm süreci tamamen sonlandır
        def _force_exit():
            time.sleep(0.1)
            os._exit(0)

        t = threading.Thread(target=_force_exit, daemon=True)
        t.start()

    def _build_menu(self) -> pystray.Menu:
        """Tepsi menüsünü oluşturur."""
        return pystray.Menu(
            pystray.MenuItem(
                "🔷 J.A.R.V.I.S. HUD'u Aç",
                self._open_hud_window,
                default=True,  # Çift tıklamada veya tek sol tıklamada bu çalışır
            ),
            pystray.MenuItem(
                "⚡ Durum: Çevrimiçi (Bulut AI)",
                lambda icon, item: None,
                enabled=False,
            ),
            pystray.MenuItem(
                "🚀 Başlangıçta Otomatik Çalıştır",
                self._toggle_startup_from_tray,
                checked=self._is_startup_checked,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "❌ J.A.R.V.I.S.'ı Kapat (Çıkış)",
                self._quit_jarvis,
            ),
        )

    def start_tray_async(self) -> None:
        """Sistem tepsisi simgesini arka planda (daemon thread) başlatır."""
        with self._lock:
            if self._icon is not None and self._thread is not None and self._thread.is_alive():
                return  # Zaten çalışıyor

            try:
                if ICO_PATH.exists():
                    img = Image.open(ICO_PATH)
                else:
                    img = Image.new("RGBA", (64, 64), color=(0, 200, 255, 255))
            except Exception as e:
                logger.error({"error": str(e)}, "Tray icon image could not be loaded")
                img = Image.new("RGBA", (64, 64), color=(0, 200, 255, 255))

            self._icon = pystray.Icon(
                name="JarvisAssistant",
                icon=img,
                title="J.A.R.V.I.S. v3.0 - Çevrimiçi\n(Açmak için tıklayın, çıkış için sağ tıklayın)",
                menu=self._build_menu(),
            )

            def _runner():
                try:
                    self._icon.run()
                except Exception as ex:
                    logger.error({"error": str(ex)}, "Tray icon loop error")

            self._thread = threading.Thread(target=_runner, name="JarvisTrayThread", daemon=True)
            self._thread.start()
            logger.info({}, "System tray icon launched in background")

    def stop_tray(self) -> None:
        """Sistem tepsisi simgesini durdurur ve bildirim alanından temizler."""
        with self._lock:
            if self._icon:
                try:
                    self._icon.visible = False
                    self._icon.stop()
                except Exception:
                    pass
                self._icon = None


tray_manager = TrayManager()
atexit.register(tray_manager.stop_tray)
