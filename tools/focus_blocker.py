"""
Ek Özellik 11: Otomatik Odak Engelleyici (tools/focus_blocker.py)
Neden: Odaklanma süresince dikkat dağıtıcı uygulamalar (Discord, Steam vb.) veya siteler
(YouTube, Instagram vb.) açıldığında kullanıcıyı HUD üzerinden sesli olarak uyarır.

Tasarım kararları:
- Varsayılan davranış yalnızca UYARMAKTIR; uygulamaları zorla kapatmak ayrı bir eylemdir
  (close_distracting_apps) ve Guardrails tarafından KULLANICI ONAYINA bağlanmıştır.
- Site tespiti için 'hosts' dosyası düzenlenmez (yönetici yetkisi ve sistem riski gerektirir);
  bunun yerine açık pencere başlıkları okunur (örn. "YouTube - Google Chrome").
"""

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Dict, Any, List, Set
import psutil
from core.logger import logger
from tools.alert_bus import alert_bus
from tools.json_store import JsonStore


def _default_config() -> Dict[str, Any]:
    return {
        "apps": ["discord", "steam", "epicgameslauncher", "leagueclient", "riotclientservices", "valorant"],
        "sites": ["youtube", "instagram", "tiktok", "twitter", " / x", "reddit", "netflix", "twitch"],
    }


class FocusBlocker:
    """Dikkat dağıtıcı süreç ve pencere başlıklarını periyodik olarak denetler."""

    CHECK_INTERVAL_SEC = 8

    def __init__(self):
        self.store = JsonStore("focus_blocker.json", _default_config)
        self._active = False
        self._ends_at = 0.0
        self._thread: threading.Thread = None
        self._warned: Set[str] = set()
        self._lock = threading.Lock()

    # ---------- Tespit yardımcıları ----------
    def _find_distracting_processes(self) -> List[psutil.Process]:
        blocked = [a.lower() for a in self.store.load().get("apps", [])]
        found = []
        for proc in psutil.process_iter(["name"]):
            try:
                pname = (proc.info.get("name") or "").lower().replace(".exe", "")
                if pname in blocked:
                    found.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return found

    @staticmethod
    def _visible_window_titles() -> List[str]:
        """Win32 EnumWindows ile görünür pencerelerin başlıklarını toplar."""
        titles: List[str] = []
        user32 = ctypes.windll.user32
        enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    titles.append(buf.value)
            return True

        user32.EnumWindows(enum_proc_type(_callback), 0)
        return titles

    def _find_distracting_sites(self) -> List[str]:
        sites = [s.lower() for s in self.store.load().get("sites", [])]
        hits = []
        for title in self._visible_window_titles():
            low_title = title.lower()
            for site in sites:
                if site in low_title:
                    hits.append(site.strip(" /"))
        return sorted(set(hits))

    # ---------- Arka plan döngüsü ----------
    def _loop(self) -> None:
        while True:
            with self._lock:
                if not self._active:
                    return
                if self._ends_at and time.time() >= self._ends_at:
                    self._active = False
                    alert_bus.push("Odak engelleyici süresi doldu, kısıtlamalar kaldırıldı efendim.", "info", "focus")
                    logger.info({}, "Focus blocker finished by timer")
                    return
            try:
                self._check_once()
            except Exception as e:
                logger.error({"error": str(e)}, "Focus blocker check failed")
            time.sleep(self.CHECK_INTERVAL_SEC)

    def _check_once(self) -> None:
        procs = {p.info.get("name", "").replace(".exe", "") for p in self._find_distracting_processes()}
        sites = set(self._find_distracting_sites())
        for label in sorted(procs | sites):
            key = label.lower()
            if key not in self._warned:
                self._warned.add(key)
                alert_bus.push(
                    f"Odak modundasınız efendim, dikkat dağıtıcı tespit edildi: {label}. "
                    "Kapatmamı isterseniz 'dikkat dağıtıcıları kapat' diyebilirsiniz.",
                    "warning",
                    "focus",
                )
                logger.info({"target": key}, "Focus distraction detected")
        # Kapatılan uygulama tekrar açılırsa yeniden uyarabilmek için listeyi güncel tut
        self._warned &= {x.lower() for x in (procs | sites)}

    # ---------- Kullanıcı eylemleri ----------
    def start(self, minutes: int = 0) -> str:
        with self._lock:
            if self._active:
                return "Odak engelleyici zaten aktif efendim."
            self._active = True
            self._warned = set()
            self._ends_at = time.time() + int(minutes) * 60 if minutes and int(minutes) > 0 else 0.0
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        cfg = self.store.load()
        duration_txt = f"{int(minutes)} dakika boyunca" if minutes and int(minutes) > 0 else "siz kapatana kadar"
        logger.info({"minutes": minutes}, "Focus blocker started")
        return (
            f"Odak engelleyici {duration_txt} aktif efendim. İzlenen uygulamalar: {', '.join(cfg['apps'])}. "
            f"İzlenen siteler: {', '.join(s.strip(' /') for s in cfg['sites'])}."
        )

    def stop(self) -> str:
        with self._lock:
            if not self._active:
                return "Odak engelleyici zaten kapalı efendim."
            self._active = False
        logger.info({}, "Focus blocker stopped")
        return "Odak engelleyici kapatıldı efendim."

    def status(self) -> str:
        if not self._active:
            return "Odak engelleyici şu an kapalı efendim."
        remaining = ""
        if self._ends_at:
            mins = max(0, int((self._ends_at - time.time()) // 60))
            remaining = f" Kalan süre yaklaşık {mins} dakika."
        procs = [p.info.get("name") for p in self._find_distracting_processes()]
        sites = self._find_distracting_sites()
        open_txt = ", ".join(procs + sites) if (procs or sites) else "açık dikkat dağıtıcı yok"
        return f"Odak engelleyici aktif efendim.{remaining} Şu anki durum: {open_txt}."

    def add_target(self, name: str, kind: str = "app") -> str:
        clean = (name or "").strip().lower().replace(".exe", "")
        if len(clean) < 2:
            return "Engellenecek uygulama veya site adını belirtmelisiniz efendim."
        cfg = self.store.load()
        bucket = "sites" if kind == "site" else "apps"
        if clean not in cfg[bucket]:
            cfg[bucket].append(clean)
            self.store.save(cfg)
        label = "site" if bucket == "sites" else "uygulama"
        return f"'{clean}' odak engelleyici {label} listesine eklendi efendim."

    def close_distracting_apps(self) -> str:
        """Kullanıcı ONAYINDAN sonra çağrılır: dikkat dağıtıcı süreçleri nazikçe sonlandırır."""
        procs = self._find_distracting_processes()
        if not procs:
            return "Kapatılacak dikkat dağıtıcı bir uygulama bulunamadı efendim."
        closed = []
        for proc in procs:
            try:
                name = proc.info.get("name")
                proc.terminate()
                closed.append(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
                logger.warning({"error": str(e)}, "Could not terminate distracting process")
        logger.info({"closed": closed}, "Distracting apps closed")
        return f"Şu uygulamalar kapatıldı efendim: {', '.join(sorted(set(closed)))}." if closed else \
            "Uygulamalar kapatılamadı efendim (yetki engeli olabilir)."

    def is_active(self) -> bool:
        return self._active

    # Kolaylık ve geriye dönük uyumluluk takma adları
    start_monitoring = start
    stop_monitoring = stop
    get_status = status
