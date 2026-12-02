"""
J.A.R.V.I.S. // STARK INDUSTRIES MARK VII HUD — Native Masaüstü Başlatıcı (desktop_app.py)
SOLID Prensipleri:
- Single Responsibility: Windows masaüstü ortamında J.A.R.V.I.S. native penceresini (pywebview),
  tek pencere (single-instance) kilidini ve arka plan sunucusunu başlatır.
- Open/Closed: Genişletilebilir başlatma parametreleri.

Neden:
- Harici tarayıcı sekmesi (`msedge --app` veya `webbrowser.open`) açılmasını engeller.
- Tepsi simgesine veya kısayola tıklandığında birden fazla pencere açılmasını önler,
  mevcut pencereyi öne getirir (Tek Pencere İlkesi).
"""

import os
import sys
import time
import json
import threading
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from tools.window_manager import (
    window_manager,
    focus_existing_hud_window,
    acquire_single_instance_mutex,
    wait_and_focus_existing_instance,
)
from core.logger import logger

ICO_PATH = BASE_DIR / "ui" / "jarvis.ico"
HUD_URL = "http://127.0.0.1:8765"


def _is_server_alive() -> bool:
    """Yerel J.A.R.V.I.S. sunucusunun çalışıp çalışmadığını hızlı soket + HTTP kontrolüyle doğrular."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.12)
            if sock.connect_ex(("127.0.0.1", 8765)) != 0:
                return False
    except Exception:
        return False

    try:
        req = urllib.request.Request(f"{HUD_URL}/api/ping")
        with urllib.request.urlopen(req, timeout=0.35) as res:
            return res.status == 200
    except Exception:
        return False


def _request_remote_window_focus() -> bool:
    """Zaten çalışan sunucuya pencereyi öne getirmesi için istek gönderir."""
    try:
        req_data = json.dumps({"action": "show_and_focus"}).encode("utf-8")
        req = urllib.request.Request(
            f"{HUD_URL}/api/window_control",
            data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.0) as res:
            return res.status == 200
    except Exception:
        return False


def main():
    # Windows Görev Çubuğunda J.A.R.V.I.S. kimliğini ve gruplamasını zorunlu kıl
    try:
        import ctypes
        myappid = "starkindustries.jarvis.markvii.hud"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass

    # Windows'un arka planda ses ve mikrofon iş parçacıklarını uyutmasını / yavaşlatmasını engelle (EcoQoS kapalı)
    try:
        import ctypes
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

        class _PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_ulong),
                ("ControlMask", ctypes.c_ulong),
                ("StateMask", ctypes.c_ulong),
            ]

        h_proc = ctypes.windll.kernel32.GetCurrentProcess()
        state = _PROCESS_POWER_THROTTLING_STATE(1, 0x1, 0x0)
        ctypes.windll.kernel32.SetProcessInformation(h_proc, 4, ctypes.byref(state), ctypes.sizeof(state))
        # Oyun ve diğer tam ekran uygulamaların CPU önceliğini ezmemek için NORMAL_PRIORITY_CLASS kullan
        ctypes.windll.kernel32.SetPriorityClass(h_proc, 0x00000020)  # NORMAL_PRIORITY_CLASS
    except Exception:
        pass

    # Konsol UTF-8 desteği
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    elif hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    # 1. TEK PENCERE VE TEKİL SÜREÇ KİLİDİ: Eğer Jarvis zaten çalışıyorsa ikinci pencere AÇMA
    if not acquire_single_instance_mutex():
        logger.info({}, "Jarvis instance already running (Win32 Mutex acquired); focusing existing HUD and exiting")
        wait_and_focus_existing_instance(8765)
        sys.exit(0)

    if _is_server_alive():
        logger.info({}, "Server already running; focusing existing instance and exiting")
        _request_remote_window_focus()
        focus_existing_hud_window()
        sys.exit(0)

    try:
        from tools.startup_manager import startup_manager
        startup_manager.sync_startup_path_if_enabled()
    except Exception:
        pass

    # 2. Arka plan sunucusunu ayrı bir daemon iş parçacığında başlat (open_window=False)
    #    Sunucu modülleri yüklenirken ana iş parçacığı paralel olarak pywebview penceresini hazırlar.
    def _run_server_bg():
        from server import launch_hud
        launch_hud(port=8765, open_window=False)

    server_thread = threading.Thread(
        target=_run_server_bg,
        daemon=True,
        name="JarvisHUDServerThread",
    )
    server_thread.start()

    # 3. Gömülü Native Masaüstü Penceresini Paralel Hazırla (pywebview)
    try:
        import webview

        # Sunucunun hazır olmasını bekle (en fazla 10 saniye, 30ms aralıkla hızlı kontrol)
        for _ in range(330):
            if _is_server_alive():
                break
            time.sleep(0.03)

        win = webview.create_window(
            title="J.A.R.V.I.S. // STARK INDUSTRIES MARK VII HUD",
            url=HUD_URL,
            width=1440,
            height=900,
            min_size=(240, 80),
            resizable=True,
            frameless=True,
            easy_drag=False,  # Sadece üst başlıktaki pywebview-drag-region sürüklenebilir
            background_color="#02070d",
        )
        window_manager.set_window(win)

        def _on_hud_closing():
            if not window_manager.is_destroying():
                window_manager.hide()
                return False
            return True

        try:
            win.events.closing += _on_hud_closing
        except Exception:
            pass

        from tools.window_manager import enable_window_resize
        enable_window_resize()

        logger.info({}, "Starting native pywebview Mark VII HUD window")
        webview.start(icon=str(ICO_PATH) if ICO_PATH.exists() else None, debug=False)
    except Exception as e:
        logger.error({"error": str(e)}, "pywebview failed to start; running server in foreground")
        # Eğer pywebview çalışmazsa sunucuyu ayakta tut
        server_thread.join()


if __name__ == "__main__":
    main()
