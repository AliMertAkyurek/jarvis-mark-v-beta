"""
J.A.R.V.I.S. // Sirkadiyen Ekran Işığı & Tema Otomasyonu (tools/circadian_manager.py)
Özellik #12: Günün saatine (sabah, gündüz, akşam, gece) göre ekran parlaklığını ve
HUD renk temasını göz konforuna göre otomatik uyarlar.
"""

import datetime
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional
from core.logger import logger

BASE_DIR = Path(__file__).resolve().parent.parent
CIRCADIAN_FILE = BASE_DIR / "data" / "circadian_state.json"

_PHASE_CONFIG: Dict[str, Dict[str, Any]] = {
    "sabah": {"brightness": 75, "theme": "classic", "label": "Sabah Aydınlığı"},
    "gündüz": {"brightness": 90, "theme": "classic", "label": "Tam Gün Işığı"},
    "akşam": {"brightness": 55, "theme": "hulkbuster", "label": "Akşam Sıcak Tonu"},
    "gece": {"brightness": 35, "theme": "stealth", "label": "Gece Göz Koruma"},
}


def compute_circadian_phase(hour: Optional[int] = None) -> Dict[str, Any]:
    """Verilen saat (veya şimdiki saat) için sirkadiyen faz ve önerilen ayarları döner."""
    h = datetime.datetime.now().hour if hour is None else int(hour) % 24
    if 6 <= h <= 10:
        phase = "sabah"
    elif 11 <= h <= 17:
        phase = "gündüz"
    elif 18 <= h <= 21:
        phase = "akşam"
    else:
        phase = "gece"
    cfg = _PHASE_CONFIG[phase]
    return {
        "phase": phase,
        "hour": h,
        "brightness": cfg["brightness"],
        "theme": cfg["theme"],
        "label": cfg["label"],
    }


class CircadianManager:
    """Sirkadiyen ekran parlaklığı ve tema otomasyonu yöneticisi."""

    def __init__(self, state_path: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self._state_path = state_path or CIRCADIAN_FILE
        self._enabled = False
        self._last_applied_phase: Optional[str] = None
        self._last_check_ts = 0.0
        self._load()

    def _is_test_mode(self) -> bool:
        return os.environ.get("JARVIS_TEST_MODE") == "1"

    def _load(self) -> None:
        if self._is_test_mode():
            return
        try:
            if self._state_path.exists():
                data = json.loads(self._state_path.read_text(encoding="utf-8"))
                self._enabled = bool(data.get("enabled", False))
        except Exception as err:
            logger.warning({"error": str(err)}, "Failed to load circadian state")

    def _save(self) -> None:
        if self._is_test_mode():
            return
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(
                json.dumps({"enabled": self._enabled}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as err:
            logger.error({"error": str(err)}, "Failed to save circadian state")

    def set_enabled(self, enabled: bool, agent: Any = None) -> Dict[str, Any]:
        """Sirkadiyen otomasyonu açar/kapatır ve istenirse anında uygular."""
        with self._lock:
            self._enabled = bool(enabled)
            self._last_applied_phase = None
            self._save()
        logger.info({"enabled": self._enabled}, "Circadian automation toggled")
        if self._enabled and agent is not None:
            return self.apply_if_needed(agent=agent, force=True)
        return self.get_status()

    def get_status(self, hour: Optional[int] = None) -> Dict[str, Any]:
        """Güncel sirkadiyen faz ve aktiflik bilgisini döner."""
        info = compute_circadian_phase(hour)
        with self._lock:
            info["enabled"] = self._enabled
            info["applied_phase"] = self._last_applied_phase
        return info

    def apply_if_needed(self, agent: Any = None, force: bool = False, hour: Optional[int] = None) -> Dict[str, Any]:
        """Otomasyon aktifse ve faz değiştiyse parlaklık ile HUD temasını günceller."""
        now = time.time()
        with self._lock:
            if not self._enabled and not force:
                return self.get_status(hour)
            if not force and (now - self._last_check_ts) < 30.0:
                return self.get_status(hour)
            self._last_check_ts = now

        phase_info = compute_circadian_phase(hour)
        phase = phase_info["phase"]

        with self._lock:
            if not force and phase == self._last_applied_phase:
                return self.get_status(hour)
            self._last_applied_phase = phase

        if agent is not None:
            try:
                if hasattr(agent, "customization_manager"):
                    agent.customization_manager.set_theme(phase_info["theme"])
                if not self._is_test_mode() and hasattr(agent, "tools"):
                    agent.tools.set_brightness(phase_info["brightness"])
            except Exception as err:
                logger.warning({"error": str(err)}, "Circadian phase apply skipped")

        logger.info({"phase": phase, "theme": phase_info["theme"]}, "Circadian phase applied")
        return self.get_status(hour)


circadian_manager = CircadianManager()
