"""
Özellik #8: Sıfır FPS Etkili Ekran Süresi & Odak Analitiği (tools/screen_time_tracker.py)
SOLID Prensipleri:
- Single Responsibility: Ön plandaki Windows penceresini 5 sn aralıkla son derece hafif
  Win32 API çağrılarıyla izler; günlük uygulama süreleri ile odak oranını hesaplar.
- Performance: Oyun modunda GPU veya VRAM'e dokunmaz, PID->isim eşlemesini önbellekler
  ve diske yalnızca 30 saniyede bir yazar.
"""

from __future__ import annotations

import datetime
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from core.logger import logger
from tools.json_store import get_data_file_path

_IDE_KEYWORDS = ("code", "pycharm", "devenv", "idea", "webstorm", "cursor", "terminal", "powershell", "cmd", "wt.exe", "windowsterminal")
_MEDIA_KEYWORDS = ("spotify", "vlc", "netflix", "youtube", "twitch", "mpc-hc", "potplayer")
_BROWSER_KEYWORDS = ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi")
_COMM_KEYWORDS = ("whatsapp", "telegram", "discord", "slack", "teams", "zoom", "outlook")
_GAME_KEYWORDS = ("valorant", "cs2", "csgo", "league", "dota", "fortnite", "gta", "minecraft", "elden", "cyberpunk", "apex", "overwatch", "steam")


class ScreenTimeTracker:
    """Bilgisayar kullanım sürelerini kategori ve uygulama bazında 0 FPS etkisiyle izler."""

    def __init__(self, sample_interval_sec: float = 5.0) -> None:
        self._lock = threading.Lock()
        self._interval = max(2.0, float(sample_interval_sec))
        self._pid_name_cache: Dict[int, str] = {}
        self._running: bool = False
        self._thread: Optional[threading.Thread] = None
        self._dirty: bool = False
        self._last_flush_ts: float = 0.0
        self._data_cache: Optional[Dict[str, Any]] = None

    def _load_data(self) -> Dict[str, Any]:
        if self._data_cache is not None and os.environ.get("JARVIS_TEST_MODE") != "1":
            return self._data_cache
        path = get_data_file_path("screen_time.json")
        if not path.exists():
            data: Dict[str, Any] = {}
        else:
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                data = loaded if isinstance(loaded, dict) else {}
            except Exception:
                data = {}
        if os.environ.get("JARVIS_TEST_MODE") != "1":
            self._data_cache = data
        return data

    def _save_data(self, data: Dict[str, Any]) -> None:
        path = get_data_file_path("screen_time.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Son 14 günün kayıtlarını tut
        if len(data) > 14:
            keys_sorted = sorted(data.keys())
            for old_k in keys_sorted[:-14]:
                data.pop(old_k, None)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def categorize_activity(app_name: str, window_title: str = "", is_game: bool = False) -> str:
        """Uygulama adı ve pencere başlığına göre aktiviteyi kategorize eder."""
        app_low = (app_name or "").lower().strip()
        title_low = (window_title or "").lower().strip()

        if is_game or any(k in app_low or k in title_low for k in _GAME_KEYWORDS):
            return "Oyun"
        if any(k in app_low for k in _IDE_KEYWORDS) or any(k in title_low for k in ("visual studio code", ".py -", "pycharm")):
            return "Kodlama / IDE"
        if any(k in app_low for k in _MEDIA_KEYWORDS) or any(k in title_low for k in ("youtube", "netflix", "spotify", "twitch")):
            return "Medya / Video"
        if any(k in app_low for k in _COMM_KEYWORDS):
            return "İletişim"
        if any(k in app_low for k in _BROWSER_KEYWORDS):
            return "Tarayıcı"
        return "Diğer"

    def _get_foreground_process_info(self) -> Optional[tuple[str, str, bool]]:
        """Win32 API + PID önbelleği ile sıfır GPU maliyetiyle aktif pencereyi okur."""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None

            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            title = buf.value or ""

            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pid_int = int(pid.value)
            app_name = self._pid_name_cache.get(pid_int, "")
            if not app_name and pid_int > 4:
                try:
                    import psutil
                    app_name = psutil.Process(pid_int).name()
                    if len(self._pid_name_cache) > 256:
                        self._pid_name_cache.clear()
                    self._pid_name_cache[pid_int] = app_name
                except Exception:
                    app_name = "unknown"

            is_game = False
            try:
                from tools.window_manager import is_fullscreen_game_running
                is_game = is_fullscreen_game_running()
            except Exception:
                is_game = False
            return app_name or "Sistem", title, is_game
        except Exception:
            return None

    def record_sample(
        self,
        app_name: str,
        window_title: str = "",
        elapsed_sec: float = 5.0,
        is_game: bool = False,
        date_iso: Optional[str] = None,
    ) -> None:
        """Aktif uygulama süresini günlük ekran süresi deposuna işler."""
        day_key = date_iso or datetime.date.today().isoformat()
        clean_app = (app_name or "Sistem").strip() or "Sistem"
        cat = self.categorize_activity(clean_app, window_title, is_game=is_game)
        sec_val = max(0.0, float(elapsed_sec))

        with self._lock:
            data = self._load_data()
            day_rec = data.setdefault(day_key, {"total_sec": 0.0, "apps": {}, "categories": {}})
            day_rec["total_sec"] = round(float(day_rec.get("total_sec", 0.0)) + sec_val, 1)
            apps = day_rec.setdefault("apps", {})
            apps[clean_app] = round(float(apps.get(clean_app, 0.0)) + sec_val, 1)
            cats = day_rec.setdefault("categories", {})
            cats[cat] = round(float(cats.get(cat, 0.0)) + sec_val, 1)

            now = time.time()
            # Test modunda anında kaydet; canlı modda disk I/O yükünü düşürmek için 30sn'de bir yaz
            if os.environ.get("JARVIS_TEST_MODE") == "1" or (now - self._last_flush_ts) >= 30.0:
                self._save_data(data)
                self._dirty = False
                self._last_flush_ts = now
            else:
                self._dirty = True

    def flush(self) -> None:
        """Bekleyen ekran süresi verilerini diske yazar."""
        with self._lock:
            if self._dirty and self._data_cache is not None:
                self._save_data(self._data_cache)
                self._dirty = False
                self._last_flush_ts = time.time()

    def start_background_tracking(self) -> None:
        """Arka planda hafif ekran süresi izleyicisini başlatır."""
        if self._running or os.environ.get("JARVIS_TEST_MODE") == "1":
            return
        self._running = True

        def _loop() -> None:
            while self._running:
                try:
                    info = self._get_foreground_process_info()
                    if info:
                        app_name, title, is_game = info
                        self.record_sample(app_name, title, elapsed_sec=self._interval, is_game=is_game)
                except Exception as e:
                    logger.debug({"error": str(e)}, "ScreenTimeTracker tick error")
                time.sleep(self._interval)

        self._thread = threading.Thread(
            target=_loop, daemon=True, name="ScreenTimeTrackerThread"
        )
        self._thread.start()
        logger.info({"interval_sec": self._interval}, "ScreenTimeTracker background thread started")

    def get_daily_summary(self, date_iso: Optional[str] = None) -> Dict[str, Any]:
        """Günün toplam ekran süresini, odak oranını ve en çok kullanılan uygulamaları döner."""
        day_key = date_iso or datetime.date.today().isoformat()
        with self._lock:
            data = self._load_data()
            day_rec = dict(data.get(day_key) or {})

        total_sec = float(day_rec.get("total_sec", 0.0))
        total_mins = round(total_sec / 60.0, 1)
        apps_raw: Dict[str, float] = dict(day_rec.get("apps") or {})
        cats_raw: Dict[str, float] = dict(day_rec.get("categories") or {})

        top_apps: List[Dict[str, Any]] = [
            {
                "app": k,
                "minutes": round(v / 60.0, 1),
                "seconds": round(v, 1),
            }
            for k, v in sorted(apps_raw.items(), key=lambda kv: kv[1], reverse=True)[:5]
        ]
        top_app = top_apps[0]["app"] if top_apps else "-"

        categories = {k: round(v / 60.0, 1) for k, v in sorted(cats_raw.items(), key=lambda kv: kv[1], reverse=True)}
        productive_sec = float(cats_raw.get("Kodlama / IDE", 0.0)) + float(cats_raw.get("Tarayıcı", 0.0)) * 0.5
        focus_ratio_pct = round(min(100.0, (productive_sec / total_sec) * 100.0), 1) if total_sec > 0 else 0.0

        if total_sec <= 0:
            spoken = "Bugün için henüz kaydedilmiş ekran süresi verisi bulunmuyor efendim."
            formatted = "Bugün için ekran süresi kaydı henüz oluşmadı."
        else:
            apps_txt = ", ".join(f"{a['app']} ({a['minutes']} dk)" for a in top_apps[:3])
            spoken = (
                f"Bugün toplam {total_mins} dakika ekran süreniz kaydedildi efendim. "
                f"Odak oranınız yüzde {focus_ratio_pct}, en çok kullandığınız uygulama {top_app}."
            )
            formatted = (
                f"Bugün toplam {total_mins} dk ekran süresi | Odak oranı: %{focus_ratio_pct} | "
                f"Öne çıkanlar: {apps_txt}"
            )

        return {
            "date": day_key,
            "total_minutes": total_mins,
            "total_seconds": round(total_sec, 1),
            "focus_ratio_pct": focus_ratio_pct,
            "categories": categories,
            "top_apps": top_apps,
            "top_app": top_app,
            "spoken_reply": spoken,
            "formatted_summary": formatted,
        }


screen_time_tracker = ScreenTimeTracker()
