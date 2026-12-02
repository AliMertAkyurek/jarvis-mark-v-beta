"""
tools/cursor_manager.py - J.A.R.V.I.S. Windows İmleç ve Fare Yöneticisi (Kural 7 - 4 Katmanlı Güvenlik Sigortası)
Neden:
- Kullanıcı ekranda kendi holografik işaret parmağını gördüğü için Windows standart fare okunu gizler.
- İşaret parmağının ucunu (Nokta 8) doğrudan piksel hassasiyetinde Windows fare tıklama noktası yapar.
- Kural 7 Güvenlik Sigortası: Herhangi bir çökmede, el indiğinde, fiziksel fare oynatıldığında
  veya Jarvis kapandığında Windows imlecinin kaybolmasını %100 önler.
"""

from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import os
import subprocess
import sys
import threading
import time
from typing import Optional, Tuple

from core.logger import logger

user32 = ctypes.windll.user32

# Win32 Sabitleri
SPI_SETCURSORS = 0x0057
OCR_NORMAL = 32512
OCR_IBEAM = 32513
OCR_HAND = 32649

INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class INPUT(ctypes.Structure):
    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]

    _anonymous_ = ("_u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_u", _INPUT_UNION),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


# Süreci DPI farkında yap (Ölçekleme %125 olduğunda fare koordinatlarının sapmasını önler)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


class CursorManager:
    """Windows sistem imleci ve SendInput fare simülasyonu yöneticisi."""

    _instance: Optional["CursorManager"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "CursorManager":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self._is_hidden = False
        self._last_hand_seen_time = 0.0
        self._last_simulated_x = 0
        self._last_simulated_y = 0
        self._last_cursor_pos: Tuple[int, int] = (0, 0)
        self._is_left_down = False
        self._freeze_until = 0.0

        # Fiziksel fare kontrolü önceliği (Kullanıcı masadaki fareyi oynatırsa kontrol fareye geçer)
        self._last_physical_mouse_time = 0.0
        self.MOUSE_PRIORITY_COOLDOWN = 0.45  # Fiziksel fare durduktan 0.45 sn sonra kontrol ele döner

        # Ekran boyutları (DPI farkında)
        self.screen_width = user32.GetSystemMetrics(0)
        self.screen_height = user32.GetSystemMetrics(1)

        # Katman 4: Çıkış anında kesin imleç kurtarma kaydı
        atexit.register(self.restore_system_cursor)

        # Katman 1 & 2: Arka plan bekçi iş parçacığı
        self._stop_monitor = threading.Event()
        self._monitor_thread = threading.Thread(
            target=self._safety_watchdog_loop, name="jarvis-cursor-watchdog", daemon=True
        )
        self._monitor_thread.start()

        # Katman 4b: Bağımsız süreç bekçisi başlat (Jarvis zorla kapatılsa dahi imleci kurtarır)
        self._spawn_orphan_watchdog_process()

    def get_screen_size(self) -> Tuple[int, int]:
        """Monitörün piksel genişlik ve yükseklik boyutlarını döner."""
        return self.screen_width, self.screen_height

    def is_physical_mouse_active(self) -> bool:
        """Kullanıcının masadaki fiziksel fareyi kullanıp kullanmadığını döner."""
        return (time.time() - self._last_physical_mouse_time) < self.MOUSE_PRIORITY_COOLDOWN

    def notify_physical_mouse_moved(self, timestamp: Optional[float] = None) -> None:
        """Fiziksel fare hareketi algılandığında çağrılır; kontrolü fareye verir ve imleci geri getirir."""
        self._last_physical_mouse_time = timestamp or time.time()
        if self._is_hidden:
            self.restore_system_cursor()

    def hide_system_cursor(self) -> None:
        """Windows sistem imlecini saydam 1x1 imleç ile değiştirerek gizler."""
        with self._lock:
            if self._is_hidden:
                return

            try:
                # 1x1 tamamen saydam imleç oluştur
                # AND maskesi 0xFF (opak zemin), XOR maskesi 0x00 -> Saydam/Görünmez
                and_mask = (ctypes.c_byte * 1)(0xFF)
                xor_mask = (ctypes.c_byte * 1)(0x00)

                for ocr_id in (OCR_NORMAL, OCR_IBEAM, OCR_HAND):
                    # Her SetSystemCursor çağrısı handle'ı tükettiği için ayrı oluşturulur
                    h_cur = user32.CreateCursor(None, 0, 0, 1, 1, and_mask, xor_mask)
                    if h_cur:
                        user32.SetSystemCursor(h_cur, ocr_id)

                self._is_hidden = True
                logger.debug({}, "System cursor hidden for hand tracking")
            except Exception as e:
                logger.warning({"error": str(e)}, "Failed to hide system cursor")

    def restore_system_cursor(self) -> None:
        """Windows varsayılan imlecini anında geri yükler (SPI_SETCURSORS)."""
        with self._lock:
            try:
                user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, 0)
                self._is_hidden = False
                logger.debug({}, "System cursor restored to normal")
            except Exception as e:
                logger.error({"error": str(e)}, "Failed to restore system cursor")

    def notify_hand_active(self, target_x: int, target_y: int) -> None:
        """El algılandığında çağrılır; zaman damgasını günceller ve fare kontrolünde değilse imleci gizler."""
        self._last_hand_seen_time = time.time()
        if not self.is_physical_mouse_active() and not self._is_hidden:
            self.hide_system_cursor()

    def _check_physical_mouse_delta(self, now: float) -> bool:
        """
        Gerçek Windows imleç konumunu son bilinen konumla karşılaştırır.
        Eğer simülasyon dışında gerçek fiziksel fare hareketi varsa kontrolü fareye devreder.
        Simüle edilmiş hedef koordinatların (last_simulated) yakınındaki hareketleri simülasyon kabul eder.
        """
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        cur_x, cur_y = pt.x, pt.y

        # Simülasyon teyidi: İmleç Jarvis'in gönderdiği son hedefin hemen yakınındaysa fiziksel fare değildir
        if self._last_simulated_x > 0 or self._last_simulated_y > 0:
            diff_sim_x = abs(cur_x - self._last_simulated_x)
            diff_sim_y = abs(cur_y - self._last_simulated_y)
            if diff_sim_x <= 18 and diff_sim_y <= 18:
                self._last_cursor_pos = (cur_x, cur_y)
                return False

        prev_x, prev_y = self._last_cursor_pos
        self._last_cursor_pos = (cur_x, cur_y)

        if prev_x > 0 or prev_y > 0:
            diff_x = abs(cur_x - prev_x)
            diff_y = abs(cur_y - prev_y)
            threshold = 30 if (now - self._last_hand_seen_time < 0.4) else 15
            if diff_x > threshold or diff_y > threshold:
                self.notify_physical_mouse_moved(now)
                return True
        return False

    def move_to(self, screen_x: int, screen_y: int) -> None:
        """Windows faresini mutlak ekran koordinatlarına (DPI duyarlı) taşır."""
        now = time.time()

        # 1. Fiziksel fare kontrolü önceliği
        if self._check_physical_mouse_delta(now):
            return

        if self.is_physical_mouse_active():
            return

        if not self._is_hidden:
            self.hide_system_cursor()

        if now < self._freeze_until:
            return  # Çimdik başlangıcında imleç kaymasını önleyen dondurma süresi

        clamped_x = max(0, min(self.screen_width - 1, int(screen_x)))
        clamped_y = max(0, min(self.screen_height - 1, int(screen_y)))

        if clamped_x == self._last_simulated_x and clamped_y == self._last_simulated_y:
            return

        self._last_simulated_x = clamped_x
        self._last_simulated_y = clamped_y
        self._last_cursor_pos = (clamped_x, clamped_y)

        # SendInput için 0..65535 normalize koordinatlar
        norm_x = int(clamped_x * 65535 / (self.screen_width - 1))
        norm_y = int(clamped_y * 65535 / (self.screen_height - 1))

        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi.dx = norm_x
        inp.mi.dy = norm_y
        inp.mi.mouseData = 0
        inp.mi.dwFlags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE
        inp.mi.time = 0
        inp.mi.dwExtraInfo = 0

        # Windows imlecini piksel kesinliğinde konuma taşı ve SendInput ile teyit et
        user32.SetCursorPos(clamped_x, clamped_y)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def freeze_cursor(self, duration_sec: float = 0.15) -> None:
        """Çimdik başlangıcında parmak ucu sarsıntısını önlemek için imleci kısa süre dondurur."""
        self._freeze_until = time.time() + duration_sec

    def mouse_down(self, right_click: bool = False) -> None:
        """Fare basma olayını gönderir."""
        if self.is_physical_mouse_active():
            return
        flags = MOUSEEVENTF_RIGHTDOWN if right_click else MOUSEEVENTF_LEFTDOWN
        if not right_click:
            self._is_left_down = True
        self._send_mouse_flag(flags)

    def mouse_up(self, right_click: bool = False) -> None:
        """Fare bırakma olayını gönderir."""
        if self.is_physical_mouse_active():
            self._is_left_down = False
            return
        flags = MOUSEEVENTF_RIGHTUP if right_click else MOUSEEVENTF_LEFTUP
        if not right_click:
            self._is_left_down = False
        self._send_mouse_flag(flags)

    def mouse_click(self, right_click: bool = False) -> None:
        """Hızlı tek tık (down + up)."""
        if self.is_physical_mouse_active():
            return
        self.freeze_cursor(0.15)
        self.mouse_down(right_click)
        time.sleep(0.03)
        self.mouse_up(right_click)

    def scroll_wheel(self, amount: int) -> None:
        """Tekerlek kaydırma (pozitif = yukarı, negatif = aşağı)."""
        if self.is_physical_mouse_active():
            return
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi.dx = 0
        inp.mi.dy = 0
        inp.mi.mouseData = int(amount)
        inp.mi.dwFlags = MOUSEEVENTF_WHEEL
        inp.mi.time = 0
        inp.mi.dwExtraInfo = 0
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _send_mouse_flag(self, flag: int) -> None:
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi.dx = 0
        inp.mi.dy = 0
        inp.mi.mouseData = 0
        inp.mi.dwFlags = flag
        inp.mi.time = 0
        inp.mi.dwExtraInfo = 0
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _safety_watchdog_loop(self) -> None:
        """
        Kural 7 Güvenlik Bekçisi:
        1. 1.5 saniye boyunca el algılanmazsa normal imleci geri getirir.
        2. Kullanıcı masadaki gerçek fareye dokunup oynattığında kontrolü fareye verir ve imleci geri getirir.
        """
        while not self._stop_monitor.is_set():
            time.sleep(0.05)
            now = time.time()

            # Sigorta 2: Fiziksel fareye dokunuldu mu?
            self._check_physical_mouse_delta(now)

            if not self._is_hidden:
                continue

            # Sigorta 1: El kadrajdan çıktıysa (1.5 sn)
            if now - self._last_hand_seen_time > 1.5:
                self.restore_system_cursor()

    def _spawn_orphan_watchdog_process(self) -> None:
        """
        Sigorta 4: Bağımsız minik python süreci ana sürecin PID'sini izler.
        Ana süreç çöker veya Task Manager'dan öldürülürse Windows imlecini geri yükler.
        """
        try:
            pid = os.getpid()
            python_exe = sys.executable
            # 10 satırlık bağımsız bekçi kodu
            cmd = (
                f'import sys, time, ctypes, psutil; '
                f'pid = {pid}; '
                f'u = ctypes.windll.user32; '
                f'while psutil.pid_exists(pid): time.sleep(0.2); '
                f'u.SystemParametersInfoW(0x0057, 0, None, 0); '
                f'sys.exit(0)'
            )
            subprocess.Popen(
                [python_exe, "-c", cmd],
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                close_fds=True,
            )
        except Exception as e:
            logger.debug({"error": str(e)}, "Could not spawn cursor watchdog process")


# Singleton örneği
cursor_manager = CursorManager()
