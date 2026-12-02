"""
Çift / Çoklu Monitör Yöneticisi (tools/multi_monitor_manager.py)
SOLID Prensipleri:
- Single Responsibility: Windows üzerindeki fiziksel monitörleri listeler ve pencereleri
  ekranlar arasında taşır.
- Open/Closed: Yeni pencere konumlandırma algoritmaları eklenebilir.

Neden:
- Kullanıcının "monitörleri listele", "kaç ekran var", "pencereyi ikinci ekrana taşı"
  komutlarını sıfır gecikmeyle (Win32 API) yerine getirir.
"""

import ctypes
from ctypes import wintypes
from typing import List, Dict, Any, Optional
from core.logger import logger

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class MultiMonitorManager:
    """Çoklu ekranları yöneten ve pencereleri monitörler arasında aktaran sınıf."""

    def __init__(self):
        pass

    def get_connected_monitors(self) -> List[Dict[str, Any]]:
        """Sisteme bağlı tüm fiziksel monitörleri ve çözünürlüklerini döner."""
        monitors: List[Dict[str, Any]] = []

        def _monitor_enum_proc(h_monitor, hdc_monitor, lprc_monitor, l_param):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(h_monitor, ctypes.byref(info)):
                is_primary = bool(info.dwFlags & 1)
                width = info.rcMonitor.right - info.rcMonitor.left
                height = info.rcMonitor.bottom - info.rcMonitor.top
                work_width = info.rcWork.right - info.rcWork.left
                work_height = info.rcWork.bottom - info.rcWork.top
                device_name = str(info.szDevice).strip()

                monitors.append({
                    "index": len(monitors) + 1,
                    "device": device_name,
                    "is_primary": is_primary,
                    "x": info.rcMonitor.left,
                    "y": info.rcMonitor.top,
                    "width": width,
                    "height": height,
                    "work_x": info.rcWork.left,
                    "work_y": info.rcWork.top,
                    "work_width": work_width,
                    "work_height": work_height,
                })
            return 1

        enum_proc_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.c_void_p,
            wintypes.LPARAM,
        )
        user32.EnumDisplayMonitors(0, 0, enum_proc_type(_monitor_enum_proc), 0)

        # Birincil ekranı ilk sıraya al
        monitors.sort(key=lambda m: (not m["is_primary"], m["index"]))
        for idx, m in enumerate(monitors, 1):
            m["index"] = idx

        return monitors

    def list_monitors(self) -> Dict[str, Any]:
        """Monitör listesini detaylı ve seslendirilebilir biçimde döner."""
        mons = self.get_connected_monitors()
        count = len(mons)

        if count == 0:
            return {
                "success": False,
                "count": 0,
                "monitors": [],
                "message": "Bağlı aktif monitör tespit edilemedi efendim.",
            }

        lines = [f"Efendim, sisteminizde toplam {count} adet ekran tespit edildi:"]
        for m in mons:
            pri = " (Ana Ekran)" if m["is_primary"] else ""
            lines.append(f"• Monitör {m['index']}{pri}: {m['width']}x{m['height']} piksel (Konum: X={m['x']}, Y={m['y']})")

        return {
            "success": True,
            "count": count,
            "monitors": mons,
            "message": "\n".join(lines),
        }

    def move_window_to_monitor(
        self,
        target_monitor_index: int = 2,
        window_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Aktif pencereyi veya belirtilen pencereyi hedef monitörün çalışma alanına taşır."""
        mons = self.get_connected_monitors()
        if not mons:
            return {"success": False, "message": "Ekran bilgisi alınamadı efendim."}

        if target_monitor_index < 1 or target_monitor_index > len(mons):
            return {
                "success": False,
                "message": (
                    f"Efendim, hedef monitör #{target_monitor_index} bulunamadı. "
                    f"Şu anda sisteminizde {len(mons)} adet ekran bağlı."
                ),
            }

        target_mon = mons[target_monitor_index - 1]

        # Taşınacak pencere handle'ını bul
        hwnd = 0
        if window_title:
            hwnd = user32.FindWindowW(None, window_title)

        if not hwnd:
            hwnd = user32.GetForegroundWindow()

        if not hwnd:
            return {"success": False, "message": "Taşınacak aktif bir pencere bulunamadı efendim."}

        # Pencere başlığını al
        length = user32.GetWindowTextLengthW(hwnd)
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        active_title = buff.value or "Aktif Pencere"

        # Mevcut pencere boyutunu al
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        cur_w = rect.right - rect.left
        cur_h = rect.bottom - rect.top

        # Hedef monitörün çalışma alanına sığdır
        new_w = min(cur_w, target_mon["work_width"])
        new_h = min(cur_h, target_mon["work_height"])
        new_x = target_mon["work_x"] + (target_mon["work_width"] - new_w) // 2
        new_y = target_mon["work_y"] + (target_mon["work_height"] - new_h) // 2

        # SWP_NOZORDER (0x0004) | SWP_SHOWWINDOW (0x0040)
        flags = 0x0004 | 0x0040
        res = user32.SetWindowPos(hwnd, 0, new_x, new_y, new_w, new_h, flags)

        if res:
            logger.info(
                {"title": active_title, "monitor": target_monitor_index, "x": new_x, "y": new_y},
                "Window moved to monitor",
            )
            return {
                "success": True,
                "window": active_title,
                "target_monitor": target_monitor_index,
                "message": f"'{active_title}' penceresi başarıyla Monitör {target_monitor_index}'e taşındı efendim.",
            }
        else:
            return {
                "success": False,
                "message": f"'{active_title}' penceresi taşınırken bir Windows hatası oluştu.",
            }


multi_monitor_manager = MultiMonitorManager()
