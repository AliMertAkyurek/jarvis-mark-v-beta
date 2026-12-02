"""
Jarvis Canlı Donanım Telemetri İzleyicisi (tools/hardware_monitor.py)
Neden ayrı bir modül: Arka planda çalışan hafif bir iş parçacığı (daemon thread) ile
gerçek zamanlı CPU (%), RAM (%, Kullanılan/Toplam GB) ve GPU (%, Sıcaklık °C, VRAM)
verilerini 2 saniyede bir ölçüp önbelleğe alır. Böylece /api/status uç noktası
0ms gecikmeyle anlık donanım verisi döndürür.
"""

import ctypes
import subprocess
import threading
import time
from typing import Dict, Any


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_ulong),
        ("dwHighDateTime", ctypes.c_ulong),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


CREATE_NO_WINDOW = 0x08000000


class HardwareMonitor:
    """
    Windows Win32 Kernel API (GetSystemTimes & GlobalMemoryStatusEx) ve nvidia-smi
    kullanarak canlı CPU, RAM ve GPU yükünü ölçer.
    """

    def __init__(self, update_interval: float = 3.0, gpu_interval: float = 6.0):
        self.update_interval = update_interval
        self.gpu_interval = gpu_interval
        self._lock = threading.Lock()
        self._prev_idle = 0
        self._prev_total = 0
        self._last_hud_ping = time.time()
        self._last_gpu_ts = 0.0

        self._snapshot: Dict[str, Any] = {
            "cpu_percent": 12.0,
            "ram_percent": 40.0,
            "ram_used_gb": 9.6,
            "ram_total_gb": 24.0,
            "gpu_percent": 0.0,
            "gpu_temp_c": 45,
            "gpu_vram_used_mb": 0,
            "gpu_vram_total_mb": 4096,
        }

        # İlk ölçümü hemen al ve arka plan izleyicisini başlat
        self._read_cpu_percent()
        self._update_once()

        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def mark_hud_active(self) -> None:
        """HUD ön plandayken canlı GPU telemetrisinin aktif olduğunu bildirir."""
        self._last_hud_ping = time.time()

    def _should_poll_gpu(self, now: float) -> bool:
        """Tam ekran oyunda veya HUD arka plandayken nvidia-smi süreç açılışını tamamen durdurur."""
        if (now - self._last_hud_ping) > 8.0:
            return False
        if (now - self._last_gpu_ts) < self.gpu_interval:
            return False
        try:
            from tools.window_manager import is_fullscreen_game_running
            if is_fullscreen_game_running():
                return False
        except Exception:
            pass
        return True

    @staticmethod
    def _filetime_to_int(ft: FILETIME) -> int:
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    def _read_cpu_percent(self) -> float:
        """
        Win32 GetSystemTimes API'si ile iki ölçüm arasındaki gerçek CPU kullanım yüzdesini hesaplar.
        Neden: PowerShell veya WMI çağrısı gibi işlemciyi yoran yöntemler yerine doğrudan
        çekirdek sayaçlarını 1 mikrosaniyede okumak için.
        """
        idle_ft = FILETIME()
        kernel_ft = FILETIME()
        user_ft = FILETIME()

        ok = ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle_ft),
            ctypes.byref(kernel_ft),
            ctypes.byref(user_ft),
        )
        if not ok:
            return self._snapshot.get("cpu_percent", 10.0)

        idle = self._filetime_to_int(idle_ft)
        kernel = self._filetime_to_int(kernel_ft)
        user = self._filetime_to_int(user_ft)
        total = kernel + user

        diff_idle = idle - self._prev_idle
        diff_total = total - self._prev_total

        self._prev_idle = idle
        self._prev_total = total

        if diff_total <= 0:
            return self._snapshot.get("cpu_percent", 10.0)

        usage = (1.0 - (diff_idle / diff_total)) * 100.0
        return round(max(0.0, min(100.0, usage)), 1)

    @staticmethod
    def _read_ram_stats() -> Dict[str, float]:
        """Win32 GlobalMemoryStatusEx ile anlık RAM kullanımını ölçer."""
        gb = 1024 ** 3
        try:
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total_gb = round(stat.ullTotalPhys / gb, 1)
            used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / gb, 1)
            pct = round(((stat.ullTotalPhys - stat.ullAvailPhys) / stat.ullTotalPhys) * 100.0, 1)
            return {
                "ram_percent": pct,
                "ram_used_gb": used_gb,
                "ram_total_gb": total_gb,
            }
        except Exception:
            return {"ram_percent": 40.0, "ram_used_gb": 9.6, "ram_total_gb": 24.0}

    @staticmethod
    def _read_gpu_stats() -> Dict[str, Any]:
        """
        NVIDIA GPU kullanım yüzdesi, VRAM ve sıcaklığını nvidia-smi üzerinden sessizce okur.
        """
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode == 0 and res.stdout.strip():
                first_line = res.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 4:
                    return {
                        "gpu_percent": float(parts[0]),
                        "gpu_vram_used_mb": int(float(parts[1])),
                        "gpu_vram_total_mb": int(float(parts[2])),
                        "gpu_temp_c": int(float(parts[3])),
                    }
        except Exception:
            pass
        return {
            "gpu_percent": 0.0,
            "gpu_vram_used_mb": 0,
            "gpu_vram_total_mb": 4096,
            "gpu_temp_c": 45,
        }

    def _update_once(self) -> None:
        now = time.time()
        cpu_pct = self._read_cpu_percent()
        ram_data = self._read_ram_stats()
        gpu_data = None
        if self._should_poll_gpu(now):
            self._last_gpu_ts = now
            gpu_data = self._read_gpu_stats()

        with self._lock:
            self._snapshot.update({
                "cpu_percent": cpu_pct,
                **ram_data,
            })
            if gpu_data is not None:
                self._snapshot.update(gpu_data)

    def _loop(self) -> None:
        while True:
            time.sleep(self.update_interval)
            try:
                self._update_once()
            except Exception:
                pass

    def get_snapshot(self) -> Dict[str, Any]:
        """Önbellekteki en güncel CPU, RAM ve GPU telemetri verilerini 0ms'de döner."""
        with self._lock:
            return dict(self._snapshot)


hardware_monitor = HardwareMonitor(update_interval=3.0, gpu_interval=6.0)
