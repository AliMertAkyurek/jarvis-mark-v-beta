"""
Casus Donanım & Meraklı Göz Uyarısı (tools/snooping_detector.py)
SOLID Prensipleri:
- Single Responsibility: Windows Registry ConsentStore üzerinden web kamerası ve mikrofonu
  anlık olarak kullanan uygulamaları tespit eder ve izinsiz erişim uyarıları üretir.
- Open/Closed: Yeni donanım türleri (konum, bluetooth) eklenebilir.

Neden:
- Kullanıcının "kameramı kullanan var mı?", "mikrofonumu kim dinliyor?" sorularını
  yanıtlar ve arka planda şüpheli bir kamera/mikrofon açılışı olduğunda AlertBus
  üzerinden HUD'da anında görsel/sesli bildirim oluşturur.
"""

import time
import winreg
import threading
from typing import List, Dict, Any, Set
from core.logger import logger
from tools.alert_bus import alert_bus


class SnoopingDetector:
    """Web kamerası ve mikrofon erişimlerini denetleyen ve izinsiz kullanımları yakalayan sınıf."""

    CAPABILITIES = {
        "webcam": "Web Kamerası",
        "microphone": "Mikrofon",
    }

    def __init__(self):
        self._last_active_webcam: Set[str] = set()
        self._last_active_mic: Set[str] = set()
        self._watchdog_thread: Any = None
        self._running = False
        self._lock = threading.Lock()

    def _clean_app_name(self, raw_name: str) -> str:
        """Kayıt defterindeki ham uygulama yolunu veya UWP paket adını okunabilir hale getirir."""
        if "#" in raw_name:
            # NonPackaged masaüstü uygulaması: C:#Users#...#chrome.exe
            parts = raw_name.split("#")
            return parts[-1] if parts else raw_name
        elif "_" in raw_name:
            # Packaged UWP uygulaması: Microsoft.WindowsCamera_8wekyb3d8bbwe
            return raw_name.split("_")[0]
        return raw_name

    def get_active_apps_for_capability(self, cap_name: str) -> List[str]:
        """Belirtilen donanımı (webcam veya microphone) o an aktif olarak kullanan uygulamaları döner."""
        active_apps: List[str] = []
        base_path = rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{cap_name}"

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base_path) as root_key:
                num_subkeys, _, _ = winreg.QueryInfoKey(root_key)
                for i in range(num_subkeys):
                    sub_name = winreg.EnumKey(root_key, i)
                    sub_path = f"{base_path}\\{sub_name}"

                    if sub_name == "NonPackaged":
                        # Masaüstü uygulamaları (Chrome, Discord, Zoom, vb.)
                        try:
                            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_path) as np_key:
                                np_subs, _, _ = winreg.QueryInfoKey(np_key)
                                for j in range(np_subs):
                                    np_name = winreg.EnumKey(np_key, j)
                                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{sub_path}\\{np_name}") as app_key:
                                        try:
                                            start, _ = winreg.QueryValueEx(app_key, "LastUsedTimeStart")
                                            stop, _ = winreg.QueryValueEx(app_key, "LastUsedTimeStop")
                                            # stop == 0 veya start > stop ise donanım şu anda aktif kullanılıyor demektir
                                            if (stop == 0 and start > 0) or (start > stop):
                                                clean = self._clean_app_name(np_name)
                                                if clean not in active_apps:
                                                    active_apps.append(clean)
                                        except FileNotFoundError:
                                            pass
                        except Exception:
                            pass
                    else:
                        # Mağaza / UWP uygulamaları (Kamera, WhatsApp vb.)
                        try:
                            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_path) as app_key:
                                start, _ = winreg.QueryValueEx(app_key, "LastUsedTimeStart")
                                stop, _ = winreg.QueryValueEx(app_key, "LastUsedTimeStop")
                                if (stop == 0 and start > 0) or (start > stop):
                                    clean = self._clean_app_name(sub_name)
                                    if clean not in active_apps:
                                        active_apps.append(clean)
                        except FileNotFoundError:
                            pass
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.warning({"error": str(e), "cap": cap_name}, "Capability registry query failed")

        return active_apps

    def check_hardware_snooping(self) -> Dict[str, Any]:
        """Kamera ve mikrofonun anlık durumunu raporlar."""
        webcam_apps = self.get_active_apps_for_capability("webcam")
        mic_apps = self.get_active_apps_for_capability("microphone")

        is_cam_active = len(webcam_apps) > 0
        is_mic_active = len(mic_apps) > 0

        lines: List[str] = []
        if is_cam_active:
            apps_str = ", ".join(webcam_apps)
            lines.append(f"• 📹 **Kamera Aktif**: Şu uygulamalar erişiyor -> {apps_str}")
        else:
            lines.append("• 📹 **Kamera**: Güvende (Aktif kullanan uygulama yok)")

        if is_mic_active:
            apps_str = ", ".join(mic_apps)
            lines.append(f"• 🎙️ **Mikrofon Aktif**: Şu uygulamalar dinliyor -> {apps_str}")
        else:
            lines.append("• 🎙️ **Mikrofon**: Güvende (Aktif dinleyen uygulama yok)")

        if not is_cam_active and not is_mic_active:
            summary = "Efendim, tüm donanımınız güvende. Kameranızı veya mikrofonunuzu kullanan hiçbir gizli veya açık uygulama tespit edilmedi."
        else:
            summary = f"Efendim, aktif donanım kullanımı tespit edildi:\n" + "\n".join(lines)

        return {
            "success": True,
            "webcam_active": is_cam_active,
            "webcam_apps": webcam_apps,
            "microphone_active": is_mic_active,
            "microphone_apps": mic_apps,
            "message": summary,
        }

    def start_background_watcher(self, interval: float = 4.0) -> None:
        """Kamera ve mikrofona yeni bir erişim olduğunda AlertBus'a bildirim gönderen arka plan bekçisi."""
        with self._lock:
            if self._running:
                return
            self._running = True

            def _watcher_loop():
                while self._running:
                    try:
                        cur_cam = set(self.get_active_apps_for_capability("webcam"))
                        cur_mic = set(self.get_active_apps_for_capability("microphone"))

                        # Yeni kamera erişimi tespit edildi mi?
                        new_cam = cur_cam - self._last_active_webcam
                        if new_cam:
                            app_names = ", ".join(new_cam)
                            alert_bus.push(
                                title="DONANIM UYARISI",
                                message=f"Kameranız aktif edildi: [{app_names}]",
                                level="WARNING",
                            )
                            logger.info({"apps": list(new_cam)}, "New webcam access detected")

                        # Yeni mikrofon erişimi tespit edildi mi?
                        new_mic = cur_mic - self._last_active_mic
                        if new_mic:
                            # Jarvis'in kendi mikrofon dinleyicisini veya Python'ı hariç tutabilmek için logla
                            app_names = ", ".join(new_mic)
                            if not any(k in app_names.lower() for k in ["python", "jarvis"]):
                                alert_bus.push(
                                    title="MİKROFON UYARISI",
                                    message=f"Mikrofonunuz dinleniyor: [{app_names}]",
                                    level="INFO",
                                )
                            logger.info({"apps": list(new_mic)}, "New microphone access detected")

                        self._last_active_webcam = cur_cam
                        self._last_active_mic = cur_mic
                    except Exception as e:
                        logger.warning({"error": str(e)}, "Snooping watchdog loop error")

                    time.sleep(interval)

            self._watchdog_thread = threading.Thread(
                target=_watcher_loop,
                name="SnoopingWatchdog",
                daemon=True,
            )
            self._watchdog_thread.start()
            logger.info({"interval": interval}, "Snooping detector background watchdog started")

    def stop_background_watcher(self) -> None:
        """Bekçi döngüsünü durdurur."""
        self._running = False


snooping_detector = SnoopingDetector()
