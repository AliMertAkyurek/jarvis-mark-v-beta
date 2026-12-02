"""
Özellik #6: Tek Komutla Çalışma Alanı Profilleri (tools/workspace_orchestrator.py)
SOLID Prensipleri:
- Single Responsibility: "Kodlama modu", "Ders modu", "Film modu", "Oyun modu" gibi
  ön tanımlı masaüstü çalışma profillerini yönetir ve sistem ayarlarını toplu uygular.
- Open/Closed: Kullanıcı yeni profiller ekleyip özelleştirebilir.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from typing import Any, Dict, List, Optional

from core.logger import logger
from tools.json_store import get_data_file_path

DEFAULT_PROFILES: Dict[str, Dict[str, Any]] = {
    "kodlama": {
        "key": "kodlama",
        "label": "Kodlama Modu",
        "apps": ["code"],
        "volume": 35,
        "brightness": 75,
        "dnd": True,
        "theme": "classic",
        "mini_widget": False,
        "focus_blocker": False,
        "pomodoro": False,
    },
    "ders": {
        "key": "ders",
        "label": "Ders & Sınav Modu",
        "apps": [],
        "volume": 25,
        "brightness": 80,
        "dnd": True,
        "theme": "stealth",
        "mini_widget": False,
        "focus_blocker": True,
        "pomodoro": True,
    },
    "film": {
        "key": "film",
        "label": "Film & Dinlenme Modu",
        "apps": [],
        "volume": 65,
        "brightness": 40,
        "dnd": True,
        "theme": "stealth",
        "mini_widget": True,
        "focus_blocker": False,
        "pomodoro": False,
    },
    "oyun": {
        "key": "oyun",
        "label": "Oyun Modu",
        "apps": [],
        "volume": 70,
        "brightness": 85,
        "dnd": True,
        "theme": "hulkbuster",
        "mini_widget": True,
        "focus_blocker": False,
        "pomodoro": False,
    },
}

_PROFILE_ALIASES: Dict[str, str] = {
    "kodlama": "kodlama",
    "yazılım": "kodlama",
    "yazilim": "kodlama",
    "geliştirme": "kodlama",
    "gelistirme": "kodlama",
    "code": "kodlama",
    "ders": "ders",
    "sınav": "ders",
    "sinav": "ders",
    "okul": "ders",
    "study": "ders",
    "film": "film",
    "sinema": "film",
    "dizi": "film",
    "dinlenme": "film",
    "movie": "film",
    "oyun": "oyun",
    "gaming": "oyun",
    "game": "oyun",
}


class WorkspaceOrchestrator:
    """Masaüstü çalışma alanı profillerini kaydeden ve tek komutla uygulayan orkestratör."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_profile: Optional[str] = None

    def _load_custom(self) -> Dict[str, Dict[str, Any]]:
        path = get_data_file_path("workspace_profiles.json")
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_custom(self, custom: Dict[str, Dict[str, Any]]) -> None:
        path = get_data_file_path("workspace_profiles.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(custom, ensure_ascii=False, indent=2), encoding="utf-8")

    def _all_profiles(self) -> Dict[str, Dict[str, Any]]:
        merged = copy.deepcopy(DEFAULT_PROFILES)
        merged.update(self._load_custom())
        return merged

    def resolve_profile_key(self, raw: str) -> Optional[str]:
        """Kullanıcı ifadesinden yerleşik veya özel profil anahtarını çözümler."""
        clean = (raw or "").replace("İ", "i").replace("I", "ı").lower().strip()
        if not clean:
            return None
        all_p = self._all_profiles()
        if clean in all_p:
            return clean
        for token, target in _PROFILE_ALIASES.items():
            if token in clean and target in all_p:
                return target
        for key, spec in all_p.items():
            lbl = str(spec.get("label", "")).lower()
            if key in clean or (lbl and lbl in clean):
                return key
        return None

    def list_profiles(self) -> List[Dict[str, Any]]:
        with self._lock:
            all_p = self._all_profiles()
            active = self._active_profile
        out = []
        for k, spec in all_p.items():
            item = dict(spec)
            item["key"] = k
            item["active"] = (k == active)
            out.append(item)
        return out

    def save_profile(self, key: str, spec: Dict[str, Any]) -> Dict[str, Any]:
        norm_key = (key or "").replace("İ", "i").replace("I", "ı").lower().strip().replace(" ", "_")
        if not norm_key:
            raise ValueError("Profil anahtarı boş olamaz")
        with self._lock:
            custom = self._load_custom()
            entry = copy.deepcopy(DEFAULT_PROFILES.get(norm_key, {}))
            entry.update(spec or {})
            entry["key"] = norm_key
            entry.setdefault("label", norm_key.capitalize() + " Modu")
            custom[norm_key] = entry
            self._save_custom(custom)
        return entry

    def delete_profile(self, key: str) -> bool:
        norm_key = (key or "").lower().strip()
        with self._lock:
            custom = self._load_custom()
            if norm_key not in custom:
                return False
            custom.pop(norm_key, None)
            self._save_custom(custom)
            return True

    def activate_profile(
        self,
        name_or_key: str,
        agent: Any = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Seçili çalışma alanı profilini sistem ve HUD katmanlarında uygular."""
        resolved = self.resolve_profile_key(name_or_key)
        all_p = self._all_profiles()
        if not resolved or resolved not in all_p:
            return {
                "status": "WARN",
                "message": f"'{name_or_key}' adlı bir çalışma alanı profili bulunamadı efendim.",
            }

        spec = dict(all_p[resolved])
        is_test_or_dry = bool(dry_run or os.environ.get("JARVIS_TEST_MODE") == "1")
        applied_steps: List[str] = []

        # 1. HUD Teması (test modunda da güvenli)
        theme = str(spec.get("theme", "")).strip()
        if theme and agent is not None and hasattr(agent, "customization_manager"):
            try:
                agent.customization_manager.set_theme(theme)
                applied_steps.append(f"Tema: {theme}")
            except Exception:
                pass

        # 2. Rahatsız Etme (DND) durumu (JsonStore üzerinden test izoleli)
        if "dnd" in spec:
            try:
                from tools.notification_center import notification_center
                if spec["dnd"]:
                    notification_center.enable_dnd(duration_minutes=90)
                    applied_steps.append("DND: Açık")
                else:
                    notification_center.disable_dnd()
                    applied_steps.append("DND: Kapalı")
            except Exception:
                pass

        if not is_test_or_dry:
            # 3. Ses & Parlaklık (yalnızca canlı ortamda)
            if agent is not None and hasattr(agent, "tools"):
                if "volume" in spec:
                    try:
                        agent.tools.set_volume(int(spec["volume"]))
                        applied_steps.append(f"Ses: %{int(spec['volume'])}")
                    except Exception:
                        pass
                if "brightness" in spec:
                    try:
                        agent.tools.set_brightness(int(spec["brightness"]))
                        applied_steps.append(f"Parlaklık: %{int(spec['brightness'])}")
                    except Exception:
                        pass
                for app_name in spec.get("apps", []) or []:
                    try:
                        agent.tools.open_app(str(app_name))
                        applied_steps.append(f"Uygulama: {app_name}")
                    except Exception:
                        pass

            # 4. Mini-Widget pencere düzeni
            if "mini_widget" in spec:
                try:
                    from tools.window_manager import window_manager
                    window_manager.set_mini_widget_mode(bool(spec["mini_widget"]))
                    applied_steps.append("Mini-HUD: " + ("Açık" if spec["mini_widget"] else "Normal"))
                except Exception:
                    pass

            # 5. Odak engelleyici & Pomodoro
            if spec.get("focus_blocker") and agent is not None and hasattr(agent, "focus_blocker"):
                try:
                    agent.focus_blocker.start_focus()
                    applied_steps.append("Odak Engelleyici: Açık")
                except Exception:
                    pass
            if spec.get("pomodoro") and agent is not None and hasattr(agent, "pomodoro_coach"):
                try:
                    agent.pomodoro_coach.start_focus_session(25, spec.get("label", "Çalışma"))
                    applied_steps.append("Pomodoro: 25 dk")
                except Exception:
                    pass
        else:
            applied_steps.append(f"Ses: %{spec.get('volume', 50)} (Plan)")
            applied_steps.append(f"Parlaklık: %{spec.get('brightness', 70)} (Plan)")

        with self._lock:
            self._active_profile = resolved

        summary = (
            f"{spec.get('label', resolved)} etkinleştirildi efendim "
            f"({', '.join(applied_steps) if applied_steps else 'ayarlar uygulandı'})."
        )
        logger.info({"profile": resolved, "steps": len(applied_steps)}, "Workspace profile activated")
        return {
            "status": "OK",
            "profile": {**spec, "key": resolved, "active": True, "applied_steps": applied_steps},
            "message": summary,
        }


workspace_orchestrator = WorkspaceOrchestrator()
