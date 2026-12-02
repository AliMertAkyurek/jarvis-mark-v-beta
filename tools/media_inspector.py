"""
J.A.R.V.I.S. // Canlı Medya & Şarkı Tanıma Denetçisi (tools/media_inspector.py)
Özellik #20: Windows SMTC (GlobalSystemMediaTransportControls) üzerinden
aktif çalan şarkı adı, sanatçı ve oynatma durumunu düşük maliyetli önbellekle okur.
"""

import json
import os
import subprocess
import threading
import time
from typing import Any, Dict
from core.logger import logger

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_SMTC_PS_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]

    function Await-WinRT($op, $resultType) {
        $m = $asTaskGeneric.MakeGenericMethod($resultType)
        $task = $m.Invoke($null, @($op))
        $task.Wait(1500) | Out-Null
        return $task.Result
    }

    $mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
    $propsType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType=WindowsRuntime]
    $mgr = Await-WinRT ($mgrType::RequestAsync()) $mgrType
    $session = $mgr.GetCurrentSession()
    if ($null -eq $session) {
        '{"active":false,"title":"","artist":"","status":"idle"}'
        exit 0
    }
    $props = Await-WinRT ($session.TryGetMediaPropertiesAsync()) $propsType
    $pb = $session.GetPlaybackInfo()
    $st = if ($pb -and $pb.PlaybackStatus) { $pb.PlaybackStatus.ToString() } else { "Unknown" }
    $out = @{
        active = $true
        title  = [string]($props.Title)
        artist = [string]($props.Artist)
        album  = [string]($props.AlbumTitle)
        status = $st.ToLower()
    }
    $out | ConvertTo-Json -Compress
} catch {
    '{"active":false,"title":"","artist":"","status":"idle"}'
}
"""


class MediaInspector:
    """Aktif medya oturumunu okuyan thread-safe, asenkron ve düşük maliyetli önbellekli sınıf."""

    def __init__(self, cache_ttl_sec: float = 15.0) -> None:
        self._lock = threading.Lock()
        self._cache_ttl = cache_ttl_sec
        self._last_ts = 0.0
        self._refreshing = False
        self._last_data: Dict[str, Any] = {
            "active": False,
            "title": "",
            "artist": "",
            "album": "",
            "status": "idle",
        }

    def _refresh_async(self) -> None:
        """PowerShell SMTC sorgusunu HUD döngüsünü kilitlemeden tekil arka plan iş parçacığında yürütür."""
        def _job():
            try:
                data = self._query_windows_smtc()
                with self._lock:
                    self._last_ts = time.time()
                    self._last_data = data
            finally:
                with self._lock:
                    self._refreshing = False

        threading.Thread(target=_job, daemon=True, name="MediaInspectorAsync").start()

    def get_status(self, force_refresh: bool = False, allow_spawn: bool = True) -> Dict[str, Any]:
        """Aktif medya bilgisini önbellekli döner; oyunda/arka planda yeni PowerShell süreci başlatmaz."""
        if os.environ.get("JARVIS_TEST_MODE") == "1":
            return {
                "active": True,
                "title": "Back In Black",
                "artist": "AC/DC",
                "album": "Back In Black",
                "status": "playing",
            }

        now = time.time()
        with self._lock:
            cached = dict(self._last_data)
            fresh = (now - self._last_ts) < self._cache_ttl
            if not force_refresh and fresh:
                return cached

        if force_refresh:
            data = self._query_windows_smtc()
            with self._lock:
                self._last_ts = time.time()
                self._last_data = data
                return dict(data)

        if not allow_spawn:
            return cached
        try:
            from tools.window_manager import is_fullscreen_game_running
            if is_fullscreen_game_running():
                return cached
        except Exception:
            pass

        with self._lock:
            if not self._refreshing:
                self._refreshing = True
                self._refresh_async()
        return cached

    def _query_windows_smtc(self) -> Dict[str, Any]:
        """Windows SMTC üzerinden sessizce çalan medya bilgisini sorgular."""
        default_res = {"active": False, "title": "", "artist": "", "album": "", "status": "idle"}
        if os.name != "nt":
            return default_res
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _SMTC_PS_SCRIPT],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
            )
            raw = (res.stdout or "").strip()
            if not raw:
                return default_res
            parsed = json.loads(raw.splitlines()[-1])
            if isinstance(parsed, dict):
                return {
                    "active": bool(parsed.get("active", False)) and bool(parsed.get("title")),
                    "title": str(parsed.get("title") or "").strip(),
                    "artist": str(parsed.get("artist") or "").strip(),
                    "album": str(parsed.get("album") or "").strip(),
                    "status": str(parsed.get("status") or "idle").lower(),
                }
        except Exception as err:
            logger.debug({"error": str(err)}, "SMTC media query skipped")
        return default_res

    def describe_now_playing(self) -> str:
        """Sesli yanıt için çalan şarkının kısa Türkçe açıklamasını üretir."""
        info = self.get_status(force_refresh=True)
        if not info.get("active") or not info.get("title"):
            return "Şu anda sistemde aktif çalan bir şarkı algılanmadı efendim."
        title = info["title"]
        artist = info.get("artist")
        if artist:
            return f"Şu anda {artist} sanatçısından {title} çalıyor efendim."
        return f"Şu anda {title} çalıyor efendim."


media_inspector = MediaInspector()
