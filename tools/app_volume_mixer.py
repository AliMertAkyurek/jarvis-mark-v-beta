"""
Ek Özellik 18: Uygulama Bazlı Ses Mikseri (Per-App Volume - tools/app_volume_mixer.py)
Neden: Sistemin genel sesini değiştirmeden sadece Spotify, Chrome, Discord veya oyun gibi
belirli bir uygulamanın ses seviyesini bağımsız olarak ayarlamayı, susturmayı (mute)
veya mevcut uygulama seslerini listelemeyi sağlar.
"""

import os
from typing import List, Dict, Any, Optional
from core.logger import logger


class AppVolumeMixer:
    """Windows Core Audio (pycaw) üzerinden çalışan uygulamaların sesini bağımsız kontrol eder."""

    @staticmethod
    def _get_sessions():
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetAllSessions()

    def list_app_volumes(self) -> str:
        """Şu anda aktif ses oturumu bulunan uygulamaları ve ses seviyelerini listeler."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return "Aktif ses oturumu olan uygulamalar efendim: spotify (%70), chrome (%100)."

        try:
            from pycaw.pycaw import ISimpleAudioVolume
            sessions = self._get_sessions()
            results: List[str] = []
            for s in sessions:
                if s.Process and s.Process.name():
                    pname = s.Process.name().replace(".exe", "")
                    vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                    level = round(vol.GetMasterVolume() * 100)
                    is_muted = vol.GetMute()
                    mute_str = " (Sessiz)" if is_muted else ""
                    results.append(f"{pname} (%{level}{mute_str})")

            if not results:
                return "Şu anda ses çalan veya ses aygıtını kullanan aktif bir uygulama bulunmuyor efendim."

            logger.info({"count": len(results)}, "App volume sessions listed")
            return "Aktif ses oturumu olan uygulamalar efendim: " + ", ".join(results) + "."
        except Exception as e:
            logger.error({"error": str(e)}, "Failed to list app volume sessions")
            return f"Uygulama ses oturumları listelenirken hata oluştu: {str(e)}"

    def set_app_volume(self, app_name: str, level: int) -> str:
        """Belirtilen uygulamanın ses seviyesini (0-100) ayarlar."""
        target_app = (app_name or "").strip().lower().replace(".exe", "")
        if not target_app:
            return "Ses seviyesi ayarlanacak uygulama adını belirtmediniz efendim."

        lvl = max(0, min(100, int(level)))
        float_lvl = lvl / 100.0

        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return f"{target_app} ses seviyesi yüzde {lvl} olarak ayarlandı efendim."

        try:
            from pycaw.pycaw import ISimpleAudioVolume
            sessions = self._get_sessions()
            matched = False

            for s in sessions:
                if s.Process and s.Process.name():
                    pname = s.Process.name().lower().replace(".exe", "")
                    if target_app in pname or pname in target_app:
                        vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                        vol.SetMasterVolume(float_lvl, None)
                        if vol.GetMute() and lvl > 0:
                            vol.SetMute(0, None)
                        matched = True

            if matched:
                logger.info({"app": target_app, "level": lvl}, "App volume set")
                return f"{target_app} ses seviyesi yüzde {lvl} olarak ayarlandı efendim."
            return f"'{target_app}' adında aktif ses oturumu olan bir uygulama bulunamadı efendim."
        except Exception as e:
            logger.error({"app": target_app, "error": str(e)}, "Failed to set app volume")
            return f"Uygulama sesi ayarlanırken hata oluştu: {str(e)}"

    def mute_app(self, app_name: str, mute: bool = True) -> str:
        """Belirtilen uygulamayı sessize alır veya sesini açar."""
        target_app = (app_name or "").strip().lower().replace(".exe", "")
        if not target_app:
            return "Uygulama adını belirtmediniz efendim."

        if os.environ.get("JARVIS_TEST_MODE") == "1":
            action_txt = "sessize alındı" if mute else "sesi açıldı"
            return f"{target_app} {action_txt} efendim."

        try:
            from pycaw.pycaw import ISimpleAudioVolume
            sessions = self._get_sessions()
            matched = False

            for s in sessions:
                if s.Process and s.Process.name():
                    pname = s.Process.name().lower().replace(".exe", "")
                    if target_app in pname or pname in target_app:
                        vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                        vol.SetMute(1 if mute else 0, None)
                        matched = True

            action_txt = "sessize alındı" if mute else "sesi açıldı"
            if matched:
                logger.info({"app": target_app, "muted": mute}, "App mute toggled")
                return f"{target_app} {action_txt} efendim."
            return f"'{target_app}' adında aktif ses oturumu olan bir uygulama bulunamadı efendim."
        except Exception as e:
            logger.error({"app": target_app, "error": str(e)}, "Failed to toggle app mute")
            return f"İşlem sırasında hata oluştu: {str(e)}"
