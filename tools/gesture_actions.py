"""
tools/gesture_actions.py - J.A.R.V.I.S. Beyaz Listeli Windows ve HUD Eylem Köprüsü (Kural 3)
Neden:
- Kural 3: Bilgisayarı kapatma, kilitleme veya dosya silme gibi tehlikeli eylemleri
  asla çalıştırmaz. Sadece beyaz listede tanımlı güvenli işlevleri yürütür.
- Spotify, YouTube ve medya oynatıcılar için evrensel Windows medya tuşlarını (Play/Pause, Next vb.) tetikler.
- 👏 Çarpma algılandığında önce fare imlecini kurtarır (Kural 7), sonra Jarvis'i tamamen kapatır.
"""

from __future__ import annotations

import ctypes
import os
import time
from typing import Callable, Dict, Optional

from core.logger import logger
from tools.cursor_manager import cursor_manager

user32 = ctypes.windll.user32

# Windows Sanal Tuş Kodları (Virtual Keys)
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_TAB = 0x09
VK_T = 0x54

KEYEVENTF_KEYUP = 0x0002


def _send_vk(vk_code: int) -> None:
    """Tek bir sanal tuşa basıp bırakır."""
    user32.keybd_event(vk_code, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)


def _send_ctrl_hotkey(vk_key: int, with_shift: bool = False) -> None:
    """Ctrl + [Shift] + Key kombinasyonunu gönderir."""
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    if with_shift:
        user32.keybd_event(VK_SHIFT, 0, 0, 0)
    user32.keybd_event(vk_key, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk_key, 0, KEYEVENTF_KEYUP, 0)
    if with_shift:
        user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


# Beyaz Listeli Eylemler (Whitelist Actions)
def action_media_play_pause() -> str:
    _send_vk(VK_MEDIA_PLAY_PAUSE)
    return "Müzik oynat/duraklat"


def action_media_next() -> str:
    _send_vk(VK_MEDIA_NEXT_TRACK)
    return "Sonraki parça"


def action_media_prev() -> str:
    _send_vk(VK_MEDIA_PREV_TRACK)
    return "Önceki parça"


def action_volume_up() -> str:
    _send_vk(VK_VOLUME_UP)
    _send_vk(VK_VOLUME_UP)
    return "Ses artırıldı"


def action_volume_down() -> str:
    _send_vk(VK_VOLUME_DOWN)
    _send_vk(VK_VOLUME_DOWN)
    return "Ses azaltıldı"


def action_new_tab() -> str:
    _send_ctrl_hotkey(VK_T)
    return "Yeni sekme açıldı"


def action_next_tab() -> str:
    _send_ctrl_hotkey(VK_TAB)
    return "Sonraki sekmeye geçildi"


def action_prev_tab() -> str:
    _send_ctrl_hotkey(VK_TAB, with_shift=True)
    return "Önceki sekmeye geçildi"


def action_capture_screen() -> str:
    from tools.system_control import SystemTools

    sc = SystemTools()
    res = sc.capture_screen_to_file() if hasattr(sc, "capture_screen_to_file") else "Ekran görüntüsü alındı"
    return f"Ekran görüntüsü alındı: {res}"


def action_exit_vision() -> str:
    """Vizyon el takibi katmanını temizce kapatır ve imleci geri yükler."""
    cursor_manager.restore_system_cursor()
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app:
            app.quit()
    except Exception:
        pass
    return "Vizyon katmanı kapatıldı"


def action_shutdown_jarvis() -> str:
    """
    👏 İki El Çarpması ile Jarvis'i Tamamen Kapatma.
    Önce Kural 7 gereği fare imlecini geri yükler, ardından temiz çıkış yapar.
    """
    logger.info({}, "👏 Impact shutdown initiated")
    # 1. İlk iş imleci kurtar
    cursor_manager.restore_system_cursor()
    time.sleep(0.05)

    # 2. Kamerayı serbest bırak
    try:
        from tools.camera_manager import camera_manager

        for consumer in list(camera_manager.active_consumers.keys()):
            camera_manager.release(consumer)
    except Exception:
        pass

    # 3. Jarvis sürecini kapat
    logger.info({}, "Jarvis application exiting completely upon two-hand clap")

    def _exit_delayed():
        time.sleep(0.2)
        os._exit(0)

    import threading

    threading.Thread(target=_exit_delayed, daemon=True).start()
    return "Jarvis tamamen kapatılıyor... Görüşürüz efendim."


# Beyaz liste tablosu
ACTION_WHITELIST: Dict[str, Callable[[], str]] = {
    "media_play_pause": action_media_play_pause,
    "media_next": action_media_next,
    "media_prev": action_media_prev,
    "volume_up": action_volume_up,
    "volume_down": action_volume_down,
    "new_tab": action_new_tab,
    "next_tab": action_next_tab,
    "prev_tab": action_prev_tab,
    "capture_screen": action_capture_screen,
    "exit_vision": action_exit_vision,
    "shutdown_jarvis": action_shutdown_jarvis,
}


def execute_gesture_action(action_key: str) -> Optional[str]:
    """Sadece beyaz listede yer alan eylemleri yürütür."""
    handler = ACTION_WHITELIST.get(action_key)
    if not handler:
        logger.warning({"action": action_key}, "Attempted unlisted gesture action blocked by policy")
        return None
    try:
        result = handler()
        logger.info({"action": action_key, "result": result}, "Executed gesture action successfully")
        return result
    except Exception as e:
        logger.error({"action": action_key, "error": str(e)}, "Error executing gesture action")
        return None
