"""
J.A.R.V.I.S. // Native Masaüstü Pencere Yöneticisi (tools/window_manager.py)
SOLID Prensipleri:
- Single Responsibility: Native masaüstü penceresinin (pywebview / WinForms WebView2)
  yaşam döngüsünü, tek pencere (single-instance) odağını ve pencere kontrol eylemlerini
  (küçültme, tam ekran, tepsiye gizleme, öne getirme) tek merkezden yönetir.
- Open/Closed: Yeni pencere olayları ve durumları eklenebilir.

Neden:
- Harici tarayıcı sekmesi (`msedge --app` veya `webbrowser.open`) açılmasını önler.
- Kullanıcı sistem tepsisine tıkladığında veya Jarvis.exe'yi tekrar çalıştırdığında
  asla ikinci bir pencere ya da sekme açılmamasını, mevcut pencerenin öne gelmesini garanti eder.
"""

import os
import sys
import threading
from typing import Optional, Any
from core.logger import logger

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

_SINGLE_INSTANCE_MUTEX_HANDLE = None


def acquire_single_instance_mutex(mutex_name: str = "Local\\StarkIndustries_Jarvis_MarkVII_SingleInstance") -> bool:
    """
    Windows işletim sistemi düzeyinde tekil süreç kilidi (Win32 Named Mutex) alır.
    Eğer kilit zaten başka bir süreç tarafından alınmışsa (ERROR_ALREADY_EXISTS - 183),
    ikinci bir örneğin başlamasını engellemek için False döner.
    """
    global _SINGLE_INSTANCE_MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        err = kernel32.GetLastError()
        if err == 183:  # ERROR_ALREADY_EXISTS
            logger.warning({"mutex": mutex_name, "error": err}, "Başka bir J.A.R.V.I.S. örneği zaten çalışıyor (Mutex kilitli)")
            return False
        _SINGLE_INSTANCE_MUTEX_HANDLE = handle
        return True
    except Exception as ex:
        logger.warning({"error": str(ex)}, "acquire_single_instance_mutex failed")
        return True


def wait_and_focus_existing_instance(port: int = 8765, max_wait_sec: float = 6.0) -> bool:
    """
    Çalışan veya açılmakta olan J.A.R.V.I.S. örneğine odaklanması için HTTP sinyali gönderir
    ve Win32 ile mevcut pencereyi en öne getirir.
    """
    import time
    import json
    import urllib.request
    end_time = time.time() + max_wait_sec
    url = f"http://127.0.0.1:{port}/api/window_control"
    req_data = json.dumps({"action": "show_and_focus"}).encode("utf-8")
    while time.time() < end_time:
        try:
            req = urllib.request.Request(
                url,
                data=req_data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=1.0) as res:
                if res.status == 200:
                    focus_existing_hud_window()
                    return True
        except Exception:
            pass
        focus_existing_hud_window()
        time.sleep(0.3)
    return focus_existing_hud_window()


def find_hud_hwnd(only_current_process: bool = True) -> Optional[int]:
    """Windows üzerinde açık olan J.A.R.V.I.S. HUD penceresinin tanıtıcısını (HWND) döner."""
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.windll.user32
        cur_pid = os.getpid()
        target_hwnd = None

        def enum_windows_proc(hwnd, lparam):
            nonlocal target_hwnd
            if only_current_process:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value != cur_pid:
                    return True

            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value
                if "J.A.R.V.I.S." in title or "MARK VII HUD" in title or "STARK INDUSTRIES" in title:
                    target_hwnd = hwnd
                    return False
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        cb = WNDENUMPROC(enum_windows_proc)
        user32.EnumWindows(cb, 0)
        return target_hwnd
    except Exception:
        return None


def enable_window_resize(hwnd: Optional[int] = None) -> bool:
    """Çerçevesiz Windows penceresinde üstte beyaz boşluk oluşturmamak için güvenli boyutlandırma referansı döner."""
    return True


def focus_existing_hud_window() -> bool:
    """
    Windows üzerinde açık olan J.A.R.V.I.S. HUD penceresini Win32 API ile bulup
    ekranın en önüne getirir (Tek Pencere İlkesi).
    """
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        target_hwnd = find_hud_hwnd(only_current_process=False)

        if target_hwnd:
            kernel32 = ctypes.windll.kernel32
            cur_tid = kernel32.GetCurrentThreadId()
            fg_hwnd = user32.GetForegroundWindow()
            fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
            if fg_tid and cur_tid != fg_tid:
                user32.AttachThreadInput(cur_tid, fg_tid, True)
            user32.ShowWindow(target_hwnd, 9)  # SW_RESTORE (9)
            user32.SetForegroundWindow(target_hwnd)
            user32.BringWindowToTop(target_hwnd)
            if fg_tid and cur_tid != fg_tid:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
            return True
    except Exception as ex:
        logger.warning({"error": str(ex)}, "Win32 focus_existing_hud_window failed")
    return False


def _get_work_area() -> tuple[int, int, int, int]:
    """Windows görev çubuğu hariç kullanılabilir masaüstü çalışma alanını (left, top, right, bottom) döner."""
    if os.name != "nt":
        return (0, 0, 1920, 1080)
    user32 = ctypes.windll.user32
    rect = wintypes.RECT()
    # SPI_GETWORKAREA = 0x0030
    if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def _run_on_winforms_ui(win: Any, fn) -> bool:
    """pywebview WinForms penceresinde boyut/konum işlemlerini güvenli şekilde ana UI thread'inde çalıştırır."""
    native = getattr(win, "native", None) if win is not None else None
    if native is None:
        return False
    try:
        from System import Action
        act = Action(fn)
        if getattr(native, "InvokeRequired", False):
            native.Invoke(act)
        else:
            fn()
        return True
    except Exception as e:
        logger.warning({"error": str(e)}, "WinForms UI thread invoke failed")
        return False


class WindowManager:
    """J.A.R.V.I.S. Native Masaüstü Penceresini denetleyen tekil (singleton) yönetici."""

    MINI_WIDGET_WIDTH = 410
    MINI_WIDGET_HEIGHT = 124
    MINI_WIDGET_MARGIN = 16

    def __init__(self):
        self._window: Optional[Any] = None
        self._lock = threading.Lock()
        self._is_maximized: bool = False
        self._is_mini_widget: bool = False
        self._was_maximized_before_mini: bool = False
        self._saved_rect: Optional[tuple[int, int, int, int]] = None

    @property
    def is_mini_widget(self) -> bool:
        """Pencerenin mini-widget ark reaktörü modunda olup olmadığını döner."""
        return self._is_mini_widget

    def set_mini_widget_mode(self, enabled: bool) -> bool:
        """
        Özellik #36: Holografik Masaüstü Mini-Widget Modu (Always-on-Top + Sağ Alt Köşe).
        enabled=True: Mevcut pencere konumunu/durumunu saklar, pencereyi küçültüp görev çubuğunun üstünde sağ alt köşeye sabitler.
        enabled=False: Önceki tam HUD pencere boyutuna/konumuna döner ve Always-on-Top kaldırır.
        """
        was_mini = self._is_mini_widget
        self._is_mini_widget = enabled
        with self._lock:
            win = self._window

        native = getattr(win, "native", None) if win is not None else None
        hwnd = None
        if native is not None and hasattr(native, "Handle"):
            try:
                hwnd = int(native.Handle.ToInt32())
            except Exception:
                hwnd = None
        if not hwnd and os.name == "nt":
            hwnd = find_hud_hwnd(only_current_process=True)

        if enabled:
            def _winforms_to_mini():
                import clr
                clr.AddReference("System.Windows.Forms")
                clr.AddReference("System.Drawing")
                import System.Windows.Forms as WinForms
                import System.Drawing as Drawing

                scale = float(getattr(native, "_scale", 1.0) or 1.0)
                if not was_mini:
                    is_fs = bool(getattr(native, "is_fullscreen", False))
                    is_zm = (native.WindowState == WinForms.FormWindowState.Maximized)
                    self._was_maximized_before_mini = is_fs or is_zm
                    if not self._was_maximized_before_mini:
                        b = native.DesktopBounds
                        if b.Width > int((self.MINI_WIDGET_WIDTH + 80) * scale):
                            self._saved_rect = (int(b.X), int(b.Y), int(b.Width), int(b.Height))

                if getattr(native, "is_fullscreen", False):
                    native.toggle_fullscreen()
                if native.WindowState != WinForms.FormWindowState.Normal:
                    native.WindowState = WinForms.FormWindowState.Normal

                wa = WinForms.Screen.FromControl(native).WorkingArea
                mini_w = int(self.MINI_WIDGET_WIDTH * scale)
                mini_h = int(self.MINI_WIDGET_HEIGHT * scale)
                margin = int(self.MINI_WIDGET_MARGIN * scale)
                tx = int(wa.Right) - mini_w - margin
                ty = int(wa.Bottom) - mini_h - margin

                native.MinimumSize = Drawing.Size(int(240 * scale), int(80 * scale))
                native.TopMost = True
                native.SetDesktopBounds(tx, ty, mini_w, mini_h)
                logger.info({"x": tx, "y": ty, "w": mini_w, "h": mini_h}, "Mini widget moved to bottom-right (WinForms)")

            handled = _run_on_winforms_ui(win, _winforms_to_mini)

            if not handled:
                wl, wt, wr, wb = _get_work_area()
                mini_w = self.MINI_WIDGET_WIDTH
                mini_h = self.MINI_WIDGET_HEIGHT
                target_x = max(wl, wr - mini_w - self.MINI_WIDGET_MARGIN)
                target_y = max(wt, wb - mini_h - self.MINI_WIDGET_MARGIN)
                if hwnd and os.name == "nt":
                    try:
                        user32 = ctypes.windll.user32
                        if not was_mini:
                            self._was_maximized_before_mini = self.is_fullscreen_or_maximized(hwnd)
                            if not self._was_maximized_before_mini:
                                cur_rect = wintypes.RECT()
                                if user32.GetWindowRect(hwnd, ctypes.byref(cur_rect)):
                                    cur_w = cur_rect.right - cur_rect.left
                                    cur_h = cur_rect.bottom - cur_rect.top
                                    if cur_w > mini_w + 80 and cur_h > mini_h + 80:
                                        self._saved_rect = (cur_rect.left, cur_rect.top, cur_w, cur_h)
                        if user32.IsZoomed(hwnd):
                            user32.ShowWindow(hwnd, 9)
                        user32.SetWindowPos(
                            ctypes.wintypes.HWND(hwnd),
                            ctypes.wintypes.HWND(-1),
                            int(target_x),
                            int(target_y),
                            int(mini_w),
                            int(mini_h),
                            0x4060,  # SWP_ASYNCWINDOWPOS | SWP_FRAMECHANGED | SWP_SHOWWINDOW
                        )
                    except Exception as e:
                        logger.warning({"error": str(e)}, "Win32 set_mini_widget_mode failed")

            if win is not None:
                try:
                    win.evaluate_js("if (window.setMiniWidgetMode) { window.setMiniWidgetMode(true); }")
                except Exception:
                    pass
            return True
        else:
            def _winforms_to_full():
                import clr
                clr.AddReference("System.Windows.Forms")
                import System.Windows.Forms as WinForms

                scale = float(getattr(native, "_scale", 1.0) or 1.0)
                native.TopMost = False
                if self._was_maximized_before_mini:
                    native.WindowState = WinForms.FormWindowState.Maximized
                    self._is_maximized = True
                else:
                    if self._saved_rect:
                        rx, ry, rw, rh = self._saved_rect
                    else:
                        wa = WinForms.Screen.FromControl(native).WorkingArea
                        rw = min(int(1440 * scale), max(int(1024 * scale), int(wa.Width) - 80))
                        rh = min(int(900 * scale), max(int(680 * scale), int(wa.Height) - 80))
                        rx = int(wa.Left) + max(0, (int(wa.Width) - rw) // 2)
                        ry = int(wa.Top) + max(0, (int(wa.Height) - rh) // 2)
                    native.WindowState = WinForms.FormWindowState.Normal
                    native.SetDesktopBounds(int(rx), int(ry), int(rw), int(rh))
                    self._is_maximized = False
                self._was_maximized_before_mini = False
                logger.info({}, "Mini widget mode restored to full HUD (WinForms)")

            handled = _run_on_winforms_ui(win, _winforms_to_full)

            if not handled and hwnd and os.name == "nt":
                try:
                    user32 = ctypes.windll.user32
                    if self._was_maximized_before_mini:
                        user32.SetWindowPos(ctypes.wintypes.HWND(hwnd), ctypes.wintypes.HWND(-2), 0, 0, 0, 0, 0x4043)
                        user32.ShowWindow(hwnd, 3)
                        self._is_maximized = True
                    else:
                        if self._saved_rect:
                            rx, ry, rw, rh = self._saved_rect
                        else:
                            wl, wt, wr, wb = _get_work_area()
                            rw = min(1440, max(1024, (wr - wl) - 80))
                            rh = min(900, max(680, (wb - wt) - 80))
                            rx = wl + max(0, ((wr - wl) - rw) // 2)
                            ry = wt + max(0, ((wb - wt) - rh) // 2)
                        user32.SetWindowPos(ctypes.wintypes.HWND(hwnd), ctypes.wintypes.HWND(-2), int(rx), int(ry), int(rw), int(rh), 0x4060)
                        self._is_maximized = False
                    self._was_maximized_before_mini = False
                except Exception as e:
                    logger.warning({"error": str(e)}, "Win32 restore mini widget failed")

            if win is not None:
                try:
                    win.evaluate_js("if (window.setMiniWidgetMode) { window.setMiniWidgetMode(false); }")
                except Exception:
                    pass
            return True

    def toggle_mini_widget(self) -> bool:
        """Mini widget modu ile tam ekran HUD modunu sırayla değiştirir."""
        return self.set_mini_widget_mode(not self._is_mini_widget)

    def set_window(self, win: Any) -> None:
        """Oluşturulan pywebview pencere nesnesini kaydeder."""
        with self._lock:
            self._window = win
            logger.info({}, "Native HUD penceresi WindowManager'a bağlandı")

    def get_window(self) -> Optional[Any]:
        """Kayıtlı pencere nesnesini döner."""
        with self._lock:
            return self._window

    def is_window_available(self) -> bool:
        """Pencere referansının mevcut olup olmadığını bildirir."""
        with self._lock:
            return self._window is not None

    def show_and_focus(self) -> bool:
        """
        Pencereyi görünür yapar, simge durumundaysa geri yükler ve ekranın en önüne getirir.
        Hem pywebview API'sini hem de Win32 API'sini birlikte kullanarak odaklanmayı garanti eder.
        """
        success = False
        with self._lock:
            win = self._window

        if win is not None:
            try:
                win.show()
                win.restore()
                try:
                    win.evaluate_js(
                        "if (!window.JarvisHUD || (document.getElementById('actionCardsGrid') && !document.getElementById('actionCardsGrid').children.length)) { location.reload(); }"
                    )
                except Exception:
                    pass
                success = True
            except Exception as e:
                logger.warning({"error": str(e)}, "pywebview show/restore failed")

        # Win32 üzerinden de pencere odağını zorla
        win32_success = focus_existing_hud_window()
        return success or win32_success

    def minimize(self) -> bool:
        """Pencereyi görev çubuğuna simge durumuna küçültür."""
        with self._lock:
            win = self._window
        if win is not None:
            try:
                win.minimize()
                return True
            except Exception as e:
                logger.warning({"error": str(e)}, "pywebview minimize failed")
        return False

    def is_fullscreen_or_maximized(self, hwnd: Optional[int] = None) -> bool:
        """Pencerenin tam ekran veya büyütülmüş durumda olup olmadığını tespit eder."""
        if os.name == "nt":
            target = hwnd or find_hud_hwnd()
            if target:
                try:
                    user32 = ctypes.windll.user32
                    if user32.IsZoomed(target):
                        return True
                    rect = wintypes.RECT()
                    if user32.GetWindowRect(target, ctypes.byref(rect)):
                        screen_w = user32.GetSystemMetrics(0)
                        screen_h = user32.GetSystemMetrics(1)
                        w = rect.right - rect.left
                        h = rect.bottom - rect.top
                        if w >= screen_w - 6 and h >= screen_h - 6:
                            return True
                except Exception:
                    pass
        return getattr(self, "_is_maximized", False)

    def toggle_maximize(self) -> bool:
        """Pencereyi tam ekran / büyütme ve normal boyut (restore) arasında değiştirir."""
        with self._lock:
            win = self._window

        hwnd = find_hud_hwnd() if os.name == "nt" else None
        is_max = self.is_fullscreen_or_maximized(hwnd)

        if is_max:
            # Tam ekrandan veya büyütülmüş halden normal boyuta dön (Restore)
            self._is_maximized = False
            if hwnd:
                try:
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE (9)
                    screen_w = user32.GetSystemMetrics(0)
                    screen_h = user32.GetSystemMetrics(1)
                    target_w = min(1440, max(1024, screen_w - 100))
                    target_h = min(900, max(680, screen_h - 100))
                    x = max(0, (screen_w - target_w) // 2)
                    y = max(0, (screen_h - target_h) // 2)
                    # SWP_NOZORDER (0x0004) | SWP_SHOWWINDOW (0x0040)
                    user32.SetWindowPos(hwnd, 0, x, y, target_w, target_h, 0x0044)
                except Exception as e:
                    logger.warning({"error": str(e)}, "Win32 restore failed")

            if win is not None:
                try:
                    win.restore()
                except Exception:
                    pass
                try:
                    if getattr(win, "fullscreen", False):
                        win.toggle_fullscreen()
                except Exception:
                    pass
            return True
        else:
            # Normal boyuttan tam ekrana geç (Maximize)
            self._is_maximized = True
            if hwnd:
                try:
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE (3)
                except Exception as e:
                    logger.warning({"error": str(e)}, "Win32 maximize failed")

            if win is not None:
                try:
                    win.maximize()
                except Exception:
                    try:
                        win.toggle_fullscreen()
                    except Exception:
                        pass
            return True

    def toggle_fullscreen(self) -> bool:
        """Pencereyi tam ekran / normal boyut arasında değiştirir."""
        return self.toggle_maximize()

    def hide(self) -> bool:
        """Pencereyi gizler (Sistem tepsisine küçültür, 7/24 arka plan çalışır)."""
        with self._lock:
            win = self._window
        if win is not None:
            try:
                win.hide()
                return True
            except Exception as e:
                logger.warning({"error": str(e)}, "pywebview hide failed")
        return False

    def is_destroying(self) -> bool:
        """Tepsiden tam çıkış istenip istenmediğini döner."""
        return bool(getattr(self, "_destroying", False))

    def destroy(self) -> bool:
        """Pencereyi tamamen kapatır."""
        self._destroying = True
        with self._lock:
            win = self._window
            self._window = None
        if win is not None:
            try:
                win.destroy()
                return True
            except Exception as e:
                logger.warning({"error": str(e)}, "pywebview destroy failed")
        return False


def is_fullscreen_game_running() -> bool:
    """Windows'ta tam ekran Direct3D/Vulkan oyun veya tam ekran uygulama aktif mi (1us Win32 API)."""
    if os.name != "nt" or os.environ.get("JARVIS_TEST_MODE") == "1":
        return False
    try:
        state = ctypes.c_int(0)
        hr = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if hr == 0 and state.value in (2, 3):  # QUNS_BUSY (2), QUNS_RUNNING_D3D_FULL_SCREEN (3)
            return True
    except Exception:
        pass
    return False


def is_hud_foreground_or_visible() -> bool:
    """HUD penceresinin görünür/ön planda olup tam ekran oyun tarafından örtülmediğini döner."""
    if os.name != "nt" or os.environ.get("JARVIS_TEST_MODE") == "1":
        return True
    if is_fullscreen_game_running():
        return False
    try:
        hwnd = find_hud_hwnd(only_current_process=True)
        if not hwnd:
            return False
        user32 = ctypes.windll.user32
        return bool(user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd))
    except Exception:
        return True


window_manager = WindowManager()
