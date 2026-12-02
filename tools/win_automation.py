"""
Windows Masaüstü Uygulama & UI Otomasyon Yardımcısı (tools/win_automation.py)

SOLID Prensipleri:
- Single Responsibility: Win32 pencere odaklama, SendInput klavye/fare kontrolü,
  UTF-16LE pano yapıştırma ve UIAutomation öğe bulma işlemlerini tek merkezde sağlar.
- DRY: Spotify, WhatsApp Masaüstü ve GUI Ajanı ortak Win32 yardımcılarını paylaşır.
"""

from __future__ import annotations

import os
import subprocess
import time
from typing import Iterable, Optional, Sequence, Tuple

from core.logger import logger

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004

    VK_RETURN = 0x0D
    VK_ESCAPE = 0x1B
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_DOWN = 0x28
    VK_TAB = 0x09

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    # 64-bit Windows GlobalAlloc/GlobalLock/GlobalUnlock kesin dönüş tipleri
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE


def _get_process_name(pid: int) -> str:
    """PID üzerinden süreç yürütülebilir dosya adını döner."""
    if os.name != "nt" or not pid:
        return ""
    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h_proc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(h_proc)
    return ""


def get_window_rect(hwnd: int) -> Optional[Tuple[int, int, int, int]]:
    """Verilen HWND'nin ekran koordinatlarını (left, top, right, bottom) döner."""
    if os.name != "nt" or not hwnd:
        return None
    rect = wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return None


def find_window_by_process(
    proc_substrings: Sequence[str],
    title_substrings: Sequence[str] = (),
    exclude_titles: Sequence[str] = ("J.A.R.V.I.S.", "Visual Studio Code"),
) -> Optional[int]:
    """Belirtilen süreç adına veya pencere başlığına sahip en üst görünür pencereyi bulur."""
    if os.name != "nt":
        return None

    proc_lows = [p.lower() for p in proc_substrings if p]
    title_lows = [t.lower() for t in title_substrings if t]
    excl_lows = [e.lower() for e in exclude_titles if e]
    matched_hwnd: Optional[int] = None

    def _enum_cb(hwnd, _lparam):
        nonlocal matched_hwnd
        if not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value or ""
        t_low = title.lower()

        if any(ex in t_low for ex in excl_lows):
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = _get_process_name(pid.value)

        proc_hit = any(p in proc_name for p in proc_lows) if proc_lows else False
        title_hit = any(t in t_low for t in title_lows) if title_lows else False
        if not (proc_hit or title_hit):
            return True

        rect = get_window_rect(hwnd)
        if rect and (rect[2] - rect[0] >= 200) and (rect[3] - rect[1] >= 150):
            matched_hwnd = hwnd
            return False
        return True

    enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(enum_proc_type(_enum_cb), 0)
    return matched_hwnd


def bring_window_to_front(hwnd: int) -> bool:
    """Verilen pencereyi simge durumundan çıkarır ve güvenle öne odaklar."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            user32.ShowWindow(hwnd, 5)  # SW_SHOW

        fg_hwnd = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)
        cur_tid = kernel32.GetCurrentThreadId()

        attached_fg = False
        attached_target = False
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid:
            attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))

        try:
            # Windows odak kilidini aşmak için ALT tuşunu anlık dokundur
            send_vk(VK_MENU, delay=0.02)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception as e:
        logger.debug({"error": str(e)}, "bring_window_to_front error")
        return False


def focus_window_by_process(
    proc_substrings: Sequence[str],
    title_substrings: Sequence[str] = (),
    timeout: float = 5.0,
) -> Optional[int]:
    """Hedef uygulamanın penceresi açılana dek bekler ve ön plana odaklar."""
    if os.name != "nt":
        return None
    deadline = time.time() + max(0.5, timeout)
    while time.time() < deadline:
        hwnd = find_window_by_process(proc_substrings, title_substrings)
        if hwnd:
            bring_window_to_front(hwnd)
            return hwnd
        time.sleep(0.25)
    return None


def send_vk(vk_code: int, delay: float = 0.04) -> None:
    """Win32 SendInput ile tek bir sanal tuşa basıp bırakır."""
    if os.name != "nt":
        return
    extra = ctypes.c_ulong(0)
    down = _INPUT(type=INPUT_KEYBOARD)
    down.union.ki = _KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=0, time=0, dwExtraInfo=ctypes.pointer(extra))
    up = _INPUT(type=INPUT_KEYBOARD)
    up.union.ki = _KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=ctypes.pointer(extra))
    arr = (_INPUT * 2)(down, up)
    user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(_INPUT))
    if delay > 0:
        time.sleep(delay)


def send_hotkey(*vk_codes: int, hold_delay: float = 0.04) -> None:
    """Ctrl+F, Ctrl+V gibi tuş kombinasyonlarını SendInput ile gönderir."""
    if os.name != "nt" or not vk_codes:
        return
    extra = ctypes.c_ulong(0)
    downs = []
    ups = []
    for vk in vk_codes:
        d = _INPUT(type=INPUT_KEYBOARD)
        d.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=ctypes.pointer(extra))
        downs.append(d)
    for vk in reversed(vk_codes):
        u = _INPUT(type=INPUT_KEYBOARD)
        u.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=ctypes.pointer(extra))
        ups.append(u)

    down_arr = (_INPUT * len(downs))(*downs)
    user32.SendInput(len(downs), ctypes.byref(down_arr), ctypes.sizeof(_INPUT))
    time.sleep(hold_delay)
    up_arr = (_INPUT * len(ups))(*ups)
    user32.SendInput(len(ups), ctypes.byref(up_arr), ctypes.sizeof(_INPUT))
    time.sleep(0.04)


def copy_to_clipboard_unicode(text: str) -> bool:
    """Türkçe dahil tüm Unicode metinleri harici kütüphanesiz Win32 panoya kopyalar."""
    if os.name != "nt":
        return False
    encoded = (text or "").encode("utf-16-le") + b"\x00\x00"
    for _ in range(4):
        if not user32.OpenClipboard(None):
            time.sleep(0.05)
            continue
        try:
            user32.EmptyClipboard()
            h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
            if not h_mem:
                return False
            ptr = kernel32.GlobalLock(h_mem)
            if not ptr:
                return False
            try:
                ctypes.memmove(ptr, encoded, len(encoded))
            finally:
                kernel32.GlobalUnlock(h_mem)
            if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                return False
            return True
        except Exception as e:
            logger.debug({"error": str(e)}, "Clipboard copy error")
            return False
        finally:
            user32.CloseClipboard()
    return False


def paste_text(text: str, delay_after: float = 0.12) -> bool:
    """Metni panoya kopyalar ve Ctrl+V ile aktif giriş kutusuna yapıştırır."""
    if not text:
        return False
    if copy_to_clipboard_unicode(text):
        time.sleep(0.05)
        send_hotkey(VK_CONTROL, ord("V"))
        if delay_after > 0:
            time.sleep(delay_after)
        return True
    return False


def hover_at(x: int, y: int, delay_after: float = 0.22) -> None:
    """Fare imlecini hedef koordinata taşır ve Chromium/Electron UI hover durumunu tetikler."""
    if os.name != "nt":
        return
    user32.SetCursorPos(int(x), int(y))
    extra = ctypes.c_ulong(0)
    mv = _INPUT(type=INPUT_MOUSE)
    mv.union.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_MOVE, time=0, dwExtraInfo=ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(mv), ctypes.sizeof(_INPUT))
    if delay_after > 0:
        time.sleep(delay_after)


def click_at(x: int, y: int, double_click: bool = False) -> None:
    """Belirtilen ekran piksel koordinatına sol tıklar (isteğe bağlı çift tıklar)."""
    if os.name != "nt":
        return
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    if double_click:
        time.sleep(0.08)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def find_uia_elements(
    hwnd: int,
    control_types: Iterable[str],
    name_substrings: Iterable[str],
    exclude_substrings: Iterable[str] = (),
    bounds: Optional[Tuple[int, int, int, int]] = None,
    limit: int = 8,
    timeout: float = 4.5,
) -> list[Tuple[int, int, int, int, str, str]]:
    """
    Hedef pencerede eşleşen UIA öğelerini hariç tutma filtresiyle birlikte
    [(L, T, R, B, ControlType, Name), ...] listesi olarak döner.
    """
    if os.name != "nt" or not hwnd:
        return []

    types_str = "|".join(t.strip() for t in control_types if t.strip())
    names_str = "|".join(n.strip().lower() for n in name_substrings if n.strip())
    excl_str = "|".join(e.strip().lower() for e in exclude_substrings if e.strip())
    bx = bounds or (0, 0, 99999, 99999)

    ps_code = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$hwndVal = [Int64]$env:J_HWND
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
if (-not $root) { exit 0 }
$types = @($env:J_TYPES -split '\|' | Where-Object { $_ -ne '' })
$names = @($env:J_NAMES -split '\|' | Where-Object { $_ -ne '' })
$excls = @($env:J_EXCL -split '\|' | Where-Object { $_ -ne '' })
$minX = [double]$env:J_MINX; $minY = [double]$env:J_MINY; $maxX = [double]$env:J_MAXX; $maxY = [double]$env:J_MAXY
$maxHits = [int]$env:J_LIMIT
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$hits = 0
for ($i = 0; $i -lt $all.Count; $i++) {
    $el = $all.Item($i)
    if (-not $el) { continue }
    $ct = $el.Current.ControlType.ProgrammaticName -replace '^ControlType\.', ''
    if ($types.Count -gt 0 -and ($types -notcontains $ct)) { continue }
    $nm = ([string]$el.Current.Name).Trim()
    if (-not $nm) { continue }
    $nmLow = $nm.ToLowerInvariant()
    $excluded = $false
    foreach ($ex in $excls) {
        if ($nmLow.Contains($ex)) { $excluded = $true; break }
    }
    if ($excluded) { continue }
    $matched = ($names.Count -eq 0)
    foreach ($p in $names) {
        if ($nmLow.Contains($p)) { $matched = $true; break }
    }
    if (-not $matched) { continue }
    $rc = $el.Current.BoundingRectangle
    if ($rc.IsEmpty -or $rc.Width -le 2 -or $rc.Height -le 2) { continue }
    $cx = $rc.Left + ($rc.Width / 2.0)
    $cy = $rc.Top + ($rc.Height / 2.0)
    if ($cx -lt $minX -or $cx -gt $maxX -or $cy -lt $minY -or $cy -gt $maxY) { continue }
    $cleanName = $nm -replace '[\r\n\|]', ' '
    Write-Output ("HIT|{0}|{1}|{2}|{3}|{4}|{5}" -f [int]$rc.Left, [int]$rc.Top, [int]$rc.Right, [int]$rc.Bottom, $ct, $cleanName)
    $hits++
    if ($hits -ge $maxHits) { break }
}
"""
    env = os.environ.copy()
    env["J_HWND"] = str(int(hwnd))
    env["J_TYPES"] = types_str
    env["J_NAMES"] = names_str
    env["J_EXCL"] = excl_str
    env["J_MINX"] = str(bx[0])
    env["J_MINY"] = str(bx[1])
    env["J_MAXX"] = str(bx[2])
    env["J_MAXY"] = str(bx[3])
    env["J_LIMIT"] = str(max(1, int(limit)))

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    results: list[Tuple[int, int, int, int, str, str]] = []
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_code],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creation_flags,
        )
        for line in (res.stdout or "").splitlines():
            if line.startswith("HIT|"):
                parts = line.split("|", 6)
                if len(parts) == 7:
                    results.append((int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]), parts[5], parts[6]))
    except Exception as e:
        logger.debug({"error": str(e)}, "UIA multi-search error")
    return results


def find_and_invoke_uia_element(
    hwnd: int,
    control_types: Iterable[str],
    name_substrings: Iterable[str],
    bounds: Optional[Tuple[int, int, int, int]] = None,
    invoke: bool = True,
    timeout: float = 4.5,
) -> Optional[Tuple[int, int, int, int, str]]:
    """
    Windows .NET UIAutomationClient kullanarak hedef pencere içinde eşleşen ilk UIA öğesini bulur,
    isteğe bağlı Invoke eder ve sınırlayıcı dikdörtgenini (L, T, R, B, Name) döner.
    Enjeksiyonu önlemek için tüm parametreler ortam değişkenleri üzerinden geçirilir.
    """
    if os.name != "nt" or not hwnd:
        return None

    types_str = "|".join(t.strip() for t in control_types if t.strip())
    names_str = "|".join(n.strip().lower() for n in name_substrings if n.strip())
    bx = bounds or (0, 0, 99999, 99999)

    ps_code = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$hwndVal = [Int64]$env:J_HWND
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
if (-not $root) { exit 0 }
$types = @($env:J_TYPES -split '\|' | Where-Object { $_ -ne '' })
$names = @($env:J_NAMES -split '\|' | Where-Object { $_ -ne '' })
$minX = [double]$env:J_MINX; $minY = [double]$env:J_MINY; $maxX = [double]$env:J_MAXX; $maxY = [double]$env:J_MAXY
$doInvoke = ($env:J_INVOKE -eq '1')
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
for ($i = 0; $i -lt $all.Count; $i++) {
    $el = $all.Item($i)
    if (-not $el) { continue }
    $ct = $el.Current.ControlType.ProgrammaticName -replace '^ControlType\.', ''
    if ($types.Count -gt 0 -and ($types -notcontains $ct)) { continue }
    $nm = ([string]$el.Current.Name).Trim()
    if (-not $nm) { continue }
    $nmLow = $nm.ToLowerInvariant()
    $matched = $false
    foreach ($p in $names) {
        if ($nmLow.Contains($p)) { $matched = $true; break }
    }
    if (-not $matched) { continue }
    $rc = $el.Current.BoundingRectangle
    if ($rc.IsEmpty -or $rc.Width -le 2 -or $rc.Height -le 2) { continue }
    $cx = $rc.Left + ($rc.Width / 2.0)
    $cy = $rc.Top + ($rc.Height / 2.0)
    if ($cx -lt $minX -or $cx -gt $maxX -or $cy -lt $minY -or $cy -gt $maxY) { continue }
    if ($doInvoke) {
        try {
            $pat = $null
            if ($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
                $pat.Invoke()
            } elseif ($el.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pat)) {
                $pat.Select()
            }
        } catch {}
    }
    $cleanName = $nm -replace '[\r\n\|]', ' '
    Write-Output ("FOUND|{0}|{1}|{2}|{3}|{4}" -f [int]$rc.Left, [int]$rc.Top, [int]$rc.Right, [int]$rc.Bottom, $cleanName)
    break
}
"""
    env = os.environ.copy()
    env["J_HWND"] = str(int(hwnd))
    env["J_TYPES"] = types_str
    env["J_NAMES"] = names_str
    env["J_MINX"] = str(bx[0])
    env["J_MINY"] = str(bx[1])
    env["J_MAXX"] = str(bx[2])
    env["J_MAXY"] = str(bx[3])
    env["J_INVOKE"] = "1" if invoke else "0"

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_code],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creation_flags,
        )
        for line in (res.stdout or "").splitlines():
            if line.startswith("FOUND|"):
                parts = line.split("|", 5)
                if len(parts) == 6:
                    return (int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]), parts[5])
    except Exception as e:
        logger.debug({"error": str(e)}, "UIA search error")
    return None
